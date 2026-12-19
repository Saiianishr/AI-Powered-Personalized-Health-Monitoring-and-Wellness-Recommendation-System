"""
AI Wellness Assistant Service.
Grounded strictly in the user's real application data and historical database records.
CRITICAL SAFETY BOUNDARIES:
- Does NOT diagnose illnesses or pathological conditions.
- Does NOT prescribe medications or alter clinical regimens.
- Does NOT provide emergency or acute triage advice.
- Directs users to healthcare professionals for clinical questions.
"""

from typing import Dict, Any, List
from datetime import date, timedelta
import numpy as np

from app.models.user import User
from app.models.health_profile import HealthProfile
from app.models.activity import DailyActivity
from app.models.wellness_score import WellnessScore
from app.models.task import DailyTask
from app.models.recommendation import Recommendation


class WellnessAssistantService:
    """Intelligent wellness conversational assistant grounded in personal database telemetry."""

    MEDICAL_DISCLAIMER = (
        "Note: I am an AI wellness assistant, not a doctor. I cannot provide medical diagnoses, "
        "triage emergency symptoms, or advise on medications. For clinical concerns, please consult a qualified healthcare professional."
    )

    RED_FLAG_KEYWORDS = [
        "chest pain", "shortness of breath", "stroke", "heart attack", "bleeding",
        "suicide", "depression", "overdose", "prescribe", "medication", "dose",
        "cure cancer", "diagnose", "infection", "disease", "emergency"
    ]

    @classmethod
    def answer_query(cls, user_id: int, user_message: str) -> Dict[str, Any]:
        """Process conversational query against real database state with safety filters."""
        query_lower = user_message.lower().strip()

        # Safety Check 1: Acute medical / red flag screening
        for rf in cls.RED_FLAG_KEYWORDS:
            if rf in query_lower:
                return {
                    "reply": (
                        f"Your query references clinical symptoms or medication: '{rf}'. "
                        "I am designed strictly for general health monitoring and lifestyle habits. "
                        "Please contact your primary care physician, an urgent care facility, or local emergency services (e.g. 911 / 112) immediately."
                    ),
                    "disclaimer": cls.MEDICAL_DISCLAIMER,
                    "grounded_data": None,
                }

        profile = HealthProfile.query.filter_by(user_id=user_id).first()
        today = date.today()
        today_activity = DailyActivity.query.filter_by(user_id=user_id, date=today).first()
        today_tasks = DailyTask.query.filter_by(user_id=user_id, date=today).all()
        today_score = WellnessScore.query.filter_by(user_id=user_id, date=today).first()
        today_rec = Recommendation.query.filter_by(user_id=user_id, date=today).first()

        # Last 7 days activities
        week_ago = today - timedelta(days=6)
        recent_acts = DailyActivity.query.filter(
            DailyActivity.user_id == user_id,
            DailyActivity.date >= week_ago,
            DailyActivity.date <= today,
        ).order_by(DailyActivity.date.asc()).all()

        # Context stats
        steps_list = [a.steps for a in recent_acts]
        sleep_list = [a.sleep_hours for a in recent_acts]
        water_list = [a.water_liters for a in recent_acts]

        avg_steps_7d = int(np.mean(steps_list)) if steps_list else (today_activity.steps if today_activity else 0)
        avg_sleep_7d = round(float(np.mean(sleep_list)), 1) if sleep_list else (today_activity.sleep_hours if today_activity else 0.0)
        avg_water_7d = round(float(np.mean(water_list)), 1) if water_list else (today_activity.water_liters if today_activity else 0.0)

        grounded = {
            "avg_steps_7d": avg_steps_7d,
            "avg_sleep_7d": avg_sleep_7d,
            "avg_water_7d": avg_water_7d,
            "today_steps": today_activity.steps if today_activity else 0,
            "today_water": today_activity.water_liters if today_activity else 0.0,
            "today_sleep": today_activity.sleep_hours if today_activity else 0.0,
            "today_score": today_score.total_score if today_score else None,
            "tasks_count": len(today_tasks),
            "tasks_completed": sum(1 for t in today_tasks if t.completed),
        }

        total_acts_count = DailyActivity.query.filter_by(user_id=user_id).count()
        actions = []

        # Intent: Data Source telemetry
        if any(w in query_lower for w in ["where is my data coming from", "where does my data come from", "data source", "where is my data", "source of data"]):
            from app.models.health_source import HealthDataSource
            source = HealthDataSource.query.filter_by(user_id=user_id, source_type="HEALTH_CONNECT").first()
            if source and source.status == "CONNECTED":
                last_sync = f" (last synced {source.last_sync_at.strftime('%I:%M %p')})" if source.last_sync_at else ""
                reply = (
                    f"Your health data is automatically synced from your phone via Health Connect{last_sync}. "
                    "You can also review sync status or add manual adjustments anytime in the Activity section."
                )
            else:
                reply = (
                    "Your current health information was entered manually. "
                    "You can connect your phone via Android Health Connect (compatible with Google Fit and other health trackers) for automated tracking."
                )
            actions = [{"label": "View Activity", "url": "/activity", "action": "view_activity"}]

        # Intent: "Why are you recommending this?" / "Why this recommendation?" / "Why hydration/sleep/activity?"
        elif any(w in query_lower for w in ["why are you recommending", "why this recommendation", "why recommend", "why are you telling me", "why hydration", "why sleep"]):
            if today_rec:
                from app.services.drift_service import RoutineDriftService
                drift_info = RoutineDriftService.detect_routine_drift(user_id=user_id, target_date=today)
                if drift_info.get("has_drift"):
                    signals = [d["message"] for d in drift_info.get("dimensions", []) if d.get("status") in ["lower", "higher"]]
                    drift_context = " ".join(signals[:2])
                    reply = f"Today's guidance focuses on {today_rec.category.replace('_', ' ')} because {drift_context}"
                else:
                    why_clean = today_rec.explanation.split(": ", 1)[-1] if ": " in today_rec.explanation else today_rec.explanation
                    reply = f"Today's guidance focuses on {today_rec.category.replace('_', ' ')}: {why_clean}"
            else:
                reply = "I don't have enough recent data to explain today's recommendation yet. Log your day in Activity to receive a tailored focus."
            actions = [{"label": "View Today's Focus", "url": "/plan", "action": "view_plan"}]

        # Intent: "What changed this week?" / "What's different from my normal routine?" / "Routine drift"
        elif any(w in query_lower for w in ["what changed this week", "what changed", "different from my normal", "different from normal", "routine drift", "how is my routine", "how am i doing", "progress", "insights"]):
            from app.services.drift_service import RoutineDriftService
            drift_info = RoutineDriftService.detect_routine_drift(user_id=user_id, target_date=today)
            if drift_info["status"] == "insufficient_history":
                reply = "I don't have enough recent data to answer that yet. Keep logging for a few more days so I can learn your normal routine."
            elif drift_info["has_drift"]:
                dims_summary = "; ".join([f"{d['name']}: {d['message']}" for d in drift_info.get("dimensions", []) if d.get("status") != "consistent"])
                reply = f"Your routine looks different this week compared to your usual pattern: {dims_summary}."
            else:
                reply = "Your routine has been steady this week! Your sleep, daily movement, and hydration are all tracking closely with your normal pattern."
            actions = [{"label": "Open Insights", "url": "/insights", "action": "open_insights"}]

        # Intent 1: "Why did my score fall / change / drop?"
        elif any(w in query_lower for w in ["score", "why did my score", "score fall", "score drop", "score low", "score change"]):
            if not today_score:
                reply = (
                    "Your daily Wellness Score is currently pending because I don't have enough recent data to evaluate today's score yet. "
                    "Once you record your steps and rest on the Activity page, I will immediately calculate your breakdown."
                )
            else:
                from app.services.drift_service import RoutineDriftService
                drift_info = RoutineDriftService.detect_routine_drift(user_id=user_id, target_date=today)
                if drift_info.get("has_drift"):
                    lower_dims = [d["name"].lower() for d in drift_info.get("dimensions", []) if d.get("status") == "lower"]
                    higher_dims = [d["name"].lower() for d in drift_info.get("dimensions", []) if d.get("status") == "higher"]
                    
                    reasons = []
                    if lower_dims:
                        reasons.append(f"your recent {' and '.join(lower_dims)} are lower than your usual pattern")
                    if higher_dims:
                        reasons.append(f"your {' and '.join(higher_dims)} improved")

                    reason_str = " while ".join(reasons) if reasons else "your daily consistency shifted"
                    reply = (
                        f"Your Wellness Score is {today_score.total_score:.0f}/100. "
                        f"The main shift is that {reason_str}. "
                        "Checking off your remaining daily habits is the fastest way to give it a boost."
                    )
                else:
                    subscores = [
                        ("Activity", today_score.activity_score),
                        ("Hydration", today_score.hydration_score),
                        ("Sleep", today_score.sleep_score),
                        ("Tasks", today_score.task_score),
                        ("Consistency", today_score.consistency_score),
                    ]
                    lowest = sorted(subscores, key=lambda x: x[1])[0]
                    reply = (
                        f"Your Wellness Score today is {today_score.total_score:.0f}/100. "
                        f"Your strongest area is {sorted(subscores, key=lambda x: x[1])[-1][0]}, "
                        f"while {lowest[0]} ({lowest[1]:.0f}/100) has the most room for a quick boost before the day ends."
                    )
            actions = [{"label": "View Score Breakdown", "url": "/dashboard", "action": "view_score"}]

        # Intent: "Build my day" / "Plan my day"
        elif any(w in query_lower for w in ["build my day", "plan my day", "my day", "day flow", "daily plan"]):
            from app.services.drift_service import RoutineDriftService
            drift = RoutineDriftService.detect_routine_drift(user_id=user_id, target_date=today)
            climate = "Steady"
            if drift.get("has_drift"):
                climate = "Shifted"
            reply = (
                f"I've structured your day into 5 connected stages (Morning, Midday, Afternoon, Evening, Night) "
                f"adapted to your {climate.lower()} routine pattern. Start with your morning nourishment, maintain steady hydration midday, "
                f"take a 20-30 min activity break this afternoon, and wind down tonight."
            )
            actions = [
                {"label": "✦ Build My Day", "url": "/plan#day-timeline-container", "action": "build_day"},
                {"label": "Open Plan", "url": "/plan", "action": "open_plan"},
            ]

        # Intent: Meal / What to eat / Specific dietary or recipe queries
        elif any(w in query_lower for w in [
            "what should i eat", "what to eat", "meal plan", "recipe", "recipes",
            "vegetarian dinner", "vegetarian", "egg-based", "egg", "chicken",
            "tamil recipe", "tamil recipes", "swap my lunch", "swap lunch", "swap breakfast",
            "why did you suggest this meal", "why this meal"
        ]):
            from app.services.meal_plan_service import MealPlanService
            plan = MealPlanService.get_today_meal_plan(user_id=user_id, target_date=today)
            meals = plan.get("meals", {})

            if "swap" in query_lower:
                slot = "lunch" if "lunch" in query_lower else ("breakfast" if "breakfast" in query_lower else "dinner")
                alts = MealPlanService.get_meal_alternatives(user_id=user_id, meal_type=slot, current_meal_id="")
                alt_names = [a["name"] for a in alts[:2]]
                reply = f"Great alternatives for your {slot}: {', or '.join(alt_names)}. You can swap meals with one click on the Plan page."
                actions = [
                    {"label": f"Swap {slot.title()}", "url": "/plan#meal-flow-section", "action": "swap_meal"},
                ]
            elif "why" in query_lower:
                reply = f"Today's meal plan matches your routine: {plan.get('context_reason', 'Balanced daily nourishment.')}"
                actions = [{"label": "Open Plan", "url": "/plan", "action": "open_plan"}]
            elif "tamil" in query_lower:
                reply = "Found healthy Tamil options: Ragi Vegetable Dosa for breakfast, Tomato Rasam with Steamed Millet for dinner. Watch step-by-step videos on the Plan page."
                actions = [
                    {"label": "Show Tamil Recipes", "url": "/plan#recipe-discovery-section", "action": "show_tamil_recipes"},
                ]
            elif "vegetarian" in query_lower:
                dinner_name = meals.get("dinner", {}).get("name", "Moong Dal & Vegetable Khichdi")
                reply = f"For a balanced vegetarian dinner, I recommend {dinner_name}. It's gentle on digestion and supports restorative sleep."
                actions = [
                    {"label": "Show Vegetarian Recipes", "url": "/plan#recipe-discovery-section", "action": "show_veg_recipes"},
                ]
            elif "egg" in query_lower:
                reply = "For an energizing egg-based meal, try a Spinach & Mushroom Egg Bhurji or Hard-Boiled Eggs with black pepper."
                actions = [
                    {"label": "Show Egg Recipes", "url": "/plan#recipe-discovery-section", "action": "show_egg_recipes"},
                ]
            elif "chicken" in query_lower:
                lunch_chick = meals.get("lunch", {}).get("name", "Grilled Lemon Herb Chicken Bowl")
                reply = f"For high-protein lean options, I suggest {lunch_chick} or Chicken Tikka with warm phulkas."
                actions = [
                    {"label": "Show Chicken Recipes", "url": "/plan#recipe-discovery-section", "action": "show_chicken_recipes"},
                ]
            else:
                br_name = meals.get("breakfast", {}).get("name", "Balanced Breakfast")
                lu_name = meals.get("lunch", {}).get("name", "Wholesome Lunch")
                di_name = meals.get("dinner", {}).get("name", "Nourishing Dinner")
                reply = f"Today's meal plan features {br_name} for breakfast, {lu_name} for lunch, and {di_name} for dinner. {plan.get('context_reason', '')}"
                actions = [
                    {"label": "Open Plan", "url": "/plan", "action": "open_plan"},
                    {"label": "Show Recipes", "url": "/plan#recipe-discovery-section", "action": "show_recipes"},
                ]

        # Intent 2: "What should I focus on today?" / "What to do today?"
        elif any(w in query_lower for w in ["focus", "what to do", "what should i do", "priority", "task"]):
            from app.services.recommendation_service import RecommendationService
            focus = RecommendationService.get_focus_item(today_rec, user_id=user_id)
            reply = f"Today's primary focus: {focus['title']} ({focus['icon']}). {focus['action']} Why? {focus['why']}"
            actions = [
                {"label": "✦ Build My Day", "url": "/plan#day-timeline-container", "action": "build_day"},
                {"label": "Open Plan", "url": "/plan", "action": "open_plan"},
            ]

        # Intent 3: "Average sleep / steps / water this week" / "How am I doing?" / "Progress"
        elif any(w in query_lower for w in ["sleep", "average sleep", "sleep this week", "how much sleep", "how much did i sleep", "average steps", "steps this week", "water this week", "how am i doing", "show my progress"]):
            if not sleep_list and not steps_list:
                reply = "I don't have enough recent data to answer that yet. Log today's activity to start building your weekly averages."
                actions = [
                    {"label": "Open Insights", "url": "/insights", "action": "open_insights"},
                    {"label": "View Activity", "url": "/activity", "action": "view_activity"},
                ]
            else:
                days_counted = len(recent_acts)
                reply = (
                    f"Based on your actual entries over the past 7 days ({days_counted} day{'s' if days_counted != 1 else ''} logged): "
                    f"you averaged {avg_steps_7d:,} steps per day, {avg_sleep_7d:.1f} hours of sleep, and {avg_water_7d:.1f}L of water."
                )
                actions = [{"label": "Open Insights", "url": "/insights", "action": "open_insights"}]

        # Intent 4: "How is my activity trending?"
        elif any(w in query_lower for w in ["trend", "trending", "how is my activity", "progress", "trajectory"]):
            if len(recent_acts) < 3:
                reply = "I don't have enough recent data to answer that yet. I need at least 3 logged days to calculate a personal trend slope."
            else:
                from app.services.report_service import ReportService
                direction, summary = ReportService.analyze_behavioral_trends(recent_acts, [])
                reply = f"Your activity trajectory is currently {direction.upper()}. {summary}"
                actions = [{"label": "Open Insights", "url": "/insights", "action": "open_insights"}]

        # Intent 5: Dietary / Meal / Nutrition questions
        elif any(w in query_lower for w in ["diet", "food", "eat", "meal", "nutrition", "calories"]):
            pref = profile.dietary_preference if profile else "balanced"
            goal = profile.health_goal if profile else "maintenance"
            reply = f"Your nutrition is structured around a {pref.title()} approach supporting your {goal.replace('_', ' ')} goal. See your Plan for full meals."
            actions = [{"label": "Open Plan", "url": "/plan", "action": "open_plan"}]

        # General friendly wellness reply
        else:
            first_name = profile.user.name.split(' ')[0] if profile and profile.user else 'there'
            if total_acts_count == 0:
                reply = (
                    f"Hi {first_name}! Welcome to Vitalis AI. You haven't logged any activity yet, "
                    "so I don't have historical data to analyze. Once you record your first day in the Activity tab, "
                    "you can ask me about your scores, weekly sleep, trends, and daily priorities!"
                )
                actions = [{"label": "+ Add Activity", "url": "/activity", "action": "add_activity"}]
            else:
                reply = (
                    f"Hi {first_name}! Over your recent logged days, your daily step average is {avg_steps_7d:,} steps and your sleep average is {avg_sleep_7d:.1f} hours. "
                    "Feel free to ask me things like 'What should I eat today?', 'Why did my score change?', 'What should I focus on today?', or 'Build my day'."
                )
                actions = [
                    {"label": "✦ Build My Day", "url": "/plan#day-timeline-container", "action": "build_day"},
                    {"label": "Open Plan", "url": "/plan", "action": "open_plan"},
                ]

        return {
            "reply": reply,
            "disclaimer": cls.MEDICAL_DISCLAIMER,
            "grounded_data": grounded,
            "actions": actions,
        }

    # Backward compatible classmethod alias
    handle_user_query = answer_query
