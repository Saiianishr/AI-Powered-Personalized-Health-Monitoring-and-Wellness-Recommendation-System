package com.vitalis.bridge

import android.content.Context
import android.os.Bundle
import android.view.View
import android.widget.Toast
import androidx.activity.result.ActivityResultLauncher
import androidx.appcompat.app.AppCompatActivity
import androidx.health.connect.client.PermissionController
import androidx.lifecycle.lifecycleScope
import com.vitalis.bridge.databinding.ActivityMainBinding
import kotlinx.coroutines.launch
import java.time.LocalDateTime
import java.time.format.DateTimeFormatter

/**
 * MainActivity
 * Companion bridge user interface.
 * Implements the 3-step setup flow:
 * 1. Connect Health Data
 * 2. Allow Vitalis access to selected health categories
 * 3. Sync data securely to Vitalis Flask backend
 */
class MainActivity : AppCompatActivity() {

    private lateinit var binding: ActivityMainBinding
    private lateinit var healthConnectManager: HealthConnectManager
    private lateinit var apiClient: VitalisApiClient
    private lateinit var requestPermissionLauncher: ActivityResultLauncher<Set<String>>

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        binding = ActivityMainBinding.inflate(layoutInflater)
        setContentView(binding.root)

        healthConnectManager = HealthConnectManager(this)

        // Read saved server configuration or defaults
        val prefs = getSharedPreferences("vitalis_bridge_prefs", Context.MODE_PRIVATE)
        val savedUrl = prefs.getString("server_url", "http://10.0.2.2:5000") ?: "http://10.0.2.2:5000"
        val savedToken = prefs.getString("sync_token", "") ?: ""

        binding.etServerUrl.setText(savedUrl)
        binding.etSyncToken.setText(savedToken)

        apiClient = VitalisApiClient(savedUrl, savedToken)

        // Health Connect Permissions Contract
        val contract = PermissionController.createRequestPermissionResultContract()
        requestPermissionLauncher = registerForActivityResult(contract) { granted ->
            lifecycleScope.launch {
                updateUiState()
                if (granted.containsAll(healthConnectManager.permissions)) {
                    Toast.makeText(this@MainActivity, "Health data connected ✓", Toast.LENGTH_SHORT).show()
                    performSync()
                } else {
                    Toast.makeText(this@MainActivity, "Some permissions were not granted.", Toast.LENGTH_SHORT).show()
                }
            }
        }

        setupListeners()
        lifecycleScope.launch { updateUiState() }
    }

    private fun setupListeners() {
        binding.btnConnectHealth.setOnClickListener {
            if (!healthConnectManager.isHealthConnectAvailable()) {
                Toast.makeText(this, "Health Connect is not available on this device.", Toast.LENGTH_LONG).show()
                return@setOnClickListener
            }
            requestPermissionLauncher.launch(healthConnectManager.permissions)
        }

        binding.btnSyncNow.setOnClickListener {
            saveConfig()
            performSync()
        }

        binding.btnDisconnect.setOnClickListener {
            val prefs = getSharedPreferences("vitalis_bridge_prefs", Context.MODE_PRIVATE)
            prefs.edit().putString("sync_token", "").apply()
            binding.etSyncToken.setText("")
            binding.tvSyncStatus.text = "Not connected"
            binding.tvLastSync.text = "Last sync: Disconnected"
            Toast.makeText(this, "Health sync disconnected", Toast.LENGTH_SHORT).show()
            lifecycleScope.launch { updateUiState() }
        }

        binding.btnSaveConfig.setOnClickListener {
            saveConfig()
            Toast.makeText(this, "Configuration saved", Toast.LENGTH_SHORT).show()
        }
    }

    private fun saveConfig() {
        val url = binding.etServerUrl.text.toString().trim()
        val token = binding.etSyncToken.text.toString().trim()
        val prefs = getSharedPreferences("vitalis_bridge_prefs", Context.MODE_PRIVATE)
        prefs.edit()
            .putString("server_url", url)
            .putString("sync_token", token)
            .apply()
        apiClient.updateConfig(url, token)
    }

    private suspend fun updateUiState() {
        if (!healthConnectManager.isHealthConnectAvailable()) {
            binding.tvHealthStatus.text = "Health Connect: Unavailable"
            binding.btnConnectHealth.isEnabled = false
            return
        }

        val hasPerms = healthConnectManager.hasAllPermissions()
        if (hasPerms) {
            binding.tvHealthStatus.text = "Health data: Connected ✓"
            binding.tvHealthStatus.setTextColor(getColor(android.R.color.holo_green_dark))
            binding.btnConnectHealth.visibility = View.GONE
            binding.syncCard.visibility = View.VISIBLE
        } else {
            binding.tvHealthStatus.text = "Health data: Permission needed"
            binding.tvHealthStatus.setTextColor(getColor(android.R.color.holo_orange_dark))
            binding.btnConnectHealth.visibility = View.VISIBLE
            binding.syncCard.visibility = View.VISIBLE
        }
    }

    private fun performSync() {
        lifecycleScope.launch {
            binding.progressBar.visibility = View.VISIBLE
            binding.tvSyncStatus.text = "Syncing with Vitalis AI..."

            val bundle = healthConnectManager.fetchRecentHealthData(hours = 24)
            val payload = HealthDataNormalizer.normalizeBundle(bundle)

            val result = apiClient.syncHealthData(payload)
            binding.progressBar.visibility = View.GONE

            when (result) {
                is SyncResult.Success -> {
                    val nowFmt = LocalDateTime.now().format(DateTimeFormatter.ofPattern("Today, h:mm a"))
                    binding.tvSyncStatus.text = "Connected ✓"
                    binding.tvLastSync.text = "Last synced: $nowFmt"
                    Toast.makeText(
                        this@MainActivity,
                        "Synced ${result.syncedCount} records (${result.skippedDuplicates} up to date)",
                        Toast.LENGTH_SHORT
                    ).show()
                }
                is SyncResult.Error -> {
                    binding.tvSyncStatus.text = "Sync error"
                    Toast.makeText(this@MainActivity, result.message, Toast.LENGTH_LONG).show()
                }
            }
        }
    }
}
