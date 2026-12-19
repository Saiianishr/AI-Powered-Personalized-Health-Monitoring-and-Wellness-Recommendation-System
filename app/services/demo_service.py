"""
Adaptive Demo Session Engine.
Generates controlled, physiologically-consistent synthetic longitudinal health records for demo sessions.
Enables demo users to experience the exact same real personalization, routine drift, wellness scoring,
and meal intelligence engines without hardcoded strings or separate demo logic.
"""

from datetime import date, timedelta
from typing import Dict, Any
from app.extensions import db
from app.models.user import User
from app.models.health_profile import HealthProfile
from app.models.activity import DailyActivity
from app.services.scoring_service import ScoringService
from app.services.recommendation_service import RecommendationService


class DemoSessionService:
    """Manages adaptive longitudinal data generation for demo accounts across login sessions."""

    # 3 Physiological Session Profiles demonstrating different real-world wellness dynamics
    SESSION_PROFILES = {
        1: {
            "name": "Steady Routine",
            "base_steps": 7800,
            "base_sleep": 7.1,
            "base_water": 2.2,
            "base_exercise": 35,
            "today_steps": 7842,
            "today_sleep": 7.1,
            "today_water": 2.1,
            "today_exercise": 38,
            "dietary_preference": "vegetarian",
            "cuisine_preferences": "south_indian,tamil,mediterranean",
        },
        2: {
            "name": "Shifted Active Routine",
            "base_steps": 7500,
            "base_sleep": 7.2,
            "base_water": 2.3,
            "base_exercise": 30,
            "today_steps": 9104,
            "today_sleep": 6.5,
            "today_water": 1.8,
            "today_exercise": 51,
            "dietary_preference": "vegetarian",
            "cuisine_preferences": "south_indian,tamil",
        },
        3: {
            "name": "Recovery-Focused Routine",
            "base_steps": 7200,
            "base_sleep": 6.8,
            "base_water": 2.1,
            "base_exercise": 35,
            "today_steps": 6931,
            "today_sleep": 7.8,
            "today_water": 2.4,
            "today_exercise": 26,
            "dietary_preference": "balanced",
            "cuisine_preferences": "mediterranean,continental,indian",
        },
    }

    @classmethod
    def sync_demo_session(cls, user_id: int, session_seed: int = 1) -> Dict[str, Any]:
        """
        Synchronizes or refreshes realistic longitudinal data for a demo user based on the session seed.
        The intelligence services (Drift, Scoring, Recommendations, Meals) process this data naturally.
        """
        user = db.session.get(User, user_id)
        if not user or not user.is_demo:
            return {"status": "skipped", "message": "User is not a demo account."}

        seed_key = ((session_seed - 1) % len(cls.SESSION_PROFILES)) + 1
        profile_data = cls.SESSION_PROFILES[seed_key]

        # 1. Ensure Profile exists with desired preferences
        profile = user.profile
        if not profile:
            profile = HealthProfile(
                user_id=user.id,
                age=27,
                gender="female",
                height_cm=165.0,
                weight_kg=60.0,
                activity_level="moderately_active",
                dietary_preference=profile_data["dietary_preference"],
                cuisine_preferences=profile_data["cuisine_preferences"],
                cooking_preference="quick",
                recipe_language="en",
                health_goal="maintenance",
                allergies="none",
                physical_limitations="none",
            )
            profile.calculate_metrics()
            db.session.add(profile)
        else:
            profile.dietary_preference = profile_data["dietary_preference"]
            profile.cuisine_preferences = profile_data["cuisine_preferences"]

        # 2. Build 14-day history ending on today
        today = date.today()
        for day_offset in range(14, -1, -1):
            cur_date = today - timedelta(days=day_offset)
            existing_act = DailyActivity.query.filter_by(user_id=user.id, date=cur_date).first()

            if day_offset == 0:
                # Today's session-specific state
                steps = profile_data["today_steps"]
                sleep = profile_data["today_sleep"]
                water = profile_data["today_water"]
                exercise = profile_data["today_exercise"]
            else:
                # Plausible deterministic variation based on day offset and seed
                factor = 1.0 + (((day_offset * 7 + session_seed) % 11) - 5) * 0.04
                steps = int(profile_data["base_steps"] * factor)
                sleep = round(profile_data["base_sleep"] + (((day_offset + session_seed) % 5) - 2) * 0.25, 1)
                water = round(profile_data["base_water"] + (((day_offset * 3) % 4) - 2) * 0.15, 1)
                exercise = int(profile_data["base_exercise"] * factor)

            if existing_act:
                existing_act.steps = steps
                existing_act.sleep_hours = sleep
                existing_act.water_liters = water
                existing_act.exercise_minutes = exercise
                existing_act.data_source = "HEALTH_CONNECT"
                existing_act.source_name = "Health Connect • Simulated"
                existing_act.confidence_score = 1.0
            else:
                new_act = DailyActivity(
                    user_id=user.id,
                    date=cur_date,
                    steps=steps,
                    sleep_hours=sleep,
                    water_liters=water,
                    exercise_minutes=exercise,
                    exercise_type="walking",
                    sleep_quality=4,
                    mood="good",
                    data_source="HEALTH_CONNECT",
                    source_name="Health Connect • Simulated",
                    confidence_score=1.0,
                )
                db.session.add(new_act)

        db.session.commit()

        # 3. Recalculate score and recommendations naturally via real services
        ScoringService.calculate_daily_wellness_score(user_id=user.id, target_date=today, persist=True)
        RecommendationService.generate_daily_recommendation(user_id=user.id, target_date=today, force_refresh=True)

        return {
            "status": "success",
            "session_seed": session_seed,
            "profile_name": profile_data["name"],
            "today_steps": profile_data["today_steps"],
            "today_sleep": profile_data["today_sleep"],
        }
