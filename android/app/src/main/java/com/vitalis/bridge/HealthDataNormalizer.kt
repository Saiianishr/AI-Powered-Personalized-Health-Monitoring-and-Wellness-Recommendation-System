package com.vitalis.bridge

import java.time.Duration
import java.time.format.DateTimeFormatter

/**
 * HealthDataNormalizer
 * Normalizes granular Health Connect Android records into the schema expected by the Vitalis backend.
 * Extracts stable UIDs for deduplication and attaches source app provenance.
 */
object HealthDataNormalizer {

    fun normalizeBundle(bundle: NormalizedHealthBundle, sourceAppName: String = "Google Fit via Health Connect"): Map<String, Any> {
        val records = mutableListOf<Map<String, Any>>()
        val isoFormatter = DateTimeFormatter.ISO_INSTANT

        // 1. Steps
        bundle.steps.forEach { step ->
            val originApp = step.metadata.dataOrigin.packageName
            records.add(mapOf(
                "data_type" to "steps",
                "value" to step.count.toDouble(),
                "unit" to "count",
                "recorded_at" to isoFormatter.format(step.startTime),
                "end_time" to isoFormatter.format(step.endTime),
                "source_record_id" to step.metadata.id,
                "source_app" to if (originApp.contains("fitness")) "Google Fit" else originApp
            ))
        }

        // 2. Sleep
        bundle.sleep.forEach { s ->
            val durationHours = Duration.between(s.startTime, s.endTime).toMinutes() / 60.0
            val originApp = s.metadata.dataOrigin.packageName
            records.add(mapOf(
                "data_type" to "sleep",
                "value" to durationHours,
                "unit" to "hours",
                "recorded_at" to isoFormatter.format(s.startTime),
                "end_time" to isoFormatter.format(s.endTime),
                "source_record_id" to s.metadata.id,
                "source_app" to if (originApp.contains("fitness")) "Google Fit" else originApp
            ))
        }

        // 3. Distance
        bundle.distance.forEach { d ->
            val meters = d.distance.inMeters
            records.add(mapOf(
                "data_type" to "distance",
                "value" to meters,
                "unit" to "meters",
                "recorded_at" to isoFormatter.format(d.startTime),
                "end_time" to isoFormatter.format(d.endTime),
                "source_record_id" to d.metadata.id,
                "source_app" to sourceAppName
            ))
        }

        // 4. Active Calories
        bundle.calories.forEach { c ->
            val kcal = c.energy.inKilocalories
            records.add(mapOf(
                "data_type" to "calories",
                "value" to kcal,
                "unit" to "kcal",
                "recorded_at" to isoFormatter.format(c.startTime),
                "end_time" to isoFormatter.format(c.endTime),
                "source_record_id" to c.metadata.id,
                "source_app" to sourceAppName
            ))
        }

        // 5. Exercise Sessions
        bundle.exercise.forEach { ex ->
            val durationMinutes = Duration.between(ex.startTime, ex.endTime).toMinutes().toDouble()
            records.add(mapOf(
                "data_type" to "exercise",
                "value" to durationMinutes,
                "unit" to "minutes",
                "recorded_at" to isoFormatter.format(ex.startTime),
                "end_time" to isoFormatter.format(ex.endTime),
                "source_record_id" to ex.metadata.id,
                "source_app" to sourceAppName
            ))
        }

        // 6. Hydration
        bundle.hydration.forEach { h ->
            val liters = h.volume.inLiters
            records.add(mapOf(
                "data_type" to "hydration",
                "value" to liters,
                "unit" to "liters",
                "recorded_at" to isoFormatter.format(h.startTime),
                "end_time" to isoFormatter.format(h.endTime),
                "source_record_id" to h.metadata.id,
                "source_app" to sourceAppName
            ))
        }

        // 7. Heart Rate
        bundle.heartRate.forEach { hr ->
            val avgBpm = if (hr.samples.isNotEmpty()) {
                hr.samples.map { it.beatsPerMinute }.average()
            } else {
                72.0
            }
            records.add(mapOf(
                "data_type" to "heart_rate",
                "value" to avgBpm,
                "unit" to "bpm",
                "recorded_at" to isoFormatter.format(hr.startTime),
                "end_time" to isoFormatter.format(hr.endTime),
                "source_record_id" to hr.metadata.id,
                "source_app" to sourceAppName
            ))
        }

        return mapOf(
            "source_type" to "HEALTH_CONNECT",
            "source_app" to sourceAppName,
            "device_info" to "Android ${android.os.Build.MODEL} (API ${android.os.Build.VERSION.SDK_INT})",
            "records" to records
        )
    }
}
