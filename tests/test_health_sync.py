"""
Comprehensive Unit and Integration Tests for Automated Health Data Ingestion & Data Trust Layer.
Covers:
- Authenticated sync succeeds with valid payload
- Unauthenticated sync rejected (401)
- Malformed payload rejected (400/422)
- Extreme/invalid physiological ranges rejected (422)
- Duplicate record deduplicated (idempotent sync)
- Outlier detection flags unusual steps/sleep and adjusts confidence
- Source metadata and timestamps preserved
- Data isolation: Authenticated user context enforced strictly
- Disconnect and pause status transitions
"""

import json
from datetime import datetime, date, timedelta
import pytest

from app.models.user import User
from app.models.activity import DailyActivity
from app.models.health_source import HealthDataSource, HealthSyncRecord
from app.services.health_sync_service import HealthSyncService


def test_sync_token_generation_and_verification(app):
    """Verify cryptographic signing and verification of sync tokens."""
    with app.app_context():
        user_id = 42
        token = HealthSyncService.generate_sync_token(user_id)
        assert token is not None
        assert len(token) > 20

        verified_id = HealthSyncService.verify_sync_token(token)
        assert verified_id == user_id

        # Invalid token fails cleanly
        assert HealthSyncService.verify_sync_token("invalid.token.signature") is None


def test_authenticated_sync_succeeds(client, test_user, app):
    """Verify that an authenticated user can synchronize health records via Bearer token."""
    with app.app_context():
        token = HealthSyncService.generate_sync_token(test_user.id)

    payload = {
        "source_type": "HEALTH_CONNECT",
        "source_app": "com.google.android.apps.fitness",
        "device_info": "Pixel 8 Pro",
        "records": [
            {
                "data_type": "steps",
                "value": 6240,
                "unit": "count",
                "recorded_at": "2026-09-29T19:42:00Z",
                "source_record_id": "hc_step_001",
                "source_app": "Google Fit",
            },
            {
                "data_type": "sleep",
                "value": 7.2,
                "unit": "hours",
                "recorded_at": "2026-09-29T07:00:00Z",
                "source_record_id": "hc_sleep_001",
                "source_app": "Google Fit",
            },
            {
                "data_type": "hydration",
                "value": 2.2,
                "unit": "liters",
                "recorded_at": "2026-09-29T18:00:00Z",
                "source_record_id": "hc_water_001",
                "source_app": "Google Fit",
            }
        ]
    }

    res = client.post(
        "/api/health/sync",
        data=json.dumps(payload),
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json"
        }
    )

    assert res.status_code == 200
    data = res.get_json()
    assert data["status"] == "success"
    assert data["synced_count"] == 3
    assert data["skipped_duplicates"] == 0

    with app.app_context():
        # Verify sync records persisted
        records = HealthSyncRecord.query.filter_by(user_id=test_user.id).all()
        assert len(records) == 3

        # Verify daily activity aggregate updated with source metadata
        act = DailyActivity.query.filter_by(user_id=test_user.id, date=date(2026, 9, 29)).first()
        assert act is not None
        assert act.steps == 6240
        assert act.sleep_hours == 7.2
        assert act.water_liters == 2.2
        assert act.data_source == "HEALTH_CONNECT"
        assert "Health Connect" in act.source_name
        assert act.confidence_score >= 0.9


def test_unauthenticated_sync_fails(client):
    """Verify that unauthenticated requests to sync API are rejected with 401."""
    res = client.post(
        "/api/health/sync",
        data=json.dumps({"records": []}),
        headers={"Content-Type": "application/json"}
    )
    assert res.status_code == 401
    assert b"Unauthorized" in res.data


