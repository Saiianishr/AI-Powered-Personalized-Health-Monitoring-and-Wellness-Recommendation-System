"""
Meals and Recipe Discovery Blueprint.
Provides personalized daily meal flow (Breakfast, Lunch, Snack, Dinner),
meal swapping, completion tracking, and dynamic YouTube recipe discovery.
DOES NOT prescribe clinical diets or disease cures.
"""

from datetime import date
from flask import Blueprint, render_template, request, jsonify, g, flash, redirect, url_for
from app.routes.auth import login_required
from app.services.meal_plan_service import MealPlanService
from app.services.youtube_recipe_service import YouTubeRecipeService
from app.models.health_profile import HealthProfile
from app.extensions import db

meals_bp = Blueprint("meals", __name__)


@meals_bp.route("/meals", methods=["GET"])
@login_required
def index():
    """Redirect legacy /meals route to consolidated /plan page."""
    return redirect(url_for("plan.index"))


@meals_bp.route("/api/meals/swap", methods=["POST"])
@login_required
def swap_meal():
    """Returns 3 alternative meals for the requested meal slot."""
    data = request.get_json() or {}
    meal_type = (data.get("meal_type") or "breakfast").lower()
    current_meal_id = data.get("current_meal_id", "")

    alternatives = MealPlanService.get_meal_alternatives(
        user_id=g.user.id,
        meal_type=meal_type,
        current_meal_id=current_meal_id,
    )

    return jsonify({
        "status": "success",
        "meal_type": meal_type,
        "alternatives": alternatives,
    })


@meals_bp.route("/api/meals/complete", methods=["POST"])
@login_required
def complete_meal():
    """Records or toggles completion of a daily meal."""
    data = request.get_json() or {}
    meal_type = (data.get("meal_type") or "breakfast").lower()
    meal_name = data.get("meal_name") or f"{meal_type.title()} Meal"
    calories = data.get("calories")
    dietary_type = data.get("dietary_type")

    result = MealPlanService.mark_meal_completed(
        user_id=g.user.id,
        meal_type=meal_type,
        meal_name=meal_name,
        calories=calories,
        dietary_type=dietary_type,
        target_date=date.today(),
    )

    return jsonify(result)


@meals_bp.route("/api/meals/interaction", methods=["POST"])
@login_required
def record_interaction():
    """Logs user recipe interaction (watch, swap, not_my_taste, save)."""
    data = request.get_json() or {}
    action = data.get("action", "watch")
    recipe_query = data.get("recipe_query", "")
    recipe_title = data.get("recipe_title", "Recipe")
    video_id = data.get("video_id")
    cuisine = data.get("cuisine")
    dietary_type = data.get("dietary_type")

    MealPlanService.record_recipe_interaction(
        user_id=g.user.id,
        recipe_query=recipe_query,
        recipe_title=recipe_title,
        action=action,
        video_id=video_id,
        cuisine=cuisine,
        dietary_type=dietary_type,
    )

    return jsonify({
        "status": "success",
        "action": action,
        "message": "Feedback recorded. Your recommendations will adapt.",
    })


@meals_bp.route("/api/recipes/search", methods=["GET"])
@login_required
def search_recipes():
    """Dynamic recipe search querying YouTube or generating fallback search links."""
    query = request.args.get("q", "").strip()
    diet = request.args.get("diet", "").strip()
    cuisine = request.args.get("cuisine", "").strip()
    lang = request.args.get("lang", "en").strip()
    meal_type = request.args.get("meal_type", "").strip()

    if not query:
        query = YouTubeRecipeService.build_recipe_query(
            meal_name=meal_type or "healthy meal",
            dietary_type=diet,
            cuisine=cuisine,
            language=lang,
        )

    results = YouTubeRecipeService.search_recipes(
        query=query,
        dietary_type=diet,
        cuisine=cuisine,
        language=lang,
        max_results=6,
    )

    return jsonify(results)
