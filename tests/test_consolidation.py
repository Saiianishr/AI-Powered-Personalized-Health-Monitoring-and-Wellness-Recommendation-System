"""
Unit & Integration Tests for Product Consolidation & Immersive UX Upgrade.
Verifies:
- Navigation consolidation (6 primary tabs: Dashboard, Activity, Plan, Insights, AI Companion, Profile)
- Unified Plan page (/plan) with Today's Focus, Day Timeline, Meal Flow, Movement, and FuseButton
- Unified Insights page (/insights) with Wellness Story, What Changed, Baseline, Drift, and Weekly Story
- Legacy route 302 redirects (/recommendations -> /plan, /meals -> /plan, /progress -> /insights, /weekly-report -> /insights)
- VitalisFuseButton integration and attributes
- AI Companion routing to unified /plan and /insights destinations
"""

from datetime import date
from app.extensions import db
from app.models.user import User
from app.services.activity_service import ActivityService
from app.services.assistant_service import WellnessAssistantService


def test_navigation_consolidation(authenticated_client):
    """Verify primary navigation contains only the 6 consolidated primary tabs."""
    res = authenticated_client.get("/dashboard")
    assert res.status_code == 200
    html = res.data.decode("utf-8")

    # Consolidated primary navigation tabs
    assert 'id="nav-dashboard"' in html
    assert 'id="nav-activity"' in html
    assert 'id="nav-plan"' in html
    assert 'id="nav-insights"' in html

    # AI Companion is launched via the dedicated floating launcher button
    assert 'id="vitalis-companion-launcher"' in html
    assert 'id="nav-assistant"' not in html

    # Legacy separate tabs must NOT exist in the primary navigation menu
    assert 'id="nav-recommendations"' not in html
    assert 'id="nav-meals"' not in html
    assert 'id="nav-progress"' not in html
    assert 'id="nav-weekly-report"' not in html


def test_legacy_route_redirects(authenticated_client):
    """Verify legacy routes perform clean 302 redirects to unified /plan and /insights."""
    res_rec = authenticated_client.get("/recommendations")
    assert res_rec.status_code == 302
    assert "/plan" in res_rec.location

    res_meals = authenticated_client.get("/meals")
    assert res_meals.status_code == 302
    assert "/plan" in res_meals.location

    res_prog = authenticated_client.get("/progress?days=7")
    assert res_prog.status_code == 302
    assert "/insights" in res_prog.location

    res_rep = authenticated_client.get("/weekly-report")
    assert res_rep.status_code == 302
    assert "/insights" in res_rep.location


def test_unified_plan_page(authenticated_client, test_user, app):
    """Verify /plan delivers Today's Focus, Day Timeline, Smart Meal Flow, and FuseButton."""
    with app.app_context():
        ActivityService.log_daily_activity(
            user_id=test_user.id,
            entry_date=date.today(),
            steps=8200,
            water_liters=2.5,
            sleep_hours=7.4,
            exercise_minutes=35,
        )

    res = authenticated_client.get("/plan")
    assert res.status_code == 200
    html = res.data.decode("utf-8")

    # Plan Core Elements
    assert "Your Plan" in html
    assert "Today's Priority" in html
    assert "✦ Build My Day" in html
    assert "Today's Smart Meal Flow" in html
    assert "Movement Guidance" in html
    assert "Rest &amp; Recovery" in html or "Rest & Recovery" in html
    assert "Explore YouTube Recipes" in html

    # FuseButton attributes present on recipe cards
    assert 'data-fuse-btn="youtube"' in html
    assert 'vitalis-fuse-btn' in html


def test_unified_insights_page(authenticated_client, test_user, app):
    """Verify /insights delivers Wellness Story, What Changed, Baseline, Drift, and Weekly Story."""
    with app.app_context():
        ActivityService.log_daily_activity(
            user_id=test_user.id,
            entry_date=date.today(),
            steps=8500,
            water_liters=2.6,
            sleep_hours=7.5,
            exercise_minutes=40,
        )

    res = authenticated_client.get("/insights?days=7")
    assert res.status_code == 200
    html = res.data.decode("utf-8")

    # Insights Core Elements
    assert "Your Wellness Story" in html
    assert "What Changed This Week" in html
    assert "Personal Baseline Comparison" in html
    assert "Routine Drift Intelligence" in html
    assert "Keep Doing" in html
    assert "Try Next" in html
    assert "Weekly Behavioral &amp; Wellness Report" in html or "Weekly Behavioral & Wellness Report" in html
    assert "Visual Analytics" in html
    assert "progressStepsChart" in html


def test_ai_companion_consolidated_actions(app, test_user):
    """Verify AI Companion routes answers and action buttons to /plan and /insights."""
    with app.app_context():
        # Query 1: Day planning -> Plan
        res1 = WellnessAssistantService.answer_query(user_id=test_user.id, user_message="Build my day")
        urls1 = [a["url"] for a in res1.get("actions", [])]
        assert any("/plan" in u for u in urls1)

        # Query 2: Meal suggestion -> Plan
        res2 = WellnessAssistantService.answer_query(user_id=test_user.id, user_message="What should I eat today?")
        urls2 = [a["url"] for a in res2.get("actions", [])]
        assert any("/plan" in u for u in urls2)

        # Query 3: Trends / Progress -> Insights
        res3 = WellnessAssistantService.answer_query(user_id=test_user.id, user_message="How am I doing this week?")
        urls3 = [a["url"] for a in res3.get("actions", [])]
        assert any("/insights" in u for u in urls3)


def test_fuse_button_assets_included(authenticated_client):
    """Verify base template links fuse-button.css and fuse-button.js."""
    res = authenticated_client.get("/dashboard")
    assert res.status_code == 200
    html = res.data.decode("utf-8")

    assert "css/components/fuse-button.css" in html
    assert "js/components/fuse-button.js" in html
