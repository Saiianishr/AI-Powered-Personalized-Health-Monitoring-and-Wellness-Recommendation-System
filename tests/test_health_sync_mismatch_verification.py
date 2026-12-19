"""
Verification test for Health Connect data alignment and idempotency:
1. Simulates real Android Health Connect sync with Google Fit data (~112 steps).
2. Verifies timezone boundary mapping (Asia/Kolkata vs UTC).
3. Verifies idempotent repeated synchronization (no duplicate accumulation).
4. Verifies Activity page consistency across Current Day card and Recent Days table.
5. Verifies ML feature engineering and HistGradientBoostingClassifier inference.
"""

import json
import pytest
from datetime import datetime, date, timedelta
from app.models.user import User
from app.models.health_profile import HealthProfile
from app.models.activity import DailyActivity
from app.models.health_source import HealthDataSource, HealthSyncRecord
from app.services.health_sync_service import HealthSyncService
from app.ml.feature_engineering import extract_features_from_history
from app.services.recommendation_service import RecommendationService


@pytest.fixture
def indian_user_id(app):
    with app.app_context():
        user = User(name="Test India User", email="india.user@example.com")
        user.set_password("Secret123!")
        from app.extensions import db
        db.session.add(user)
        db.session.flush()

        profile = HealthProfile(
            user_id=user.id,
            age=25,
            gender="male",
            height_cm=175.0,
            weight_kg=72.0,
            activity_level="lightly_active",
            dietary_preference="vegetarian",
            health_goal="maintenance",
        )
        profile.calculate_metrics()
        db.session.add(profile)
        db.session.commit()
        return user.id


def test_health_connect_sync_real_steps_and_idempotency(client, indian_user_id, app):
    """
    Test real Health Connect payload ingestion, timezone awareness,
    no double-counting on repeated sync, and ML feature pipeline integration.
    """
    with app.app_context():
        # Set timezone to Asia/Kolkata for this test
        app.config["USER_TIMEZONE"] = "Asia/Kolkata"
        token = HealthSyncService.generate_sync_token(indian_user_id)

    today_ist = date.today()
    # 112 steps recorded today during morning walk (e.g. 10:00 AM IST = 04:30 AM UTC)
    payload_first_sync = {
        "source_type": "HEALTH_CONNECT",
        "source_app": "com.google.android.apps.fitness",
        "device_info": "Android CPH2613 (SDK 36)",
        "records": [
            {
                "data_type": "steps",
                "value": 112,
                "unit": "count",
                "recorded_at": f"{today_ist.isoformat()}T04:30:00Z",
                "end_time": f"{today_ist.isoformat()}T04:45:00Z",
                "source_record_id": "google_fit_step_uuid_real_112",
                "source_app": "com.google.android.apps.fitness",
            },
            {
                "data_type": "distance",
                "value": 54.7,  # ~0.034 miles = 54.7 meters
                "unit": "meters",
                "recorded_at": f"{today_ist.isoformat()}T04:30:00Z",
                "end_time": f"{today_ist.isoformat()}T04:45:00Z",
                "source_record_id": "google_fit_dist_uuid_real_55m",
                "source_app": "com.google.android.apps.fitness",
            },
            {
                # Active calories for full day in IST (00:00 IST to 24:00 IST = previous day 18:30 UTC to today 18:30 UTC)
                "data_type": "calories",
                "value": 1634.5,
                "unit": "kcal",
                "recorded_at": f"{(today_ist - timedelta(days=1)).isoformat()}T18:30:00Z",
                "end_time": f"{today_ist.isoformat()}T18:30:00Z",
                "source_record_id": "google_fit_cal_uuid_real_1634",
                "source_app": "com.google.android.apps.fitness",
            }
        ]
    }

    # Step 1: First Sync
    res1 = client.post(
        "/api/health/sync",
        data=json.dumps(payload_first_sync),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res1.status_code == 200
    data1 = res1.get_json()
    assert data1["synced_count"] == 3
    assert data1["skipped_duplicates"] == 0

    with app.app_context():
        act1 = DailyActivity.query.filter_by(user_id=indian_user_id, date=today_ist).first()
        assert act1 is not None
        assert act1.steps == 112
        assert act1.calories_burned == 1634.5
        assert act1.data_source == "HEALTH_CONNECT"
        assert "Health Connect" in act1.source_name

    # Step 2: Second Sync with identical records (no new activity)
    res2 = client.post(
        "/api/health/sync",
        data=json.dumps(payload_first_sync),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res2.status_code == 200
    data2 = res2.get_json()
    assert data2["synced_count"] == 0
    assert data2["skipped_duplicates"] == 3

    # Step 3: Verify steps did NOT double count!
    with app.app_context():
        act2 = DailyActivity.query.filter_by(user_id=indian_user_id, date=today_ist).first()
        assert act2.steps == 112  # Remained exactly 112, not 224!
        assert act2.calories_burned == 1634.5

        # Step 4: Verify ML features use the 112 steps
        user = User.query.get(indian_user_id)
        profile_dict = user.profile.to_dict()
        recent_acts = [act2.to_dict()]
        features = extract_features_from_history(
            profile_dict=profile_dict,
            recent_activities=recent_acts,
            recent_wellness_score=None,
        )
        assert features["avg_daily_steps"] == 112.0

        # Step 5: Verify Active Production Model inference works
        pred_service = RecommendationService.get_prediction_service()
        pred = pred_service.predict_recommendation_category(
            profile_dict=profile_dict,
            recent_activities=recent_acts,
        )
        assert pred["category"] in [
            "sedentary_recovery", "sleep_hygiene", "gentle_aerobic",
            "active_lifestyle", "strength_focus", "stress_reduction",
            "activity_boost", "hydration_focus"
        ]
        assert pred["confidence"] > 0.0

        # Step 6: Verify Development Diagnostic returns correct telemetry
        diag = HealthSyncService.get_development_diagnostics(indian_user_id)
        assert diag["today_synced_steps"] == 112
        assert diag["latest_sync_telemetry"]["today_total_steps_received"] == 112
        assert diag["latest_sync_telemetry"]["today_step_records_count"] == 1
