# Vitalis AI — Android Health Connect Companion Bridge

The **Vitalis Health Bridge** is a dedicated, lightweight Android companion application designed to bridge mobile health telemetry into the **Vitalis AI Wellness Intelligence Platform** via **Android Health Connect**.

> **Architecture Philosophy**: Vitalis is a context-aware web platform. A standard mobile browser cannot directly access Android Health Connect hardware/sensor APIs. The Android Bridge acts strictly as an authenticated **Health Data Bridge**—reading permitted health data, normalizing it, deduplicating it, and sending it securely to the Vitalis Flask backend.

---

## 1. Integration Architecture

```
[ Google Fit / Smartwatch ]
          ↓ (on-device sync)
[ Android Health Connect ]  (Google's modern unified health storage)
          ↓ (granular read permissions)
[ Vitalis Android Bridge ]   (com.vitalis.bridge: Kotlin + AndroidX Health Connect)
          ↓ (HTTPS POST /api/health/sync with Bearer token)
[ Vitalis Flask API ]        (Multi-stage validation + Range limits + Deduplication)
          ↓
[ SQLite / PostgreSQL ]      (DailyActivity + HealthSyncRecord)
          ↓
[ Vitalis Intelligence ]     (Routine Drift + Baselines + Explainable Recommendations)
```

---

## 2. Why Android Health Connect? (Not Direct Google Fit REST APIs)

Google Fit REST APIs are being deprecated by Google during 2026. Health Connect is Android's modern, on-device, privacy-preserving standard for health and fitness data.
- **Privacy First**: Granular permissions per health metric; users can review or revoke access at any time in system settings.
- **Future-Proof**: Supports Google Fit, Samsung Health, Whoop, Oura, Garmin, and any other Health Connect-compatible app as data sources without needing vendor-specific APIs.

---

## 3. Permissions Requested

Vitalis requests **only the minimum data types** required for lifestyle and wellness support:

| Permission | Health Connect Record Type | Purpose in Vitalis |
|---|---|---|
| `READ_STEPS` | `StepsRecord` | Daily movement patterns and baseline drift |
| `READ_SLEEP` | `SleepSessionRecord` | Sleep duration, consistency, and recovery |
| `READ_DISTANCE` | `DistanceRecord` | Walking and running distance tracking |
| `READ_ACTIVE_CALORIES_BURNED` | `ActiveCaloriesBurnedRecord` | Metabolic activity expenditure |
| `READ_EXERCISE` | `ExerciseSessionRecord` | Workout frequency and duration |
| `READ_HEART_RATE` | `HeartRateRecord` | Resting heart rate stability |
| `READ_HYDRATION` | `HydrationRecord` | Daily fluid balance and hydration focus |

*Note: Vitalis never requests clinical records, medical history, or unrelated sensitive categories.*

---

## 4. Initial Testing with Google Fit

If you currently have Google Fit installed on your Android phone, you can immediately test the automated sync flow:

### Step 1: Link Google Fit to Health Connect
1. Open the **Google Fit** app on your phone.
2. Tap **Profile** → **Settings** (gear icon).
3. Toggle on **"Sync Fit with Health Connect"**.
4. Allow Google Fit to write steps, sleep, distance, and activity to Health Connect.

### Step 2: Configure the Vitalis Bridge
1. Open the Vitalis web application on your phone (e.g. via VS Code Port Forwarding tunnel).
2. Log in and navigate to **Profile** → **Connected Data**.
3. Copy your unique **Bridge Sync Token**.
4. Open the **Vitalis Health Bridge** Android app.
5. Enter your server base URL (e.g., `https://your-tunnel.devtunnels.ms` or `http://10.0.2.2:5000` for Android emulator).
6. Paste your **Bridge Sync Token** and tap **Save Connection**.

### Step 3: Grant Health Connect Permissions & Sync
1. Tap **Connect Health Data**.
2. When the system Health Connect permission dialog appears, grant the requested read permissions.
3. Tap **Sync Now**.
4. The bridge normalizes the data, sends it to `/api/health/sync`, and displays:
   - `Health data connected ✓`
   - `Last synced: Today, [Time]`
5. Return to the Vitalis web dashboard to see your synced steps, sleep, and routine drift insights live!

---

## 5. Security & Privacy Guarantees

- **Server-Side Validation**: All incoming payloads pass through schema validation, physiological range checks, duplicate prevention, and outlier screening.
- **Zero Raw PII in Logs**: Tokens, authorizations, and raw health records are stripped from server logs.
- **Complete User Ownership**: Every record is strictly associated with the authenticated user ID; data is never mixed between users.
- **Disconnect Anytime**: Users can pause or disconnect synchronization with a single tap in either the bridge app or the web profile.
- **Manual Fallback**: Manual activity entry remains fully functional at all times.
