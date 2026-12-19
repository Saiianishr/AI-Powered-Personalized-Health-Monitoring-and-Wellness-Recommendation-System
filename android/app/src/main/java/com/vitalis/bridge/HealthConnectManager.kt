package com.vitalis.bridge

import android.content.Context
import androidx.health.connect.client.HealthConnectClient
import androidx.health.connect.client.permission.HealthPermission
import androidx.health.connect.client.records.*
import androidx.health.connect.client.request.ReadRecordsRequest
import androidx.health.connect.client.time.TimeRangeFilter
import java.time.Instant
import java.time.temporal.ChronoUnit

/**
 * HealthConnectManager
 * Wraps official Android Health Connect client APIs.
 * Requests granular permissions and reads activity, sleep, hydration, and movement data.
 */
class HealthConnectManager(private val context: Context) {

    val healthConnectClient by lazy {
        if (isHealthConnectAvailable()) {
            HealthConnectClient.getOrCreate(context)
        } else {
            null
        }
    }

    /**
     * Check if Health Connect is installed and supported on the device.
     */
    fun isHealthConnectAvailable(): Boolean {
        val status = HealthConnectClient.getSdkStatus(context)
        return status == HealthConnectClient.SDK_AVAILABLE
    }

    /**
     * Set of granular permissions required by Vitalis.
     * strictly limited to activity, rest, and lifestyle metrics.
     */
    val permissions = setOf(
        HealthPermission.getReadPermission(StepsRecord::class),
        HealthPermission.getReadPermission(SleepSessionRecord::class),
        HealthPermission.getReadPermission(DistanceRecord::class),
        HealthPermission.getReadPermission(ActiveCaloriesBurnedRecord::class),
        HealthPermission.getReadPermission(ExerciseSessionRecord::class),
        HealthPermission.getReadPermission(HeartRateRecord::class),
        HealthPermission.getReadPermission(HydrationRecord::class)
    )

    /**
     * Check whether all requested permissions have been granted by user.
     */
    suspend fun hasAllPermissions(): Boolean {
        val client = healthConnectClient ?: return false
        val granted = client.permissionController.getGrantedPermissions()
        return granted.containsAll(permissions)
    }

    /**
     * Fetch recent records for the last N hours (default 24h).
     */
    suspend fun fetchRecentHealthData(hours: Long = 24): NormalizedHealthBundle {
        val client = healthConnectClient ?: return NormalizedHealthBundle()

        val endTime = Instant.now()
        val startTime = endTime.minus(hours, ChronoUnit.HOURS)
        val timeRange = TimeRangeFilter.between(startTime, endTime)

        val steps = try {
            client.readRecords(ReadRecordsRequest(StepsRecord::class, timeRange)).records
        } catch (e: Exception) { emptyList() }

        val sleep = try {
            client.readRecords(ReadRecordsRequest(SleepSessionRecord::class, timeRange)).records
        } catch (e: Exception) { emptyList() }

        val distance = try {
            client.readRecords(ReadRecordsRequest(DistanceRecord::class, timeRange)).records
        } catch (e: Exception) { emptyList() }

        val calories = try {
            client.readRecords(ReadRecordsRequest(ActiveCaloriesBurnedRecord::class, timeRange)).records
        } catch (e: Exception) { emptyList() }

        val exercise = try {
            client.readRecords(ReadRecordsRequest(ExerciseSessionRecord::class, timeRange)).records
        } catch (e: Exception) { emptyList() }

        val hydration = try {
            client.readRecords(ReadRecordsRequest(HydrationRecord::class, timeRange)).records
        } catch (e: Exception) { emptyList() }

        val heartRate = try {
            client.readRecords(ReadRecordsRequest(HeartRateRecord::class, timeRange)).records
        } catch (e: Exception) { emptyList() }

        return NormalizedHealthBundle(
            steps = steps,
            sleep = sleep,
            distance = distance,
            calories = calories,
            exercise = exercise,
            hydration = hydration,
            heartRate = heartRate
        )
    }
}

data class NormalizedHealthBundle(
    val steps: List<StepsRecord> = emptyList(),
    val sleep: List<SleepSessionRecord> = emptyList(),
    val distance: List<DistanceRecord> = emptyList(),
    val calories: List<ActiveCaloriesBurnedRecord> = emptyList(),
    val exercise: List<ExerciseSessionRecord> = emptyList(),
    val hydration: List<HydrationRecord> = emptyList(),
    val heartRate: List<HeartRateRecord> = emptyList()
)
