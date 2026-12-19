"""
Health Sync Normalization & Data Trust Service.
Executes the multi-stage data trust pipeline:
Schema Validation -> Range Validation -> Duplicate Check -> Source Check -> Outlier Check -> Confidence Assignment -> Daily Aggregation.
"""

import json
import logging
from typing import Dict, Any, List, Optional, Tuple
from datetime import datetime, date
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from flask import current_app

from app.extensions import db
from app.models.health_source import HealthDataSource, HealthSyncRecord
from app.models.activity import DailyActivity
from app.models.audit_log import AuditLog
from app.services.scoring_service import ScoringService

logger = logging.getLogger("wellness.health_sync")


class HealthSyncService:
    """Manages secure health data ingestion, deduplication, trust verification, and daily aggregation."""

    # Reasonable physiological limits for range validation (exceeding these rejects with 422)
    HARD_LIMITS = {
        "steps": (0, 120_000),          # > 120k/day rejected as impossible/malformed
        "sleep": (0.0, 24.0),           # > 24h impossible
        "distance": (0.0, 150_000.0),   # meters
        "calories": (0.0, 15_000.0),    # kcal
        "exercise": (0.0, 1440.0),      # minutes in a day
        "heart_rate": (25.0, 260.0),    # bpm
        "hydration": (0.0, 20.0),       # liters
        "weight": (20.0, 350.0),        # kg
        "blood_pressure_systolic": (50.0, 260.0),   # mmHg
        "blood_pressure_diastolic": (30.0, 180.0),  # mmHg
        "blood_glucose": (20.0, 600.0),             # mg/dL
        "oxygen_saturation": (50.0, 100.0),         # %
        "respiratory_rate": (4.0, 60.0),            # breaths/min
    }

    # Soft limits for outlier detection (exceeding flags outlier and reduces confidence, but does not discard)
    SOFT_LIMITS = {
        "steps": 40_000,
        "sleep": 16.0,
        "calories": 6_000.0,
        "exercise": 360.0,
        "heart_rate_high": 200.0,
        "heart_rate_low": 38.0,
        "hydration": 8.0,
    }

    # Timezone Helper
    @classmethod
    def _get_timezone(cls):
        """Retrieve configured timezone for user health records, defaulting to Asia/Kolkata."""
        from zoneinfo import ZoneInfo
        tz_name = current_app.config.get("USER_TIMEZONE", "Asia/Kolkata") if current_app else "Asia/Kolkata"
        try:
            return ZoneInfo(tz_name)
        except Exception:
            return ZoneInfo("UTC")

    # Token Helpers
    @classmethod
    def get_serializer(cls) -> URLSafeTimedSerializer:
        secret = current_app.config.get("SECRET_KEY", "vitalis-secret-key-fallback")
        return URLSafeTimedSerializer(secret_key=secret, salt="vitalis-health-bridge-sync")

    @classmethod
    def generate_sync_token(cls, user_id: int) -> str:
        """Generate a cryptographically signed bridge sync token for the user."""
        s = cls.get_serializer()
        return s.dumps({"uid": user_id, "iat": int(datetime.utcnow().timestamp())})

    @classmethod
    def verify_sync_token(cls, token: str, max_age: int = 60 * 60 * 24 * 90) -> Optional[int]:
        """Verify signed sync token and return user_id. Valid for 90 days by default."""
        s = cls.get_serializer()
        try:
            data = s.loads(token, max_age=max_age)
            return data.get("uid")
        except (BadSignature, SignatureExpired, Exception):
            return None

    @classmethod
    def validate_record(cls, record: Dict[str, Any]) -> Tuple[bool, Optional[str], bool, Optional[str], float]:
        """
        Validate single health record against schema and physiological ranges.
        Returns: (is_valid, validation_error, is_outlier, outlier_reason, confidence)
        """
        data_type = str(record.get("data_type", "")).lower().strip()
        if not data_type or data_type not in cls.HARD_LIMITS:
            return False, f"Unsupported or missing data_type: '{data_type}'", False, None, 0.0

        try:
            val = float(record.get("value", 0))
        except (ValueError, TypeError):
            return False, f"Invalid numeric value for {data_type}: {record.get('value')}", False, None, 0.0

        min_val, max_val = cls.HARD_LIMITS[data_type]
        if val < min_val or val > max_val:
            return False, f"{data_type.capitalize()} value {val} is outside acceptable range [{min_val}, {max_val}]", False, None, 0.0

        # Outlier and confidence checking
        is_outlier = False
        outlier_reason = None
        confidence = 1.0

        if data_type == "steps" and val > cls.SOFT_LIMITS["steps"]:
            is_outlier = True
            outlier_reason = f"Recorded step volume ({int(val):,}) is unusually elevated."
            confidence = 0.65
        elif data_type == "sleep" and val > cls.SOFT_LIMITS["sleep"]:
            is_outlier = True
            outlier_reason = f"Recorded sleep duration ({val:.1f}h) is unusually long."
            confidence = 0.65
        elif data_type == "hydration" and val > cls.SOFT_LIMITS["hydration"]:
            is_outlier = True
            outlier_reason = f"Recorded water intake ({val:.1f}L) is unusually high."
            confidence = 0.70
        elif data_type == "exercise" and val > cls.SOFT_LIMITS["exercise"]:
            is_outlier = True
            outlier_reason = f"Recorded exercise duration ({int(val)}m) is unusually high."
            confidence = 0.70
        elif data_type == "heart_rate":
            if val > cls.SOFT_LIMITS["heart_rate_high"] or val < cls.SOFT_LIMITS["heart_rate_low"]:
                is_outlier = True
                outlier_reason = f"Heart rate reading ({int(val)} bpm) is outside typical resting bounds."
                confidence = 0.75

        return True, None, is_outlier, outlier_reason, confidence

    @classmethod
    def ingest_sync_batch(
        cls,
        user_id: int,
        payload: Dict[str, Any],
        source_type: str = "HEALTH_CONNECT",
        source_app: Optional[str] = None
    ) -> Dict[str, Any]:
        """
        Full ingestion pipeline:
        1. Validate source metadata & connection
        2. Validate each record in payload
        3. Deduplicate against existing source_record_id entries
        4. Persist valid HealthSyncRecord rows
        5. Aggregate into DailyActivity for affected dates
        6. Recalculate wellness scores for affected dates
        7. Audit sync transaction
        """
        records_data = payload.get("records")
        if not isinstance(records_data, list):
            raise ValueError("Payload must contain a 'records' list.")

        # Ensure health data source record exists for user
        source = HealthDataSource.query.filter_by(user_id=user_id, source_type=source_type).first()
        if not source:
            source = HealthDataSource(
                user_id=user_id,
                source_type=source_type,
                source_name="Health Connect" if source_type == "HEALTH_CONNECT" else "Connected Health Data",
                status="CONNECTED",
                device_info=payload.get("device_info", "Android Bridge"),
            )
            db.session.add(source)
            db.session.flush()
        else:
            source.status = "CONNECTED"
            if payload.get("device_info"):
                source.device_info = payload.get("device_info")

        synced_records = []
        skipped_duplicates = 0
        flagged_outliers = 0
        affected_dates = set()

        for rec in records_data:
            # 1. Schema & Range validation
            is_valid, err_msg, is_outlier, outlier_reason, confidence = cls.validate_record(rec)
            if not is_valid:
                logger.warning(f"Health sync record rejected: {err_msg}")
                raise ValueError(err_msg)

            # 2. Parse timestamps (store as UTC naive, compute target_date in user timezone)
            user_tz = cls._get_timezone()
            from zoneinfo import ZoneInfo
            utc_tz = ZoneInfo("UTC")

            rec_timestamp_str = rec.get("recorded_at")
            if not rec_timestamp_str:
                rec_dt = datetime.utcnow()
                rec_local = rec_dt.replace(tzinfo=utc_tz).astimezone(user_tz)
            else:
                try:
                    raw_dt = datetime.fromisoformat(str(rec_timestamp_str).replace("Z", "+00:00"))
                    if raw_dt.tzinfo is not None:
                        rec_dt = raw_dt.astimezone(utc_tz).replace(tzinfo=None)
                        rec_local = raw_dt.astimezone(user_tz)
                    else:
                        rec_dt = raw_dt
                        rec_local = raw_dt.replace(tzinfo=utc_tz).astimezone(user_tz)
                except Exception:
                    rec_dt = datetime.utcnow()
                    rec_local = rec_dt.replace(tzinfo=utc_tz).astimezone(user_tz)

            end_dt = None
            end_local = None
            if rec.get("end_time"):
                try:
                    raw_end = datetime.fromisoformat(str(rec.get("end_time")).replace("Z", "+00:00"))
                    if raw_end.tzinfo is not None:
                        end_dt = raw_end.astimezone(utc_tz).replace(tzinfo=None)
                        end_local = raw_end.astimezone(user_tz)
                    else:
                        end_dt = raw_end
                        end_local = raw_end.replace(tzinfo=utc_tz).astimezone(user_tz)
                except Exception:
                    pass

            target_date = rec_local.date()
            affected_dates.add(target_date)
            if end_local:
                affected_dates.add(end_local.date())

            source_record_id = rec.get("source_record_id")
            # 3. Deduplication check: Has this external record already been synced?
            if source_record_id:
                existing = HealthSyncRecord.query.filter_by(
                    user_id=user_id,
                    source_record_id=source_record_id
                ).first()
                if existing:
                    skipped_duplicates += 1
                    continue

            if is_outlier:
                flagged_outliers += 1

            app_name = rec.get("source_app") or source_app or payload.get("source_app", "Health Connect")

            sync_entry = HealthSyncRecord(
                user_id=user_id,
                source_id=source.id,
                source_record_id=source_record_id,
                data_type=rec["data_type"].lower().strip(),
                recorded_at=rec_dt,
                end_time=end_dt,
                value=float(rec["value"]),
                unit=rec.get("unit", "count"),
                confidence=confidence,
                is_outlier=is_outlier,
                outlier_reason=outlier_reason,
                source_app=app_name,
            )
            db.session.add(sync_entry)
            synced_records.append(sync_entry)

            if sync_entry.data_type == "weight":
                try:
                    from app.models.user import User
                    u = User.query.get(user_id)
                    if u and u.profile and sync_entry.value > 0:
                        u.profile.weight_kg = sync_entry.value
                        u.profile.calculate_metrics()
                except Exception as ex:
                    logger.warning(f"Failed to update profile weight from sync: {ex}")

        db.session.flush()

        # 4. Aggregate health records into DailyActivity for each affected date
        for act_date in affected_dates:
            cls._aggregate_date_activities(user_id=user_id, target_date=act_date, source_name=source.source_name)

        # 5. Update HealthDataSource last_sync
        source.last_sync_at = datetime.utcnow()
        source.last_sync_status = "SUCCESS"
        source.last_error_message = None
        db.session.commit()

        # 6. Recalculate wellness scores for affected dates
        for act_date in affected_dates:
            try:
                ScoringService.calculate_daily_wellness_score(user_id=user_id, target_date=act_date, persist=True)
            except Exception as e:
                logger.warning(f"Error recalculating wellness score after sync: {e}")

        # 6b. Refresh daily recommendation with newly synchronized data
        try:
            from app.services.recommendation_service import RecommendationService
            RecommendationService.generate_daily_recommendation(user_id=user_id, target_date=date.today(), force_refresh=True)
        except Exception as e:
            logger.warning(f"Error refreshing daily recommendation after sync: {e}")

        # 7. Audit log (Never stores raw health data in logs per privacy specification)
        audit_entry = AuditLog(
            user_id=user_id,
            action="HEALTH_DATA_SYNC_COMPLETED",
            details_json=json.dumps({
                "source_type": source_type,
                "synced_count": len(synced_records),
                "skipped_duplicates": skipped_duplicates,
                "flagged_outliers": flagged_outliers,
                "dates_affected": [d.isoformat() for d in affected_dates],
            }),
        )
        db.session.add(audit_entry)
        db.session.commit()

        return {
            "status": "success",
            "synced_count": len(synced_records),
            "skipped_duplicates": skipped_duplicates,
            "flagged_outliers": flagged_outliers,
            "dates_affected": [d.isoformat() for d in affected_dates],
            "last_sync_at": source.last_sync_at.isoformat(),
        }

    @classmethod
    def _aggregate_date_activities(cls, user_id: int, target_date: date, source_name: str = "Health Connect") -> DailyActivity:
        """
        Aggregates all synced records for a given date into the user's DailyActivity row.
        Preserves existing manual notes/mood while updating synced health metrics.
        Properly handles interval records by summing per source app and taking max across sources.
        """
        from datetime import time
        from collections import defaultdict
        from zoneinfo import ZoneInfo

        user_tz = cls._get_timezone()
        utc_tz = ZoneInfo("UTC")

        start_local = datetime.combine(target_date, time.min).replace(tzinfo=user_tz)
        end_local = datetime.combine(target_date, time.max).replace(tzinfo=user_tz)
        start_dt = start_local.astimezone(utc_tz).replace(tzinfo=None)
        end_dt = end_local.astimezone(utc_tz).replace(tzinfo=None)

        records = HealthSyncRecord.query.filter(
            HealthSyncRecord.user_id == user_id,
            db.or_(
                db.and_(
                    HealthSyncRecord.end_time.is_(None),
                    HealthSyncRecord.recorded_at >= start_dt,
                    HealthSyncRecord.recorded_at <= end_dt,
                ),
                db.and_(
                    HealthSyncRecord.end_time.isnot(None),
                    HealthSyncRecord.recorded_at <= end_dt,
                    HealthSyncRecord.end_time > start_dt,
                )
            )
        ).all()

        steps_by_app = defaultdict(int)
        calories_by_app = defaultdict(float)
        exercise_by_app = defaultdict(int)
        water_by_app = defaultdict(float)
        sleep_by_app = defaultdict(float)

        confidence_values = []
        has_outlier = False

        for r in records:
            confidence_values.append(r.confidence)
            if r.is_outlier:
                has_outlier = True

            app_name = r.source_app or "default"

            if r.data_type == "steps":
                steps_by_app[app_name] += int(r.value)
            elif r.data_type == "sleep":
                if r.unit == "hours":
                    sleep_by_app[app_name] += r.value
                elif r.unit in ["minutes", "min"]:
                    sleep_by_app[app_name] += (r.value / 60.0)
                else:
                    sleep_by_app[app_name] += r.value
            elif r.data_type == "hydration":
                water_by_app[app_name] += r.value
            elif r.data_type == "exercise":
                exercise_by_app[app_name] += int(r.value)
            elif r.data_type == "calories":
                calories_by_app[app_name] += r.value

        total_steps = max(steps_by_app.values()) if steps_by_app else 0
        total_sleep_h = max(sleep_by_app.values()) if sleep_by_app else 0.0
        total_water_l = max(water_by_app.values()) if water_by_app else 0.0
        total_exercise_m = max(exercise_by_app.values()) if exercise_by_app else 0
        total_calories = max(calories_by_app.values()) if calories_by_app else 0.0

        avg_conf = float(sum(confidence_values) / len(confidence_values)) if confidence_values else 1.0

        activity = DailyActivity.query.filter_by(user_id=user_id, date=target_date).first()
        if not activity:
            activity = DailyActivity(
                user_id=user_id,
                date=target_date,
                steps=total_steps,
                water_liters=round(total_water_l, 2),
                sleep_hours=round(total_sleep_h, 1),
                exercise_minutes=total_exercise_m,
                calories_burned=round(total_calories, 1) if total_calories > 0 else None,
                data_source="HEALTH_CONNECT",
                source_name=f"Synced from {source_name}",
                confidence_score=round(avg_conf, 2),
                last_synced_at=datetime.utcnow(),
                is_anomaly=has_outlier,
                anomaly_reason="Unusual activity readings flagged for review" if has_outlier else None,
            )
            db.session.add(activity)
        else:
            # Update only if synced values are present or overwrite previously synced values
            if total_steps > 0 or activity.data_source == "HEALTH_CONNECT":
                activity.steps = total_steps
            if total_sleep_h > 0:
                activity.sleep_hours = round(total_sleep_h, 1)
            if total_water_l > 0:
                activity.water_liters = round(total_water_l, 2)
            if total_exercise_m > 0 or activity.data_source == "HEALTH_CONNECT":
                activity.exercise_minutes = total_exercise_m
            if total_calories > 0 or activity.data_source == "HEALTH_CONNECT":
                activity.calories_burned = round(total_calories, 1) if total_calories > 0 else None

            activity.data_source = "HEALTH_CONNECT"
            activity.source_name = f"Synced from {source_name}"
            activity.confidence_score = round(avg_conf, 2)
            activity.last_synced_at = datetime.utcnow()
            if has_outlier:
                activity.is_anomaly = True
                activity.anomaly_reason = "Activity data looks unusual"

        db.session.flush()
        return activity

    @classmethod
    def aggregate_user_date(cls, user_id: int, target_date: date) -> Optional[DailyActivity]:
        """Aggregate HealthSyncRecords for a specific date if any exist."""
        from datetime import time
        source = HealthDataSource.query.filter_by(user_id=user_id, source_type="HEALTH_CONNECT").first()
        source_name = source.source_name if source else "Health Connect"
        start_dt = datetime.combine(target_date, time.min)
        end_dt = datetime.combine(target_date, time.max)

        has_records = HealthSyncRecord.query.filter(
            HealthSyncRecord.user_id == user_id,
            db.or_(
                db.and_(HealthSyncRecord.recorded_at >= start_dt, HealthSyncRecord.recorded_at <= end_dt),
                db.and_(HealthSyncRecord.end_time.isnot(None), HealthSyncRecord.end_time >= start_dt, HealthSyncRecord.end_time <= end_dt),
                db.and_(HealthSyncRecord.recorded_at <= start_dt, HealthSyncRecord.end_time.isnot(None), HealthSyncRecord.end_time >= end_dt),
            )
        ).first() is not None

        if has_records:
            act = cls._aggregate_date_activities(user_id=user_id, target_date=target_date, source_name=source_name)
            db.session.commit()
            return act
        return None

    @classmethod
    def reaggregate_all_user_records(cls, user_id: int) -> int:
        """
        Re-aggregate all historical HealthSyncRecords for a user across all dates.
        Recalculates DailyActivity and daily wellness scores.
        """
        source = HealthDataSource.query.filter_by(user_id=user_id, source_type="HEALTH_CONNECT").first()
        source_name = source.source_name if source else "Health Connect"

        records = HealthSyncRecord.query.filter_by(user_id=user_id).all()
        if not records:
            return 0

        dates_to_reagg = set()
        for r in records:
            dates_to_reagg.add(r.recorded_at.date())
            if r.end_time:
                dates_to_reagg.add(r.end_time.date())

        for act_date in sorted(dates_to_reagg):
            cls._aggregate_date_activities(user_id=user_id, target_date=act_date, source_name=source_name)
            try:
                ScoringService.calculate_daily_wellness_score(user_id=user_id, target_date=act_date, persist=True)
            except Exception:
                pass

        db.session.commit()

        # Refresh today's recommendation
        try:
            from app.services.recommendation_service import RecommendationService
            RecommendationService.generate_daily_recommendation(user_id=user_id, target_date=date.today(), force_refresh=True)
        except Exception:
            pass

        return len(dates_to_reagg)

    @classmethod
    def get_development_diagnostics(cls, user_id: int) -> Dict[str, Any]:
        """
        DEVELOPMENT ONLY: Telemetry and pipeline verification inspection.
        Provides transparent tracking of:
        - Health Connect sync timestamp & record count
        - Today's synced steps, 7-day average steps, sleep, hydration, exercise averages
        - BMI, BMR, consistency score, goal/activity encoding
        - Exact 18-feature vector sent to the production model
        - Active model name (HistGradientBoostingClassifier)
        - Predicted recommendation category and confidence
        - Fallback status and data source provenance
        """
        from datetime import date, timedelta
        import numpy as np
        from app.models.user import User
        from app.models.wellness_score import WellnessScore
        from app.ml.feature_engineering import extract_features_from_history
        from app.services.recommendation_service import RecommendationService

        today = date.today()
        source = HealthDataSource.query.filter_by(user_id=user_id, source_type="HEALTH_CONNECT").first()
        records_count = HealthSyncRecord.query.filter_by(user_id=user_id).count()

        # Check or aggregate today's activity
        today_act = DailyActivity.query.filter_by(user_id=user_id, date=today).first()
        if not today_act:
            today_act = cls.aggregate_user_date(user_id=user_id, target_date=today)

        # 7-day window
        week_ago = today - timedelta(days=6)
        recent_7d = DailyActivity.query.filter(
            DailyActivity.user_id == user_id,
            DailyActivity.date >= week_ago,
            DailyActivity.date <= today,
        ).order_by(DailyActivity.date.asc()).all()

        steps_7d = [a.steps for a in recent_7d]
        avg_7d_steps = float(np.mean(steps_7d)) if steps_7d else 0.0
        avg_sleep = float(np.mean([a.sleep_hours for a in recent_7d])) if recent_7d else 0.0
        avg_hydration = float(np.mean([a.water_liters for a in recent_7d])) if recent_7d else 0.0
        avg_exercise = float(np.mean([a.exercise_minutes for a in recent_7d])) if recent_7d else 0.0

        user = User.query.get(user_id)
        profile = user.profile if user else None
        profile_dict = profile.to_dict() if profile else {
            "age": 30, "gender": "other", "height_cm": 170.0, "weight_kg": 70.0,
            "activity_level": "moderately_active", "dietary_preference": "balanced", "health_goal": "maintenance"
        }

        # 14-day history for ML features
        two_weeks_ago = today - timedelta(days=14)
        recent_14d = DailyActivity.query.filter(
            DailyActivity.user_id == user_id,
            DailyActivity.date >= two_weeks_ago,
            DailyActivity.date <= today,
        ).order_by(DailyActivity.date.desc()).all()
        act_dicts = [a.to_dict() for a in recent_14d]

        score_rec = WellnessScore.query.filter_by(user_id=user_id).order_by(WellnessScore.date.desc()).first()
        recent_score = score_rec.total_score if score_rec else None

        features = extract_features_from_history(
            profile_dict=profile_dict,
            recent_activities=act_dicts,
            recent_wellness_score=recent_score,
        )

        pred_service = RecommendationService.get_prediction_service()
        pred_res = pred_service.predict_recommendation_category(
            profile_dict=profile_dict,
            recent_activities=act_dicts,
            recent_wellness_score=recent_score,
        )

        # Determine data source for features
        synced_in_window = sum(1 for a in recent_14d if a.data_source == "HEALTH_CONNECT")
        if synced_in_window > 0 and len(recent_14d) > 0:
            data_source_label = f"HEALTH_CONNECT ({synced_in_window}/{len(recent_14d)} recent days synced via DailyActivity)"
        elif synced_in_window > 0:
            data_source_label = "HEALTH_CONNECT"
        else:
            data_source_label = "MANUAL / DEFAULT"

        # Latest sync telemetry & audit log
        latest_audit = AuditLog.query.filter(
            AuditLog.user_id == user_id,
            AuditLog.action == "HEALTH_DATA_SYNC_COMPLETED"
        ).order_by(AuditLog.id.desc()).first()

        audit_details = {}
        if latest_audit and latest_audit.details_json:
            try:
                audit_details = json.loads(latest_audit.details_json)
            except Exception:
                pass

        user_tz = cls._get_timezone()
        from zoneinfo import ZoneInfo
        from datetime import time
        utc_tz = ZoneInfo("UTC")
        start_local = datetime.combine(today, time.min).replace(tzinfo=user_tz)
        end_local = datetime.combine(today, time.max).replace(tzinfo=user_tz)
        today_start_dt = start_local.astimezone(utc_tz).replace(tzinfo=None)
        today_end_dt = end_local.astimezone(utc_tz).replace(tzinfo=None)

        today_sync_records = HealthSyncRecord.query.filter(
            HealthSyncRecord.user_id == user_id,
            db.or_(
                db.and_(
                    HealthSyncRecord.end_time.is_(None),
                    HealthSyncRecord.recorded_at >= today_start_dt,
                    HealthSyncRecord.recorded_at <= today_end_dt,
                ),
                db.and_(
                    HealthSyncRecord.end_time.isnot(None),
                    HealthSyncRecord.recorded_at <= today_end_dt,
                    HealthSyncRecord.end_time > today_start_dt,
                )
            )
        ).order_by(HealthSyncRecord.recorded_at.asc()).all()

        today_step_records = [r for r in today_sync_records if r.data_type == "steps"]
        total_steps_sent_today = sum(int(r.value) for r in today_step_records)
        source_packages_today = list({r.source_app for r in today_sync_records if r.source_app})

        earliest_ts = today_sync_records[0].recorded_at.isoformat() if today_sync_records else None
        latest_ts = None
        if today_sync_records:
            latest_rec = max(today_sync_records, key=lambda r: r.end_time or r.recorded_at)
            latest_ts = (latest_rec.end_time or latest_rec.recorded_at).isoformat()

        step_breakdown = [
            {
                "id": r.id,
                "source_record_id": r.source_record_id,
                "source_app": r.source_app,
                "recorded_at": r.recorded_at.isoformat(),
                "end_time": r.end_time.isoformat() if r.end_time else None,
                "value": int(r.value),
                "unit": r.unit,
                "is_test_artifact": bool(r.source_record_id and r.source_record_id.startswith("hc_")),
            }
            for r in today_step_records
        ]

        latest_sync_telemetry = {
            "audit_id": latest_audit.id if latest_audit else None,
            "last_sync_timestamp": latest_audit.timestamp.isoformat() if latest_audit else None,
            "records_received_in_last_sync": audit_details.get("synced_count", 0),
            "skipped_duplicates_in_last_sync": audit_details.get("skipped_duplicates", 0),
            "device_info": source.device_info if source else None,
            "timezone_used": str(user_tz),
            "today_window_utc": f"{today_start_dt.isoformat()} to {today_end_dt.isoformat()}",
            "today_step_records_count": len(today_step_records),
            "today_total_steps_received": total_steps_sent_today,
            "today_source_packages": source_packages_today,
            "today_earliest_timestamp": earliest_ts,
            "today_latest_timestamp": latest_ts,
            "today_step_records_breakdown": step_breakdown,
        }

        return {
            "_environment": "DEVELOPMENT ONLY",
            "last_health_connect_sync_at": source.last_sync_at.isoformat() if (source and source.last_sync_at) else None,
            "health_connect_records_count": records_count,
            "today_synced_steps": today_act.steps if today_act else 0,
            "today_date": today.isoformat(),
            "has_today_activity": today_act is not None,
            "today_data_source": today_act.data_source if today_act else "NONE",
            "seven_day_average_steps": round(avg_7d_steps, 1),
            "sleep_average": round(avg_sleep, 2),
            "hydration_average": round(avg_hydration, 2),
            "exercise_average": round(avg_exercise, 1),
            "bmi": profile.bmi if profile else features.get("bmi"),
            "bmr": profile.bmr if profile else features.get("bmr"),
            "consistency": features.get("consistency_score", 0.0),
            "goal_activity_encoding": {
                "health_goal": profile_dict.get("health_goal"),
                "activity_level": profile_dict.get("activity_level"),
                "gender": profile_dict.get("gender"),
                "dietary_preference": profile_dict.get("dietary_preference"),
            },
            "exact_18_feature_vector": features,
            "active_model_name": pred_res.get("model_name", "HistGradientBoosting"),
            "active_model_version": pred_res.get("model_version", "v1.0.0"),
            "predicted_recommendation_category": pred_res.get("category"),
            "model_confidence": pred_res.get("confidence"),
            "is_fallback": pred_res.get("is_fallback", False),
            "fallback_level": pred_res.get("fallback_level", "none"),
            "data_source_for_features": data_source_label,
            "device_info": source.device_info if source else None,
            "latest_sync_telemetry": latest_sync_telemetry,
        }

    @classmethod
    def get_connection_status(cls, user_id: int) -> Dict[str, Any]:
        """Retrieve connection and sync status for user."""
        source = HealthDataSource.query.filter_by(user_id=user_id, source_type="HEALTH_CONNECT").first()
        if not source or source.status == "NOT_CONNECTED":
            return {
                "connected": False,
                "status": "NOT_CONNECTED",
                "label": "Not connected",
                "last_sync_formatted": None,
                "device_info": None,
            }

        last_sync_fmt = None
        if source.last_sync_at:
            # User-friendly relative or short format
            now = datetime.utcnow()
            delta = now - source.last_sync_at
            if delta.total_seconds() < 120:
                last_sync_fmt = "Just now"
            elif delta.total_seconds() < 3600:
                mins = int(delta.total_seconds() // 60)
                last_sync_fmt = f"{mins}m ago"
            elif source.last_sync_at.date() == now.date():
                last_sync_fmt = f"Today, {source.last_sync_at.strftime('%I:%M %p')}"
            elif delta.days == 1:
                last_sync_fmt = f"Yesterday, {source.last_sync_at.strftime('%I:%M %p')}"
            else:
                last_sync_fmt = source.last_sync_at.strftime("%b %d, %I:%M %p")

        return {
            "connected": source.status == "CONNECTED",
            "status": source.status,
            "label": "Connected ✓" if source.status == "CONNECTED" else source.status.replace("_", " ").title(),
            "last_sync_formatted": last_sync_fmt,
            "last_sync_at": source.last_sync_at.isoformat() if source.last_sync_at else None,
            "source_name": source.source_name,
            "device_info": source.device_info,
        }
