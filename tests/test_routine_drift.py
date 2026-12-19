"""
Comprehensive Tests for Personal Baseline Calculation, Routine Drift Intelligence, and Explainable Recommendations.
Covers:
- Personal baseline calculated strictly from user's own longitudinal history
- Insufficient history (< 3 days) handled gracefully without false alerts
- Stable routine shows no false drift
- Meaningful shifts trigger routine drift with neutral, non-diagnostic wording
- Recommendation engine provides explainable factors without internal model jargon
- AI Companion grounded queries return factual responses and honest missing data notices
"""

from datetime import date, timedelta
import pytest

from app.models.user import User
from app.models.health_profile import HealthProfile
from app.models.activity import DailyActivity
from app.models.wellness_score import WellnessScore
from app.services.drift_service import RoutineDriftService
from app.services.recommendation_service import RecommendationService
from app.services.assistant_service import WellnessAssistantService
from app.services.scoring_service import ScoringService
from app.extensions import db


def test_insufficient_history_returns_learning_state(app, test_user):
    """Verify that fewer than 3 logged days returns 'Still learning your routine' without false drift."""
    with app.app_context():
        # User has only 1 logged day
        act = DailyActivity(
            user_id=test_user.id,
            date=date.today() - timedelta(days=1),
            steps=7000,
            sleep_hours=7.5,
            water_liters=2.5,
            exercise_minutes=30
        )
        db.session.add(act)
        db.session.commit()

        baseline = RoutineDriftService.calculate_personal_baseline(user_id=test_user.id)
        assert baseline["status"] == "insufficient_history"
        assert "Still learning your routine" in baseline["message"]

        drift = RoutineDriftService.detect_routine_drift(user_id=test_user.id)
        assert drift["has_drift"] is False
        assert drift["status"] == "insufficient_history"
        assert "Still learning your routine" in drift["drift_summary"]


def test_stable_routine_has_no_false_alert(app, test_user):
    """Verify that a steady behavioral routine produces no false drift alerts."""
    with app.app_context():
        # Seed 7 consistent days
        today = date.today()
        for i in range(1, 8):
            act = DailyActivity(
                user_id=test_user.id,
                date=today - timedelta(days=i),
                steps=7500,
                sleep_hours=7.2,
                water_liters=2.4,
                exercise_minutes=35
            )
            db.session.add(act)
        db.session.commit()

        baseline = RoutineDriftService.calculate_personal_baseline(user_id=test_user.id)
        assert baseline["status"] == "established"
        assert baseline["baseline"]["steps_mean"] == pytest.approx(7500, rel=0.1)

        drift = RoutineDriftService.detect_routine_drift(user_id=test_user.id, target_date=today)
        assert drift["has_drift"] is False
        assert "steady and consistent" in drift["drift_summary"]


def test_meaningful_shift_triggers_routine_drift_neutrally(app, test_user):
    """Verify that a sharp drop in sleep and steps triggers routine drift with neutral non-diagnostic wording."""
    with app.app_context():
        today = date.today()
        # Seed baseline days 3 to 10 (normal pattern: 8,000 steps, 7.5h sleep, 2.5L water)
        for i in range(3, 11):
            act = DailyActivity(
                user_id=test_user.id,
                date=today - timedelta(days=i),
                steps=8000,
                sleep_hours=7.5,
                water_liters=2.5,
                exercise_minutes=40
            )
            db.session.add(act)

        # Seed recent days 1 and 2 (drift pattern: 2,000 steps, 4.8h sleep, 1.0L water)
        for i in range(1, 3):
            act = DailyActivity(
                user_id=test_user.id,
                date=today - timedelta(days=i),
                steps=2000,
                sleep_hours=4.8,
                water_liters=1.0,
                exercise_minutes=0
            )
            db.session.add(act)
        db.session.commit()

        drift = RoutineDriftService.detect_routine_drift(user_id=test_user.id, target_date=today)
        assert drift["has_drift"] is True
        assert "Your routine looks different this week" in drift["drift_summary"]

        # Neutral language check: Must not claim medical illness or disease
        text = str(drift).lower()
        for forbidden in ["depression", "insomnia disorder", "pathology", "disease", "diagnosis"]:
            assert forbidden not in text

        # Check detected dimensions
        dim_names = [d["name"] for d in drift["dimensions"] if d["status"] == "lower"]
        assert "Sleep" in dim_names
        assert "Daily Movement" in dim_names


def test_recommendation_explainability_no_jargon(app, test_user):
    """Verify recommendations provide clear, human-understandable factors without internal model jargon."""
    with app.app_context():
        rec = RecommendationService.generate_daily_recommendation(user_id=test_user.id, force_refresh=True)
        assert rec is not None
        assert rec.explanation is not None

        # Verify no internal model jargon is exposed
        exp = rec.explanation
        for jargon in ["Model A", "Classifier X", "Rule 17", "Threshold 0.82", "RandomForestClassifier", "xgboost"]:
            assert jargon not in exp

        focus = RecommendationService.get_focus_item(rec, user_id=test_user.id)
        assert focus["title"] is not None
        assert focus["icon"] is not None
        assert focus["why"] is not None


def test_ai_companion_answers_with_grounded_data(app, test_user):
    """Verify AI Companion retrieves real database telemetry and gives honest answers for missing data."""
    with app.app_context():
        # Query where data is coming from (currently manual)
        res_source = WellnessAssistantService.answer_query(test_user.id, "Where is my data coming from?")
        assert "manually" in res_source["reply"].lower() or "health connect" in res_source["reply"].lower()

        # Query why score changed when score is not logged
        res_score = WellnessAssistantService.answer_query(test_user.id, "Why did my score change?")
        assert ("enough recent data" in res_score["reply"].lower() or "score is" in res_score["reply"].lower() or "pending" in res_score["reply"].lower())

        # Query what changed this week when history is insufficient
        res_change = WellnessAssistantService.answer_query(test_user.id, "What changed this week?")
        assert ("enough recent data" in res_change["reply"].lower() or "routine" in res_change["reply"].lower())
