"""
Unit & Integration Tests for Adaptive Demo Sessions and Real-User Personalization.
"""

from datetime import date
from app.extensions import db
from app.models.user import User
from app.models.activity import DailyActivity
from app.services.demo_service import DemoSessionService
from app.services.scoring_service import ScoringService
from app.services.drift_service import RoutineDriftService
from app.services.assistant_service import WellnessAssistantService


def test_demo_session_variation_across_seeds(app):
    """Verify demo session seeds produce consistent but distinct physiological patterns."""
    with app.app_context():
        demo_u = User.query.filter_by(is_demo=True).first()
        if not demo_u:
            demo_u = User(name="Alex Taylor (Demo)", email="demo@wellness.ai", role="user", is_demo=True)
            demo_u.set_password("DemoPass123!")
            db.session.add(demo_u)
            db.session.commit()

        # Seed 1: Steady
        res1 = DemoSessionService.sync_demo_session(demo_u.id, session_seed=1)
        today = date.today()
        act1 = DailyActivity.query.filter_by(user_id=demo_u.id, date=today).first()
        steps1 = act1.steps
        assert steps1 == 7842
        assert act1.sleep_hours == 7.1

        # Seed 2: Shifted active
        res2 = DemoSessionService.sync_demo_session(demo_u.id, session_seed=2)
        act2 = DailyActivity.query.filter_by(user_id=demo_u.id, date=today).first()
        steps2 = act2.steps
        assert steps2 == 9104
        assert act2.sleep_hours == 6.5
        assert steps2 != steps1

        # Seed 3: Recovery
        res3 = DemoSessionService.sync_demo_session(demo_u.id, session_seed=3)
        act3 = DailyActivity.query.filter_by(user_id=demo_u.id, date=today).first()
        steps3 = act3.steps
        assert steps3 == 6931
        assert act3.sleep_hours == 7.8
        assert steps3 != steps2


def test_demo_uses_same_scoring_and_drift_engines(app):
    """Verify demo user utilizes the real scoring and drift services rather than hardcoded demo strings."""
    with app.app_context():
        demo_u = User.query.filter_by(is_demo=True).first()
        if not demo_u:
            demo_u = User(name="Alex Taylor (Demo)", email="demo@wellness.ai", role="user", is_demo=True)
            demo_u.set_password("DemoPass123!")
            db.session.add(demo_u)
            db.session.commit()

        today = date.today()
        DemoSessionService.sync_demo_session(demo_u.id, session_seed=1)

        score_rec = ScoringService.calculate_daily_wellness_score(user_id=demo_u.id, target_date=today)
        assert score_rec is not None
        assert 0 <= score_rec.total_score <= 100

        drift = RoutineDriftService.detect_routine_drift(user_id=demo_u.id, target_date=today)
        assert drift is not None
        assert "has_drift" in drift


def test_real_empty_user_does_not_receive_fabricated_data(app):
    """Verify brand-new real user is never given synthetic demo metrics."""
    with app.app_context():
        real_user = User(name="Brand New Real User", email="real_empty@example.com", role="user", is_demo=False)
        real_user.set_password("RealPass123!")
        db.session.add(real_user)
        db.session.commit()

        acts = DailyActivity.query.filter_by(user_id=real_user.id).all()
        assert len(acts) == 0

        drift = RoutineDriftService.detect_routine_drift(user_id=real_user.id, target_date=date.today())
        assert drift["status"] == "insufficient_history"
        assert "learning" in drift["drift_summary"].lower() or "still" in drift["drift_summary"].lower()


def test_ai_companion_answers_meal_and_day_queries(app, test_user):
    """Verify assistant returns actionable structured responses for meals and day planning."""
    with app.app_context():
        # Query for day planning
        day_res = WellnessAssistantService.answer_query(
            user_id=test_user.id,
            user_message="Build my day"
        )
        assert "reply" in day_res
        assert "5 connected stages" in day_res["reply"] or "Morning" in day_res["reply"]
        assert len(day_res.get("actions", [])) > 0

        # Query for vegetarian dinner
        meal_res = WellnessAssistantService.answer_query(
            user_id=test_user.id,
            user_message="Give me a vegetarian dinner"
        )
        assert "dinner" in meal_res["reply"].lower() or "vegetarian" in meal_res["reply"].lower()
        assert len(meal_res.get("actions", [])) > 0
