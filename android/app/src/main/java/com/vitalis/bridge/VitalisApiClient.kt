package com.vitalis.bridge

import com.google.gson.Gson
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.toRequestBody
import java.io.IOException
import java.util.concurrent.TimeUnit

/**
 * VitalisApiClient
 * Communicates with the Vitalis Flask API backend (/api/health/sync).
 * Authenticates requests with signed Bearer tokens or session cookies.
 * Does NOT log raw health data or tokens (Part 10 Privacy requirement).
 */
class VitalisApiClient(
    private var baseUrl: String,
    private var authToken: String
) {
    private val client = OkHttpClient.Builder()
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(20, TimeUnit.SECONDS)
        .build()

    private val gson = Gson()
    private val jsonMediaType = "application/json; charset=utf-8".toMediaType()

    fun updateConfig(url: String, token: String) {
        this.baseUrl = url.trim().trimEnd('/')
        this.authToken = token.trim()
    }

    suspend fun syncHealthData(payload: Map<String, Any>): SyncResult = withContext(Dispatchers.IO) {
        val endpoint = "$baseUrl/api/health/sync"
        val jsonBody = gson.toJson(payload)
        val requestBody = jsonBody.toRequestBody(jsonMediaType)

        val request = Request.Builder()
            .url(endpoint)
            .addHeader("Authorization", "Bearer $authToken")
            .addHeader("Content-Type", "application/json")
            .post(requestBody)
            .build()

        try {
            client.newCall(request).execute().use { response ->
                val bodyStr = response.body?.string() ?: ""
                if (response.isSuccessful) {
                    val map = gson.fromJson(bodyStr, Map::class.java)
                    val syncedCount = (map["synced_count"] as? Number)?.toInt() ?: 0
                    val skipped = (map["skipped_duplicates"] as? Number)?.toInt() ?: 0
                    SyncResult.Success(syncedCount, skipped)
                } else if (response.code == 401) {
                    SyncResult.Error("Authentication failed. Please check your Vitalis Bridge token.")
                } else if (response.code == 422) {
                    SyncResult.Error("Validation notice: Data outside expected physiological bounds.")
                } else {
                    SyncResult.Error("Server returned code ${response.code}.")
                }
            }
        } catch (e: IOException) {
            SyncResult.Error("Could not reach Vitalis server. Check connection or URL.")
        } catch (e: Exception) {
            SyncResult.Error("Sync error: ${e.message}")
        }
    }

    suspend fun checkConnectionStatus(): SyncResult = withContext(Dispatchers.IO) {
        val endpoint = "$baseUrl/api/health/status"
        val request = Request.Builder()
            .url(endpoint)
            .addHeader("Authorization", "Bearer $authToken")
            .get()
            .build()

        try {
            client.newCall(request).execute().use { response ->
                if (response.isSuccessful) {
                    SyncResult.Success(0, 0)
                } else {
                    SyncResult.Error("Server check returned ${response.code}")
                }
            }
        } catch (e: Exception) {
            SyncResult.Error("Connection test failed: ${e.message}")
        }
    }
}

sealed class SyncResult {
    data class Success(val syncedCount: Int, val skippedDuplicates: Int) : SyncResult()
    data class Error(val message: String) : SyncResult()
}
