"""
Smart Meal Plan Service.
Generates context-aware, culturally-diverse daily meal recommendations (Breakfast, Lunch, Snack, Dinner)
adapted to user dietary preferences, routine drift, activity levels, and health goals.
Includes YouTube recipe discovery queries and meal swapping capabilities.
DOES NOT prescribe medical diets or claim disease treatments.
"""

from datetime import date, datetime
from typing import Dict, Any, List, Optional
import urllib.parse
from app.extensions import db
from app.models.user import User
from app.models.health_profile import HealthProfile
from app.models.meal import DailyMealLog, RecipeInteraction
from app.services.drift_service import RoutineDriftService
from app.services.youtube_recipe_service import YouTubeRecipeService


# Comprehensive multi-cultural meal catalog
MEAL_CATALOG: List[Dict[str, Any]] = [
    # ------------------ BREAKFAST ------------------
    {
        "id": "br_01",
        "name": "Ragi Vegetable Dosa with Coconut-Mint Chutney",
        "meal_type": "breakfast",
        "calories": 320,
        "protein_g": 9,
        "carbs_g": 48,
        "fat_g": 10,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["south_indian", "tamil", "indian"],
        "allergens": ["coconut"],
        "prep_difficulty": "Easy • 15 min",
        "ingredients": ["Finger millet (ragi) flour", "Grated carrots", "Coriander", "Fresh coconut", "Green chili"],
        "substitutions": "Replace coconut chutney with tomato-onion chutney if avoiding coconut.",
        "benefits": "Slow-burning complex carbohydrates and dietary fiber for sustained morning energy.",
    },
    {
        "id": "br_02",
        "name": "High-Protein Moong Dal & Spinach Pesarattu",
        "meal_type": "breakfast",
        "calories": 340,
        "protein_g": 18,
        "carbs_g": 44,
        "fat_g": 9,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["south_indian", "andhra", "tamil", "indian"],
        "allergens": [],
        "prep_difficulty": "Medium • 20 min",
        "ingredients": ["Whole green gram (moong)", "Baby spinach", "Ginger", "Cumin seeds"],
        "substitutions": "Can be topped with grated paneer or tofu for added protein.",
        "benefits": "Naturally protein-rich and easily digestible plant-based breakfast.",
    },
    {
        "id": "br_03",
        "name": "Vegetable Poha with Roasted Peanuts & Lemon",
        "meal_type": "breakfast",
        "calories": 310,
        "protein_g": 8,
        "carbs_g": 52,
        "fat_g": 8,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["north_indian", "maharashtrian", "gujarati", "indian"],
        "allergens": ["peanuts"],
        "prep_difficulty": "Quick • 12 min",
        "ingredients": ["Flattened rice (poha)", "Green peas", "Turmeric", "Mustard seeds", "Roasted peanuts"],
        "substitutions": "Swap peanuts with roasted pumpkin seeds or cashews.",
        "benefits": "Light, quick morning nourishment rich in iron and vitamin C.",
    },
    {
        "id": "br_04",
        "name": "Spinach & Mushroom Egg Bhurji with Whole Grain Toast",
        "meal_type": "breakfast",
        "calories": 360,
        "protein_g": 22,
        "carbs_g": 28,
        "fat_g": 16,
        "dietary_types": ["egg", "balanced", "non_vegetarian"],
        "cuisines": ["indian", "north_indian", "continental"],
        "allergens": ["eggs", "gluten"],
        "prep_difficulty": "Quick • 12 min",
        "ingredients": ["2 Farm eggs", "Button mushrooms", "Baby spinach", "Tomatoes", "100% whole grain sourdough"],
        "substitutions": "Gluten-free seeded toast or corn tortillas.",
        "benefits": "High choline and complete protein supporting cognitive focus.",
    },
    {
        "id": "br_05",
        "name": "Mediterranean Greek Yogurt Bowl with Berries & Walnuts",
        "meal_type": "breakfast",
        "calories": 330,
        "protein_g": 20,
        "carbs_g": 26,
        "fat_g": 14,
        "dietary_types": ["vegetarian", "mediterranean", "balanced"],
        "cuisines": ["mediterranean", "continental", "global"],
        "allergens": ["dairy", "tree_nuts"],
        "prep_difficulty": "No-cook • 5 min",
        "ingredients": ["Plain Greek yogurt", "Blueberries", "Chia seeds", "Crushed walnuts", "Dash of cinnamon"],
        "substitutions": "Almond yogurt or coconut yogurt for dairy-free.",
        "benefits": "Live active probiotics for microbiome diversity and sustained fullness.",
    },
    {
        "id": "br_06",
        "name": "Overnight Chia & Rolled Oats with Almond Milk",
        "meal_type": "breakfast",
        "calories": 320,
        "protein_g": 11,
        "carbs_g": 48,
        "fat_g": 9,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["global", "continental"],
        "allergens": ["tree_nuts"],
        "prep_difficulty": "Meal prep • 5 min",
        "ingredients": ["Rolled oats", "Chia seeds", "Almond milk", "Sliced banana", "Flaxseed meal"],
        "substitutions": "Oat milk or soy milk can be used interchangeably.",
        "benefits": "Beta-glucan soluble fiber supports steady cardiovascular metabolism.",
    },
    {
        "id": "br_07",
        "name": "Appam with Mild Vegetable Stew",
        "meal_type": "breakfast",
        "calories": 310,
        "protein_g": 7,
        "carbs_g": 52,
        "fat_g": 9,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["south_indian", "kerala", "tamil", "indian"],
        "allergens": ["coconut"],
        "prep_difficulty": "Medium • 25 min",
        "ingredients": ["Fermented rice appam", "Coconut milk", "Carrots", "Beans", "Mild spices"],
        "substitutions": "Steamed idiyappam (string hoppers) works seamlessly.",
        "benefits": "Gentle on digestion with comforting aromatic turmeric and coconut fats.",
    },

    # ------------------ LUNCH ------------------
    {
        "id": "lu_01",
        "name": "South Indian Brown Rice Thali with Drumstick Sambar & Greens Poriyal",
        "meal_type": "lunch",
        "calories": 480,
        "protein_g": 16,
        "carbs_g": 76,
        "fat_g": 12,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["south_indian", "tamil", "kerala", "indian"],
        "allergens": [],
        "prep_difficulty": "Medium • 30 min",
        "ingredients": ["Brown rice", "Toor dal sambar", "Drumstick", "Cabbage-green bean poriyal", "Cucumber pachadi"],
        "substitutions": "Quinoa or foxtail millet can replace brown rice.",
        "benefits": "Complete amino acid profile from dal and grains with rich prebiotic fiber.",
    },
    {
        "id": "lu_02",
        "name": "Grilled Lemon Herb Chicken Bowl with Quinoa & Roasted Veggies",
        "meal_type": "lunch",
        "calories": 510,
        "protein_g": 42,
        "carbs_g": 44,
        "fat_g": 16,
        "dietary_types": ["chicken", "non_vegetarian", "balanced", "mediterranean"],
        "cuisines": ["mediterranean", "continental", "global"],
        "allergens": [],
        "prep_difficulty": "Medium • 25 min",
        "ingredients": ["Skinless chicken breast", "Tricolor quinoa", "Zucchini", "Bell peppers", "Extra virgin olive oil"],
        "substitutions": "Tofu steaks or paneer for a vegetarian option.",
        "benefits": "Lean protein supports muscular recovery after daily activity.",
    },
    {
        "id": "lu_03",
        "name": "North Indian Rajma Masala with Steamed Jeera Brown Rice",
        "meal_type": "lunch",
        "calories": 490,
        "protein_g": 19,
        "carbs_g": 78,
        "fat_g": 10,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["north_indian", "punjabi", "indian"],
        "allergens": [],
        "prep_difficulty": "Medium • 35 min",
        "ingredients": ["Red kidney beans (rajma)", "Tomatoes", "Onions", "Cumin seeds", "Brown basmati rice"],
        "substitutions": "Can be paired with whole wheat phulkas instead of rice.",
        "benefits": "High soluble fiber and resistant starch promote digestive satiety.",
    },
    {
        "id": "lu_04",
        "name": "Pan-Seared Fish Tikka Bowl with Mint Chutney & Sprouted Salad",
        "meal_type": "lunch",
        "calories": 460,
        "protein_g": 38,
        "carbs_g": 32,
        "fat_g": 16,
        "dietary_types": ["fish", "seafood", "non_vegetarian", "balanced"],
        "cuisines": ["indian", "south_indian", "north_indian"],
        "allergens": ["fish"],
        "prep_difficulty": "Medium • 25 min",
        "ingredients": ["Fresh white fish fillet", "Yogurt marinade", "Moong sprouts", "Cucumber", "Lemon juice"],
        "substitutions": "Prawns or firm tofu can be prepared with the same spices.",
        "benefits": "Omega-3 fatty acids for anti-inflammatory tissue support.",
    },
    {
        "id": "lu_05",
        "name": "Mediterranean Chickpea & Avocado Harvest Salad",
        "meal_type": "lunch",
        "calories": 430,
        "protein_g": 15,
        "carbs_g": 46,
        "fat_g": 20,
        "dietary_types": ["vegetarian", "vegan", "mediterranean", "balanced"],
        "cuisines": ["mediterranean", "global"],
        "allergens": [],
        "prep_difficulty": "Quick • 15 min",
        "ingredients": ["Steamed chickpeas", "Avocado", "Cherry tomatoes", "Kalamata olives", "Lemon-oregano dressing"],
        "substitutions": "Add grilled halloumi or paneer for extra protein.",
        "benefits": "Healthy monounsaturated fats and micronutrient density.",
    },
    {
        "id": "lu_06",
        "name": "Tofu & Bok Choy Asian Brown Rice Stir-Fry",
        "meal_type": "lunch",
        "calories": 440,
        "protein_g": 22,
        "carbs_g": 54,
        "fat_g": 14,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["asian", "global"],
        "allergens": ["soy", "sesame"],
        "prep_difficulty": "Quick • 20 min",
        "ingredients": ["Organic firm tofu", "Bok choy", "Broccoli florets", "Tamari soy sauce", "Brown jasmine rice"],
        "substitutions": "Edamame or tempeh can be added.",
        "benefits": "Complete plant proteins and cruciferous antioxidant phytonutrients.",
    },

    # ------------------ SNACK ------------------
    {
        "id": "sn_01",
        "name": "Roasted Masala Makhana (Fox Nuts) & Green Tea",
        "meal_type": "snack",
        "calories": 140,
        "protein_g": 4,
        "carbs_g": 22,
        "fat_g": 4,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["indian", "north_indian", "south_indian"],
        "allergens": [],
        "prep_difficulty": "Quick • 5 min",
        "ingredients": ["Popped lotus seeds (makhana)", "Cold-pressed ghee or olive oil", "Turmeric", "Himalayan pink salt"],
        "substitutions": "Roasted chickpeas (chana) or spiced edamame.",
        "benefits": "Low glycemic snack packed with magnesium and antioxidants.",
    },
    {
        "id": "sn_02",
        "name": "Sprouted Moong & Pomegranate Chaat",
        "meal_type": "snack",
        "calories": 160,
        "protein_g": 8,
        "carbs_g": 28,
        "fat_g": 2,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["indian", "south_indian", "north_indian"],
        "allergens": [],
        "prep_difficulty": "Quick • 8 min",
        "ingredients": ["Sprouted green moong", "Pomegranate arils", "Chaat masala", "Lime juice", "Chopped mint"],
        "substitutions": "Boiled sweet corn or black chickpeas.",
        "benefits": "Enzyme-active sprouted nutrition with energizing natural polyphenols.",
    },
    {
        "id": "sn_03",
        "name": "Electrolyte Cucumber-Mint Hydration Cooler with Chia",
        "meal_type": "snack",
        "calories": 90,
        "protein_g": 3,
        "carbs_g": 12,
        "fat_g": 3,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["global", "indian"],
        "allergens": [],
        "prep_difficulty": "Quick • 5 min",
        "ingredients": ["Blended cucumber", "Hydrated chia seeds", "Fresh mint", "Coconut water", "Pinch of rock salt"],
        "substitutions": "Fresh buttermilk (chaas) with roasted cumin.",
        "benefits": "Cellular rehydration support, rich in natural potassium and silica.",
    },
    {
        "id": "sn_04",
        "name": "Hard-Boiled Eggs with Black Pepper & Sea Salt",
        "meal_type": "snack",
        "calories": 140,
        "protein_g": 12,
        "carbs_g": 1,
        "fat_g": 10,
        "dietary_types": ["egg", "balanced", "non_vegetarian"],
        "cuisines": ["global"],
        "allergens": ["eggs"],
        "prep_difficulty": "Quick • 10 min",
        "ingredients": ["2 Eggs", "Cracked black pepper", "Flaky sea salt"],
        "substitutions": "Spiced cottage cheese cubes (paneer) for a vegetarian snack.",
        "benefits": "Fast, high-satiety protein to bridge between lunch and dinner.",
    },

    # ------------------ DINNER ------------------
    {
        "id": "di_01",
        "name": "Moong Dal & Vegetable Khichdi with Cooling Cucumber Raita",
        "meal_type": "dinner",
        "calories": 380,
        "protein_g": 15,
        "carbs_g": 62,
        "fat_g": 8,
        "dietary_types": ["vegetarian", "balanced"],
        "cuisines": ["indian", "north_indian", "gujarati", "south_indian"],
        "allergens": ["dairy"],
        "prep_difficulty": "Easy • 20 min",
        "ingredients": ["Yellow moong dal", "Rice", "Carrots", "Beans", "Cumin-ginger temper", "Low-fat curd"],
        "substitutions": "Coconut yogurt for a completely vegan dinner.",
        "benefits": "Exceptionally gentle on digestion, promoting restful nighttime sleep.",
    },
    {
        "id": "di_02",
        "name": "Grilled Fish / Salmon Fillet with Steamed Asparagus & Mashed Sweet Potato",
        "meal_type": "dinner",
        "calories": 440,
        "protein_g": 36,
        "carbs_g": 36,
        "fat_g": 14,
        "dietary_types": ["fish", "seafood", "non_vegetarian", "mediterranean", "balanced"],
        "cuisines": ["mediterranean", "continental", "global"],
        "allergens": ["fish"],
        "prep_difficulty": "Medium • 25 min",
        "ingredients": ["Salmon or local white fish", "Steamed asparagus", "Sweet potato", "Lemon garlic dressing"],
        "substitutions": "Grilled chicken breast or paneer tikka.",
        "benefits": "Omega-3s and complex carbs aid nocturnal melatonin synthesis.",
    },
    {
        "id": "di_03",
        "name": "Tamil Style Tomato Rasam with Steamed Millet & Beetroot Poriyal",
        "meal_type": "dinner",
        "calories": 340,
        "protein_g": 10,
        "carbs_g": 64,
        "fat_g": 6,
        "dietary_types": ["vegetarian", "vegan", "balanced"],
        "cuisines": ["south_indian", "tamil", "indian"],
        "allergens": [],
        "prep_difficulty": "Easy • 20 min",
        "ingredients": ["Black pepper rasam", "Steamed little millet (samai)", "Grated beetroot", "Mustard temper"],
        "substitutions": "Quinoa or red rice can substitute millet.",
        "benefits": "Warming black pepper, cumin, and garlic stimulate healthy digestion.",
    },
    {
        "id": "di_04",
        "name": "Chicken Tikka with Mint Chutney & Warm Phulkas",
        "meal_type": "dinner",
        "calories": 450,
        "protein_g": 38,
        "carbs_g": 40,
        "fat_g": 14,
        "dietary_types": ["chicken", "non_vegetarian", "balanced"],
        "cuisines": ["indian", "north_indian", "punjabi"],
        "allergens": ["gluten", "dairy"],
        "prep_difficulty": "Medium • 30 min",
        "ingredients": ["Lean chicken breast cubes", "Yogurt marinade", "2 Whole wheat phulkas", "Onion salad"],
        "substitutions": "Tofu tikka or paneer tikka.",
        "benefits": "Lean night-time protein to repair active muscle tissue without heaviness.",
    },
    {
        "id": "di_05",
        "name": "Warm Lentil & Vegetable Minestrone Soup with Garlic Bread",
        "meal_type": "dinner",
        "calories": 360,
        "protein_g": 14,
        "carbs_g": 54,
        "fat_g": 9,
        "dietary_types": ["vegetarian", "vegan", "mediterranean", "balanced"],
        "cuisines": ["mediterranean", "continental", "global"],
        "allergens": ["gluten"],
        "prep_difficulty": "Easy • 25 min",
        "ingredients": ["Brown lentils", "Diced tomatoes", "Zucchini", "Carrots", "Italian herbs", "Toasted sourdough slice"],
        "substitutions": "Gluten-free bread or cooked quinoa in the soup.",
        "benefits": "Hydrating, comforting bowl packed with water, electrolytes, and dietary fiber.",
    },
]


