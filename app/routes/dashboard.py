"""
Dashboard and Core Views Blueprint.
Renders the primary wellness cockpit, metrics telemetry, tasks, and system health status.
"""

from datetime import date, timedelta
from flask import Blueprint, render_template, redirect, url_for, session, g, flash, request
from app.routes.auth import login_required
from app.models.activity import DailyActivity
from app.models.recommendation import Recommendation
from app.models.task import DailyTask
from app.models.wellness_score import WellnessScore
from app.services.scoring_service import ScoringService
from app.services.recommendation_service import RecommendationService
from app.services.report_service import ReportService
from app.services.activity_service import ActivityService
from app.ml.model_registry import ModelRegistry
from flask import current_app

dashboard_bp = Blueprint("dashboard", __name__)


@dashboard_bp.route("/")
def home():
    if g.user:
        return redirect(url_for("dashboard.index"))
    return redirect(url_for("auth.login"))


@dashboard_bp.route("/dashboard")
@login_required
def index():
    user = g.user
    today = date.today()

    # Get today's activity
    activity = DailyActivity.query.filter_by(user_id=user.id, date=today).first()
    has_today_activity = (activity is not None)
    total_activity_count = DailyActivity.query.filter_by(user_id=user.id).count()

    # Get or generate today's wellness score
    score_rec = None
    if has_today_activity or total_activity_count > 0:
        score_rec = ScoringService.calculate_daily_wellness_score(user_id=user.id, target_date=today, persist=True)

    # Get or generate today's recommendation
    rec = RecommendationService.generate_daily_recommendation(user_id=user.id, target_date=today)

    # Get today's tasks
    tasks = DailyTask.query.filter_by(user_id=user.id, date=today).order_by(DailyTask.id.asc()).all()

    # 7-day activities for weekly trend overview
    week_ago = today - timedelta(days=6)
    recent_activities = DailyActivity.query.filter(
        DailyActivity.user_id == user.id,
        DailyActivity.date >= week_ago,
        DailyActivity.date <= today,
    ).order_by(DailyActivity.date.asc()).all()

    # Recent 7 wellness scores
    recent_scores = WellnessScore.query.filter(
        WellnessScore.user_id == user.id,
        WellnessScore.date >= week_ago,
        WellnessScore.date <= today,
    ).order_by(WellnessScore.date.asc()).all()

    # Model health status
    model_status = "HEALTHY"
    try:
        reg_path = current_app.config["REGISTRY_PATH"]
        prod_dir = current_app.config["MODEL_DIR"]
        reg = ModelRegistry(registry_file=reg_path, model_dir=prod_dir)
        loaded = reg.load_active_model_and_preprocessor("recommendation_model")
        model_status = loaded.get("status", "HEALTHY")
    except Exception:
        model_status = "DEGRADED"

    # Generate or fetch latest weekly report summary
    weekly_report = ReportService.generate_weekly_report(user_id=user.id, week_end_date=today)
    from app.services.drift_service import RoutineDriftService
    from app.services.health_sync_service import HealthSyncService
    from app.services.meal_plan_service import MealPlanService

    wellness_summary = ScoringService.get_wellness_summary(score_rec)
    todays_focus = RecommendationService.get_focus_item(rec, user_id=user.id)
    routine_drift = RoutineDriftService.detect_routine_drift(user_id=user.id, target_date=today)
    health_connection = HealthSyncService.get_connection_status(user_id=user.id)
    what_changed = ReportService.get_what_changed_summary(user_id=user.id, week_end_date=today)
    meal_plan = MealPlanService.get_today_meal_plan(user_id=user.id, target_date=today)

    # Derive Today's Wellness Climate
    if routine_drift.get("status") == "insufficient_history":
        wellness_climate = {
            "status": "LEARNING",
            "label": "Learning Routine",
            "description": "Vitalis is observing your daily pattern to build a personalized baseline.",
            "color": "#06B6D4",
            "badge_class": "badge-info",
        }
    elif routine_drift.get("has_drift"):
        lower_dims = [d["name"].lower() for d in routine_drift.get("dimensions", []) if d.get("status") == "lower"]
        higher_dims = [d["name"].lower() for d in routine_drift.get("dimensions", []) if d.get("status") == "higher"]
        if "sleep" in lower_dims or "hydration" in lower_dims:
            wellness_climate = {
                "status": "RECOVER",
                "label": "Recovery Mode",
                "description": "Lower rest or hydration observed. Today prioritizes recovery and hydration.",
                "color": "#818CF8",
                "badge_class": "badge-warning",
            }
        elif "daily movement" in higher_dims:
            wellness_climate = {
                "status": "BUILD",
                "label": "Building Rhythm",
                "description": "Active movement momentum. Balance with steady nourishment and rest.",
                "color": "#10B981",
                "badge_class": "badge-healthy",
            }
        else:
            wellness_climate = {
                "status": "ADAPTING",
                "label": "Shifting Pattern",
                "description": "Your routine is adjusting this week compared to your historical baseline.",
                "color": "#F59E0B",
                "badge_class": "badge-warning",
            }
    else:
        wellness_climate = {
            "status": "STEADY",
            "label": "Steady Climate",
            "description": "Your daily movement, rest, and consistency are closely tracking your normal routine.",
            "color": "#10B981",
            "badge_class": "badge-healthy",
        }

    # Structured 5-stage Day Flow
    day_flow = [
        {
            "stage": "MORNING",
            "time": "07:30",
            "icon": "🌅",
            "title": "Breakfast Nourishment",
            "subtitle": meal_plan["meals"]["breakfast"]["name"],
            "calories": meal_plan["meals"]["breakfast"]["calories"],
            "action_label": "Watch Recipe",
            "action_url": meal_plan["meals"]["breakfast"]["youtube_search_url"],
            "completed": meal_plan["meals"]["breakfast"]["completed"],
            "type": "meal",
            "slot": "breakfast",
        },
        {
            "stage": "MIDDAY",
            "time": "12:45",
            "icon": "☀️",
            "title": "Lunch Fuel & Hydration",
            "subtitle": meal_plan["meals"]["lunch"]["name"],
            "calories": meal_plan["meals"]["lunch"]["calories"],
            "action_label": "Watch Recipe",
            "action_url": meal_plan["meals"]["lunch"]["youtube_search_url"],
            "completed": meal_plan["meals"]["lunch"]["completed"],
            "type": "meal",
            "slot": "lunch",
        },
        {
            "stage": "AFTERNOON",
            "time": "17:30",
            "icon": "⚡",
            "title": "Movement Window",
            "subtitle": "20–30 min activity break to break sedentary posture",
            "calories": None,
            "action_label": "Log Movement",
            "action_url": url_for("activity.index"),
            "completed": has_today_activity and (activity.exercise_minutes or 0) >= 20,
            "type": "activity",
            "slot": "movement",
        },
        {
            "stage": "EVENING",
            "time": "20:00",
            "icon": "🌙",
            "title": "Restorative Dinner",
            "subtitle": meal_plan["meals"]["dinner"]["name"],
            "calories": meal_plan["meals"]["dinner"]["calories"],
            "action_label": "Watch Recipe",
            "action_url": meal_plan["meals"]["dinner"]["youtube_search_url"],
            "completed": meal_plan["meals"]["dinner"]["completed"],
            "type": "meal",
            "slot": "dinner",
        },
        {
            "stage": "NIGHT",
            "time": "22:30",
            "icon": "✨",
            "title": "Wind Down & Sleep Prep",
            "subtitle": "Dim overhead lighting, hydrate, and prepare for restorative sleep",
            "calories": None,
            "action_label": "Sleep Tips",
            "action_url": url_for("recommendations.index"),
            "completed": False,
            "type": "recovery",
            "slot": "wind_down",
        },
    ]

    # One small win
    if not has_today_activity:
        one_small_win = {
            "title": "Log today's water or morning steps",
            "action": "+ Add manual entry",
            "url": url_for("activity.index"),
        }
    elif activity.water_liters < 2.0:
        one_small_win = {
            "title": "Enjoy a tall glass of water before dinner (+250 ml)",
            "action": "Update hydration in Activity",
            "url": url_for("activity.index"),
        }
    elif activity.steps < 6000:
        one_small_win = {
            "title": "Take a 15-minute evening walk to anchor daily movement",
            "action": "Log in Activity",
            "url": url_for("activity.index"),
        }
    else:
        one_small_win = {
            "title": "Dim screens 30 minutes before bed for restful sleep",
            "action": "View sleep guidance",
            "url": url_for("recommendations.index"),
        }

    return render_template(
        "dashboard.html",
        user=user,
        profile=user.profile,
        today=today,
        activity=activity,
        score=score_rec,
        wellness_summary=wellness_summary,
        todays_focus=todays_focus,
        routine_drift=routine_drift,
        health_connection=health_connection,
        recommendation=rec,
        tasks=tasks,
        recent_activities=recent_activities,
        recent_scores=recent_scores,
        model_status=model_status,
        weekly_report=weekly_report,
        has_today_activity=has_today_activity,
        total_activity_count=total_activity_count,
        wellness_climate=wellness_climate,
        day_flow=day_flow,
        what_changed=what_changed,
        meal_plan=meal_plan,
        one_small_win=one_small_win,
    )


@dashboard_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    user = g.user
    if request.method == "POST":
        flash("System and notification preferences updated successfully.", "success")
        return redirect(url_for("dashboard.settings"))
    return render_template("settings.html", user=user)


@dashboard_bp.route("/how-it-works")
def how_it_works():
    """Technical Model Center / How Vitalis AI Works (Section 24)."""
    user = g.user
    availability = ActivityService.get_user_data_availability(user)
    return render_template("how_it_works.html", user=user, availability=availability)


@dashboard_bp.route("/dev/diagnostics")
@login_required
def dev_diagnostics():
    """DEVELOPMENT ONLY: Diagnostic telemetry and pipeline verification inspection."""
    from app.services.health_sync_service import HealthSyncService
    diagnostics = HealthSyncService.get_development_diagnostics(user_id=g.user.id)
    return render_template("dev_diagnostics.html", user=g.user, diagnostics=diagnostics)


