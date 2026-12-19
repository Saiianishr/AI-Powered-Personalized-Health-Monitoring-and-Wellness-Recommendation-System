"""
Unit and Integration Tests for Smart Meal Planner & Recipe Intelligence.
"""

from datetime import date
from app.extensions import db
from app.models.user import User
from app.models.health_profile import HealthProfile
from app.models.meal import DailyMealLog, RecipeInteraction
from app.services.meal_plan_service import MealPlanService, MEAL_CATALOG


def test_meal_plan_generation_respects_diet_and_allergies(app, test_user):
    """Verify meal planner generates 4 slots and excludes allergens."""
    with app.app_context():
        # Set profile to vegetarian with peanut allergy
        profile = test_user.profile
        if not profile:
            profile = HealthProfile(
                user_id=test_user.id,
                age=29,
                gender="female",
                height_cm=165.0,
                weight_kg=58.0,
                dietary_preference="vegetarian",
                allergies="peanuts",
                cuisine_preferences="south_indian,tamil",
            )
            profile.calculate_metrics()
            db.session.add(profile)
        else:
            profile.dietary_preference = "vegetarian"
            profile.allergies = "peanuts"
            profile.cuisine_preferences = "south_indian,tamil"
        db.session.commit()

        plan = MealPlanService.get_today_meal_plan(user_id=test_user.id)
        assert plan is not None
        assert "meals" in plan
        assert "breakfast" in plan["meals"]
        assert "lunch" in plan["meals"]
        assert "snack" in plan["meals"]
        assert "dinner" in plan["meals"]

        # Ensure no meal contains peanuts
        for slot, meal in plan["meals"].items():
            assert "peanuts" not in meal.get("ingredients", [])
            assert "peanuts" not in meal.get("name", "").lower()


def test_meal_swapping_returns_alternatives(app, test_user):
    """Verify swapping a meal returns 3 viable alternatives."""
    with app.app_context():
        alts = MealPlanService.get_meal_alternatives(
            user_id=test_user.id,
            meal_type="breakfast",
            current_meal_id="br_01",
        )
        assert len(alts) > 0
        assert len(alts) <= 3
        # Excludes current meal
        assert all(a["id"] != "br_01" for a in alts)


def test_meal_completion_toggle(app, test_user):
    """Verify user can mark a meal as completed for the day."""
    with app.app_context():
        today = date.today()
        # Initial completion
        res = MealPlanService.mark_meal_completed(
            user_id=test_user.id,
            meal_type="breakfast",
            meal_name="Ragi Dosa",
            calories=320,
            dietary_type="vegetarian",
            target_date=today,
        )
        assert res["completed"] is True
        log = DailyMealLog.query.filter_by(user_id=test_user.id, date=today, meal_type="breakfast").first()
        assert log is not None
        assert log.meal_name == "Ragi Dosa"

        # Toggle unmark
        res2 = MealPlanService.mark_meal_completed(
            user_id=test_user.id,
            meal_type="breakfast",
            meal_name="Ragi Dosa",
            target_date=today,
        )
        assert res2["completed"] is False
        log_after = DailyMealLog.query.filter_by(user_id=test_user.id, date=today, meal_type="breakfast").first()
        assert log_after is None


def test_recipe_interaction_learning_not_my_taste(app, test_user):
    """Verify 'not_my_taste' records interaction and adapts dislikes in profile."""
    with app.app_context():
        MealPlanService.record_recipe_interaction(
            user_id=test_user.id,
            recipe_query="paneer curry",
            recipe_title="Spicy Paneer Tikka Masala",
            action="not_my_taste",
        )
        inter = RecipeInteraction.query.filter_by(user_id=test_user.id, action="not_my_taste").first()
        assert inter is not None
        assert "paneer" in inter.recipe_title.lower()

        # Check profile disliked_foods updated
        user = db.session.get(User, test_user.id)
        assert "paneer" in user.profile.disliked_foods.lower()


def test_meals_routes_endpoints(authenticated_client, test_user):
    """Verify /meals legacy redirect to /plan and related API endpoints respond with 200."""
    res_legacy = authenticated_client.get("/meals")
    assert res_legacy.status_code == 302
    assert "/plan" in res_legacy.location

    res = authenticated_client.get("/plan")
    assert res.status_code == 200
    assert b"Today's Smart Meal Flow" in res.data

    # Swap API
    swap_res = authenticated_client.post("/api/meals/swap", json={
        "meal_type": "lunch",
        "current_meal_id": "lu_01"
    })
    assert swap_res.status_code == 200
    data = swap_res.get_json()
    assert data["status"] == "success"
    assert len(data["alternatives"]) > 0

    # Search API
    search_res = authenticated_client.get("/api/recipes/search?q=dosa&diet=vegetarian&lang=ta")
    assert search_res.status_code == 200
    s_data = search_res.get_json()
    assert "query" in s_data
    assert "search_url" in s_data
