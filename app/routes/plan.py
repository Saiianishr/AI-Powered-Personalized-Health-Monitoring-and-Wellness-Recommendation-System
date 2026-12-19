"""
Vitalis AI — Consolidated Plan Blueprint.
Unifies Recommendations, Smart Meal Flow, Movement, Recovery, and YouTube Recipe Discovery.
Route: /plan
"""

from datetime import date
from flask import Blueprint, render_template, redirect, url_for, flash, g, request, jsonify
from app.routes.auth import login_required
from app.extensions import db
from app.models.task import DailyTask
from app.models.activity import DailyActivity
from app.services.recommendation_service import RecommendationService
from app.services.meal_plan_service import MealPlanService
from app.services.drift_service import RoutineDriftService
from app.services.scoring_service import ScoringService

plan_bp = Blueprint("plan", __name__)


@plan_bp.route("/plan")
@login_required
def index():
    user = g.user
    today = date.today()

    # 1. Daily Recommendation & Focus
    rec = RecommendationService.generate_daily_recommendation(user_id=user.id, target_date=today)
    todays_focus = RecommendationService.get_focus_item(rec, user_id=user.id)
    routine_drift = RoutineDriftService.detect_routine_drift(user_id=user.id, target_date=today)
    tasks = DailyTask.query.filter_by(user_id=user.id, date=today).order_by(DailyTask.id.asc()).all()

    # 2. Smart Meal Flow
    meal_plan = MealPlanService.get_today_meal_plan(user_id=user.id, target_date=today)

    # 3. Interactive Day Flow Stages
    today_act = DailyActivity.query.filter_by(user_id=user.id, date=today).first()
    day_flow = [
        {
            "id": "morning",
            "time": "07:30",
            "title": "Morning Nourishment",
            "desc": f"{meal_plan['meals']['breakfast']['name']} · High-protein nourishment",
            "action_label": "Watch Recipe",
            "action_url": meal_plan['meals']['breakfast'].get('search_url', 'https://www.youtube.com'),
            "is_recipe": True,
            "meal_type": "breakfast",
            "status": "ready",
        },
        {
            "id": "midday",
            "time": "12:45",
            "title": "Midday Recharge",
            "desc": f"{meal_plan['meals']['lunch']['name']} · Sustained afternoon energy",
            "action_label": "Watch Recipe",
            "action_url": meal_plan['meals']['lunch'].get('search_url', 'https://www.youtube.com'),
            "is_recipe": True,
            "meal_type": "lunch",
            "status": "ready",
        },
        {
            "id": "afternoon",
            "time": "17:00",
            "title": "Active Movement",
            "desc": "20–30 min moderate movement to break sedentary posture",
            "action_label": "View Routine",
            "action_url": "#movement-section",
            "is_recipe": False,
            "status": "ready",
        },
        {
            "id": "evening",
            "time": "19:30",
            "title": "Balanced Dinner",
            "desc": f"{meal_plan['meals']['dinner']['name']} · Light, easily digestible meal",
            "action_label": "Watch Recipe",
            "action_url": meal_plan['meals']['dinner'].get('search_url', 'https://www.youtube.com'),
            "is_recipe": True,
            "meal_type": "dinner",
            "status": "ready",
        },
        {
            "id": "night",
            "time": "22:00",
            "title": "Restorative Wind Down",
            "desc": "Dim blue light, 200ml chamomile or warm water, prep for 7.5h rest",
            "action_label": "View Sleep Hygiene",
            "action_url": "#recovery-section",
            "is_recipe": False,
            "status": "ready",
        },
    ]

    # Categorize recommendations into Movement, Recovery, and Other
    exercise_guidance = rec.get_exercise_guidance() if rec else {}
    diet_guidance = rec.get_diet_guidance() if rec else {}

    return render_template(
        "plan.html",
        user=user,
        profile=user.profile,
        today=today,
        recommendation=rec,
        todays_focus=todays_focus,
        routine_drift=routine_drift,
        meal_plan=meal_plan,
        day_flow=day_flow,
        tasks=tasks,
        exercise_guidance=exercise_guidance,
        diet_guidance=diet_guidance,
    )


@plan_bp.route("/plan/refresh", methods=["POST"])
@login_required
def refresh():
    user = g.user
    today = date.today()
    try:
        RecommendationService.generate_daily_recommendation(user_id=user.id, target_date=today, force_refresh=True)
        flash("Your daily wellness and meal plan has been re-evaluated.", "success")
    except Exception as e:
        flash(f"Could not refresh plan: {e}", "danger")
    return redirect(url_for("plan.index"))


@plan_bp.route("/plan/tasks/<int:task_id>/toggle", methods=["POST"])
@login_required
def toggle_task(task_id: int):
    user = g.user
    task = DailyTask.query.filter_by(id=task_id, user_id=user.id).first_or_404()
    task.mark_completed(not task.completed)
    db.session.commit()

    # Recalculate score reactively
    try:
        ScoringService.evaluate_daily_wellness(user_id=user.id, target_date=task.date)
    except Exception:
        pass

    if request.is_json or request.headers.get("X-Requested-With") == "XMLHttpRequest":
        return jsonify({
            "status": "success",
            "task_id": task.id,
            "completed": task.completed,
            "completed_at": task.completed_at.isoformat() if task.completed_at else None,
        })

    return redirect(url_for("plan.index"))