class MealPlanService:
    """Core intelligence engine for personalized meal flows and recipe discovery."""

    @classmethod
    def get_today_meal_plan(cls, user_id: int, target_date: Optional[date] = None) -> Dict[str, Any]:
        """
        Builds a personalized 4-stage meal plan for the given user and date.
        Adapts to user dietary preferences, routine drift, activity level, and health goals.
        """
        target_date = target_date or date.today()
        user = db.session.get(User, user_id)
        profile = user.profile if user else None

        # Extract user preferences with sensible defaults
        diet_pref = (profile.dietary_preference if profile and profile.dietary_preference else "balanced").lower()
        cuisine_pref = (profile.cuisine_preferences if profile and profile.cuisine_preferences else "all").lower()
        allergies = [a.strip().lower() for a in (profile.allergies or "").split(",") if a.strip()] if profile else []
        disliked = [d.strip().lower() for d in (profile.disliked_foods or "").split(",") if d.strip()] if profile else []
        recipe_lang = profile.recipe_language if profile and profile.recipe_language else "en"
        egg_ok = profile.egg_preference if profile else False
        goal = (profile.health_goal if profile and profile.health_goal else "maintenance").lower()

        # Check routine drift context for today
        drift_info = RoutineDriftService.detect_routine_drift(user_id=user_id, target_date=target_date)
        has_drift = drift_info.get("has_drift", False)

        # Context-based explanation formulation
        drift_context_reason = "Balanced daily options tailored to your personal dietary style and wellness goal."
        if has_drift:
            lower_dims = [d["name"].lower() for d in drift_info.get("dimensions", []) if d.get("status") == "lower"]
            higher_dims = [d["name"].lower() for d in drift_info.get("dimensions", []) if d.get("status") == "higher"]
            if "hydration" in lower_dims or "daily movement" in higher_dims:
                drift_context_reason = (
                    "Focusing on high-hydration ingredients and restorative carbohydrates "
                    "because your activity has been active while hydration was lower than your baseline."
                )
            elif "sleep" in lower_dims:
                drift_context_reason = (
                    "Highlighting calming, easily-digestible meals to support evening rest "
                    "following your recent shifted sleep pattern."
                )

        # Retrieve user's completed meal logs for today
        completed_logs = DailyMealLog.query.filter_by(user_id=user_id, date=target_date).all()
        completed_types = {log.meal_type: log for log in completed_logs}

        # Filter candidate meals by constraints
        filtered = cls._filter_meals(
            dietary_preference=diet_pref,
            cuisine_preference=cuisine_pref,
            allergies=allergies,
            disliked_foods=disliked,
            egg_preference=egg_ok,
        )

        # Select matching meals for each slot
        breakfast = cls._pick_slot_meal(filtered, "breakfast", 0, MEAL_CATALOG[0])
        lunch = cls._pick_slot_meal(filtered, "lunch", 0, MEAL_CATALOG[7])
        snack = cls._pick_slot_meal(filtered, "snack", 0, MEAL_CATALOG[13])
        dinner = cls._pick_slot_meal(filtered, "dinner", 0, MEAL_CATALOG[17])

        # Decorate with YouTube search queries and completion status
        all_meals = {
            "breakfast": cls._decorate_meal(breakfast, completed_types.get("breakfast"), recipe_lang),
            "lunch": cls._decorate_meal(lunch, completed_types.get("lunch"), recipe_lang),
            "snack": cls._decorate_meal(snack, completed_types.get("snack"), recipe_lang),
            "dinner": cls._decorate_meal(dinner, completed_types.get("dinner"), recipe_lang),
        }

        total_cals = sum(m["calories"] for m in all_meals.values())
        total_protein = sum(m["protein_g"] for m in all_meals.values())
        completed_count = sum(1 for m in all_meals.values() if m["completed"])

        return {
            "date": target_date.isoformat(),
            "dietary_preference": diet_pref.title(),
            "cuisine_preference": cuisine_pref.title() if cuisine_pref != "all" else "Global & Regional",
            "context_reason": drift_context_reason,
            "total_calories": total_cals,
            "total_protein_g": total_protein,
            "completed_count": completed_count,
            "meals": all_meals,
        }

    @classmethod
    def get_meal_alternatives(
        cls,
        user_id: int,
        meal_type: str,
        current_meal_id: str,
    ) -> List[Dict[str, Any]]:
        """
        Returns 3 viable alternative meals matching the user's constraints for swapping.
        """
        user = db.session.get(User, user_id)
        profile = user.profile if user else None

        diet_pref = (profile.dietary_preference if profile and profile.dietary_preference else "balanced").lower()
        cuisine_pref = (profile.cuisine_preferences if profile and profile.cuisine_preferences else "all").lower()
        allergies = [a.strip().lower() for a in (profile.allergies or "").split(",") if a.strip()] if profile else []
        disliked = [d.strip().lower() for d in (profile.disliked_foods or "").split(",") if d.strip()] if profile else []
        recipe_lang = profile.recipe_language if profile and profile.recipe_language else "en"
        egg_ok = profile.egg_preference if profile else False

        filtered = cls._filter_meals(
            dietary_preference=diet_pref,
            cuisine_preference="all",  # broaden cuisine to offer exciting alternatives
            allergies=allergies,
            disliked_foods=disliked,
            egg_preference=egg_ok,
        )

        candidates = [m for m in filtered if m["meal_type"] == meal_type and m["id"] != current_meal_id]
        if not candidates:
            # Fallback to catalog items of same type
            candidates = [m for m in MEAL_CATALOG if m["meal_type"] == meal_type and m["id"] != current_meal_id]

        alternatives = candidates[:3]
        return [cls._decorate_meal(m, None, recipe_lang) for m in alternatives]

    @classmethod
    def mark_meal_completed(
        cls,
        user_id: int,
        meal_type: str,
        meal_name: str,
        calories: Optional[int] = None,
        dietary_type: Optional[str] = None,
        target_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Toggles or records meal completion for daily routine tracking.
        """
        target_date = target_date or date.today()
        existing = DailyMealLog.query.filter_by(
            user_id=user_id,
            date=target_date,
            meal_type=meal_type,
        ).first()

        if existing:
            db.session.delete(existing)
            db.session.commit()
            return {"completed": False, "meal_type": meal_type, "message": f"{meal_type.title()} unmarked"}
        else:
            new_log = DailyMealLog(
                user_id=user_id,
                date=target_date,
                meal_type=meal_type,
                meal_name=meal_name,
                calories=calories,
                dietary_type=dietary_type,
            )
            db.session.add(new_log)
            db.session.commit()
            return {"completed": True, "meal_type": meal_type, "message": f"{meal_type.title()} marked complete"}

    @classmethod
    def record_recipe_interaction(
        cls,
        user_id: int,
        recipe_query: str,
        recipe_title: str,
        action: str,
        video_id: Optional[str] = None,
        cuisine: Optional[str] = None,
        dietary_type: Optional[str] = None,
    ) -> None:
        """
        Records user interaction (watch, swap, not_my_taste, save).
        If 'not_my_taste', adapts user disliked preferences so future recommendations improve.
        """
        interaction = RecipeInteraction(
            user_id=user_id,
            recipe_query=recipe_query,
            recipe_title=recipe_title,
            action=action,
            video_id=video_id,
            cuisine=cuisine,
            dietary_type=dietary_type,
        )
        db.session.add(interaction)

        # If user flags "not_my_taste", add main ingredient/food name to dislikes if feasible
        if action == "not_my_taste":
            user = db.session.get(User, user_id)
            if user and user.profile:
                current_dislikes = [d.strip().lower() for d in (user.profile.disliked_foods or "").split(",") if d.strip()]
                # Extract key keyword
                keywords = [k for k in ["paneer", "tofu", "mushrooms", "egg", "chicken", "fish", "quinoa", "ragi", "mutton"] if k in recipe_title.lower()]
                for kw in keywords:
                    if kw not in current_dislikes:
                        current_dislikes.append(kw)
                user.profile.disliked_foods = ", ".join(current_dislikes)

        db.session.commit()

    # ------------------ Internal Helpers ------------------

    @classmethod
    def _filter_meals(
        cls,
        dietary_preference: str,
        cuisine_preference: str,
        allergies: List[str],
        disliked_foods: List[str],
        egg_preference: bool,
    ) -> List[Dict[str, Any]]:
        """Filters catalog items based on diet, allergens, dislikes, and cuisines."""
        results = []
        for meal in MEAL_CATALOG:
            # 1. Allergies exclusion check
            has_allergen = any(a in allergies for a in meal["allergens"])
            if has_allergen:
                continue

            # 2. Disliked foods exclusion check
            meal_text = f"{meal['name']} {' '.join(meal['ingredients'])}".lower()
            if any(df in meal_text for df in disliked_foods if len(df) > 2):
                continue

            # 3. Dietary match check
            meal_diets = meal["dietary_types"]
            diet_match = False
            if dietary_preference in ["all", "balanced"]:
                diet_match = True
            elif dietary_preference == "vegetarian":
                diet_match = "vegetarian" in meal_diets or (egg_preference and "egg" in meal_diets)
            elif dietary_preference == "vegan":
                diet_match = "vegan" in meal_diets
            elif dietary_preference in ["egg", "egg_vegetarian"]:
                diet_match = "egg" in meal_diets or "vegetarian" in meal_diets
            elif dietary_preference in ["non_veg", "non_vegetarian"]:
                diet_match = any(d in meal_diets for d in ["chicken", "fish", "seafood", "non_vegetarian", "egg", "balanced"])
            elif dietary_preference in ["chicken", "fish", "seafood", "mediterranean"]:
                diet_match = dietary_preference in meal_diets or "balanced" in meal_diets
            else:
                diet_match = dietary_preference in meal_diets or "balanced" in meal_diets

            if not diet_match:
                continue

            # 4. Cuisine match check (soft filter)
            if cuisine_preference not in ["all", "global", ""]:
                cuisine_tokens = [c.strip() for c in cuisine_preference.split(",") if c.strip()]
                cuisine_match = any(c in meal["cuisines"] for c in cuisine_tokens)
                # Prioritize cuisine matches if found
                if cuisine_match:
                    results.insert(0, meal)
                    continue

            results.append(meal)

        return results if results else MEAL_CATALOG

    @classmethod
    def _pick_slot_meal(
        cls,
        filtered_list: List[Dict[str, Any]],
        slot: str,
        index: int,
        fallback: Dict[str, Any],
    ) -> Dict[str, Any]:
        """Picks a meal for the designated slot."""
        slot_items = [m for m in filtered_list if m["meal_type"] == slot]
        if slot_items:
            return slot_items[index % len(slot_items)]
        return fallback

    @classmethod
    def _decorate_meal(
        cls,
        meal: Dict[str, Any],
        completion_log: Optional[DailyMealLog],
        language: str = "en",
    ) -> Dict[str, Any]:
        """Adds YouTube query strings, URLs, and completion flags to a meal."""
        dietary_type = meal["dietary_types"][0] if meal["dietary_types"] else "balanced"
        cuisine = meal["cuisines"][0] if meal["cuisines"] else "general"

        query = YouTubeRecipeService.build_recipe_query(
            meal_name=meal["name"],
            dietary_type=dietary_type,
            cuisine=cuisine,
            language=language,
        )
        encoded_q = urllib.parse.quote_plus(query)
        search_url = f"https://www.youtube.com/results?search_query={encoded_q}"

        return {
            "id": meal["id"],
            "name": meal["name"],
            "meal_type": meal["meal_type"],
            "calories": meal["calories"],
            "protein_g": meal["protein_g"],
            "carbs_g": meal["carbs_g"],
            "fat_g": meal["fat_g"],
            "dietary_types": meal["dietary_types"],
            "cuisines": meal["cuisines"],
            "prep_difficulty": meal["prep_difficulty"],
            "ingredients": meal["ingredients"],
            "substitutions": meal["substitutions"],
            "benefits": meal["benefits"],
            "youtube_query": query,
            "youtube_search_url": search_url,
            "completed": completion_log is not None,
            "completed_at": completion_log.completed_at.strftime("%I:%M %p") if completion_log else None,
        }