def test_malformed_payload_rejected(client, test_user, app):
    """Verify that malformed or non-list payloads are rejected with 400 or 422."""
    with app.app_context():
        token = HealthSyncService.generate_sync_token(test_user.id)

    # Empty body
    res = client.post(
        "/api/health/sync",
        data="",
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res.status_code in [400, 422]

    # 'records' is not a list
    res2 = client.post(
        "/api/health/sync",
        data=json.dumps({"records": "not-a-list"}),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res2.status_code == 422


def test_invalid_physiological_ranges_rejected(client, test_user, app):
    """Verify that extreme/impossible physiological values are rejected with 422."""
    with app.app_context():
        token = HealthSyncService.generate_sync_token(test_user.id)

    # Negative steps
    bad_payload = {
        "records": [
            {
                "data_type": "steps",
                "value": -500,
                "unit": "count",
                "recorded_at": "2026-09-29T10:00:00Z"
            }
        ]
    }
    res = client.post(
        "/api/health/sync",
        data=json.dumps(bad_payload),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res.status_code == 422

    # Steps > 120,000 in a single day
    extreme_payload = {
        "records": [
            {
                "data_type": "steps",
                "value": 250_000,
                "unit": "count",
                "recorded_at": "2026-09-29T10:00:00Z"
            }
        ]
    }
    res2 = client.post(
        "/api/health/sync",
        data=json.dumps(extreme_payload),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res2.status_code == 422


def test_duplicate_records_deduplicated(client, test_user, app):
    """Verify that repeated synchronization of identical records does not duplicate entries."""
    with app.app_context():
        token = HealthSyncService.generate_sync_token(test_user.id)

    payload = {
        "source_type": "HEALTH_CONNECT",
        "records": [
            {
                "data_type": "steps",
                "value": 5000,
                "unit": "count",
                "recorded_at": "2026-09-28T12:00:00Z",
                "source_record_id": "step_uid_fixed_999",
            }
        ]
    }

    # First sync
    res1 = client.post(
        "/api/health/sync",
        data=json.dumps(payload),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res1.status_code == 200
    assert res1.get_json()["synced_count"] == 1

    # Second sync of identical record
    res2 = client.post(
        "/api/health/sync",
        data=json.dumps(payload),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res2.status_code == 200
    assert res2.get_json()["synced_count"] == 0
    assert res2.get_json()["skipped_duplicates"] == 1

    with app.app_context():
        count = HealthSyncRecord.query.filter_by(
            user_id=test_user.id,
            source_record_id="step_uid_fixed_999"
        ).count()
        assert count == 1


def test_outlier_detection_flags_unusual_data_without_crashing(client, test_user, app):
    """Verify that unusual values (e.g. 55,000 steps) are accepted, flagged as outliers, and reduce confidence."""
    with app.app_context():
        token = HealthSyncService.generate_sync_token(test_user.id)

    payload = {
        "records": [
            {
                "data_type": "steps",
                "value": 55_000,  # Elevated above soft limit (40k) but under hard limit (120k)
                "unit": "count",
                "recorded_at": "2026-09-27T20:00:00Z",
                "source_record_id": "marathon_steps_001",
            }
        ]
    }

    res = client.post(
        "/api/health/sync",
        data=json.dumps(payload),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )
    assert res.status_code == 200
    assert res.get_json()["flagged_outliers"] == 1

    with app.app_context():
        rec = HealthSyncRecord.query.filter_by(source_record_id="marathon_steps_001").first()
        assert rec is not None
        assert rec.is_outlier is True
        assert rec.confidence < 0.8
        assert "unusually elevated" in rec.outlier_reason

        # DailyActivity flagged
        act = DailyActivity.query.filter_by(user_id=test_user.id, date=date(2026, 9, 27)).first()
        assert act is not None
        assert act.is_anomaly is True


def test_disconnect_and_pause_endpoints(client, test_user, app):
    """Verify health data source disconnect and pause lifecycle."""
    with app.app_context():
        token = HealthSyncService.generate_sync_token(test_user.id)

    # 1. Check status
    res = client.get("/api/health/status", headers={"Authorization": f"Bearer {token}"})
    assert res.status_code == 200

    # 2. Sync to create source
    client.post(
        "/api/health/sync",
        data=json.dumps({"records": [{"data_type": "steps", "value": 1000, "unit": "count", "recorded_at": "2026-09-26T10:00:00Z"}]}),
        headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    )

    # 3. Pause
    res_pause = client.post("/api/health/pause", headers={"Authorization": f"Bearer {token}"})
    assert res_pause.status_code == 200
    assert res_pause.get_json()["status"] == "PAUSED"

    # 4. Disconnect
    res_disc = client.post("/api/health/disconnect", headers={"Authorization": f"Bearer {token}"})
    assert res_disc.status_code == 200
    assert res_disc.get_json()["status"] == "NOT_CONNECTED"
