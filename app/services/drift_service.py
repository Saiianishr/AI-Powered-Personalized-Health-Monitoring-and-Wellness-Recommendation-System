"""
Personal Routine Baseline & Routine Drift Intelligence Service.
Computes user-specific rolling baselines (7d, 14d, 28d) strictly from the individual's own history.
Detects meaningful routine drift (Sleep, Movement, Exercise, Hydration) using neutral, non-diagnostic language.
"""

from typing import Dict, Any, List, Optional, Tuple
from datetime import date, timedelta
import numpy as np

from app.extensions import db
from app.models.activity import DailyActivity
from app.models.health_profile import HealthProfile


class RoutineDriftService:
    """Calculates user-specific longitudinal baselines and detects behavioral routine drift."""

    MIN_DAYS_FOR_BASELINE = 3
    FULL_BASELINE_DAYS = 7

    @classmethod
    def calculate_personal_baseline(cls, user_id: int, target_date: Optional[date] = None, window_days: int = 14) -> Dict[str, Any]:
        """
        Derive personal historical baseline for the user over the specified lookback window.
        Strictly computes against the user's own data—never arbitrary population assumptions.
        """
        if target_date is None:
            target_date = date.today()

        start_date = target_date - timedelta(days=window_days)
        activities = DailyActivity.query.filter(
            DailyActivity.user_id == user_id,
            DailyActivity.date >= start_date,
            DailyActivity.date < target_date,  # Prior days only to baseline today
        ).order_by(DailyActivity.date.asc()).all()

        logged_days = len(activities)

        if logged_days < cls.MIN_DAYS_FOR_BASELINE:
            return {
                "status": "insufficient_history",
                "logged_days": logged_days,
                "message": "Still learning your routine",
                "window_days": window_days,
                "baseline": None,
            }

        steps = [a.steps for a in activities if a.steps is not None and not a.is_anomaly]
        sleep = [a.sleep_hours for a in activities if a.sleep_hours is not None and a.sleep_hours > 0 and not a.is_anomaly]
        water = [a.water_liters for a in activities if a.water_liters is not None and a.water_liters > 0 and not a.is_anomaly]
        exercise = [a.exercise_minutes for a in activities if a.exercise_minutes is not None and not a.is_anomaly]

        baseline = {
            "steps_mean": float(np.mean(steps)) if steps else 0.0,
            "steps_std": float(np.std(steps)) if len(steps) > 1 else 0.0,
            "sleep_mean": round(float(np.mean(sleep)), 1) if sleep else 0.0,
            "sleep_std": round(float(np.std(sleep)), 2) if len(sleep) > 1 else 0.0,
            "water_mean": round(float(np.mean(water)), 1) if water else 0.0,
            "water_std": round(float(np.std(water)), 2) if len(water) > 1 else 0.0,
            "exercise_mean": round(float(np.mean(exercise)), 1) if exercise else 0.0,
            "exercise_std": round(float(np.std(exercise)), 2) if len(exercise) > 1 else 0.0,
        }

        reliability = "full" if logged_days >= cls.FULL_BASELINE_DAYS else "preliminary"

        return {
            "status": "established",
            "reliability": reliability,
            "logged_days": logged_days,
            "window_days": window_days,
            "message": "Personal baseline established",
            "baseline": baseline,
        }

    @classmethod
    def detect_routine_drift(
        cls,
        user_id: int,
        target_date: Optional[date] = None,
        recent_window_days: int = 3,
        baseline_window_days: int = 14
    ) -> Dict[str, Any]:
        """
        Detect meaningful shifts between the user's recent pattern and their established baseline.
        Surfaces dimensions that have changed using neutral, non-diagnostic lifestyle terminology.
        """
        if target_date is None:
            target_date = date.today()

        baseline_res = cls.calculate_personal_baseline(user_id=user_id, target_date=target_date, window_days=baseline_window_days)
        if baseline_res["status"] == "insufficient_history":
            return {
                "has_drift": False,
                "status": "insufficient_history",
                "drift_summary": "Still learning your routine",
                "message": "Vitalis is still learning your routine. Keep logging for a few more days to unlock drift intelligence.",
                "dimensions": [],
                "main_change": None,
                "confidence": 0.5,
            }

        baseline = baseline_res["baseline"]

        # Fetch recent window activities (e.g. past 3-5 days including target_date if logged)
        recent_start = target_date - timedelta(days=recent_window_days - 1)
        recent_acts = DailyActivity.query.filter(
            DailyActivity.user_id == user_id,
            DailyActivity.date >= recent_start,
            DailyActivity.date <= target_date,
        ).order_by(DailyActivity.date.asc()).all()

        if not recent_acts:
            return {
                "has_drift": False,
                "status": "no_recent_data",
                "drift_summary": "No recent entries",
                "message": "No recent activity recorded to evaluate against your baseline.",
                "dimensions": [],
                "main_change": None,
                "confidence": 0.6,
            }

        recent_steps = [a.steps for a in recent_acts if a.steps is not None]
        recent_sleep = [a.sleep_hours for a in recent_acts if a.sleep_hours is not None and a.sleep_hours > 0]
        recent_water = [a.water_liters for a in recent_acts if a.water_liters is not None and a.water_liters > 0]
        recent_exercise = [a.exercise_minutes for a in recent_acts if a.exercise_minutes is not None]

        cur_steps = float(np.mean(recent_steps)) if recent_steps else 0.0
        cur_sleep = float(np.mean(recent_sleep)) if recent_sleep else 0.0
        cur_water = float(np.mean(recent_water)) if recent_water else 0.0
        cur_exercise = float(np.mean(recent_exercise)) if recent_exercise else 0.0

        dimensions = []
        drift_signals = []

        # 1. Sleep Dimension Evaluation
        b_sleep = baseline["sleep_mean"]
        if b_sleep > 0 and cur_sleep > 0:
            diff_sleep = round(cur_sleep - b_sleep, 1)
            if diff_sleep <= -1.2:
                dimensions.append({
                    "name": "Sleep",
                    "status": "lower",
                    "indicator": "↓",
                    "badge": "Needs attention",
                    "shift_amount": f"{abs(diff_sleep)}h less",
                    "message": f"Nightly sleep averaged {abs(diff_sleep)}h below your normal pattern ({cur_sleep:.1f}h vs {b_sleep:.1f}h).",
                    "actionable_tip": "Prioritizing an earlier wind-down tonight could help restore your rhythm.",
                })
                drift_signals.append("Sleep ↓")
            elif diff_sleep >= 1.0:
                dimensions.append({
                    "name": "Sleep",
                    "status": "higher",
                    "indicator": "↑",
                    "badge": "Expanded rest",
                    "shift_amount": f"+{diff_sleep}h more",
                    "message": f"Nightly rest expanded by {diff_sleep}h compared to your baseline.",
                    "actionable_tip": "Your body has been getting extra recovery time recently.",
                })
            else:
                dimensions.append({
                    "name": "Sleep",
                    "status": "consistent",
                    "indicator": "→",
                    "badge": "Consistent",
                    "shift_amount": "Typical",
                    "message": f"Sleep duration remains consistent with your usual {b_sleep:.1f}h pattern.",
                    "actionable_tip": "Keep this steady sleep schedule going.",
                })

        # 2. Movement / Steps Dimension
        b_steps = baseline["steps_mean"]
        if b_steps >= 1000:
            pct_steps = ((cur_steps - b_steps) / b_steps) * 100.0
            if pct_steps <= -25.0:
                dimensions.append({
                    "name": "Daily Movement",
                    "status": "lower",
                    "indicator": "↓",
                    "badge": "Needs attention",
                    "shift_amount": f"{abs(int(pct_steps))}% lower",
                    "message": f"Daily steps are ~{abs(int(pct_steps))}% below your usual pattern ({int(cur_steps):,} vs {int(b_steps):,}).",
                    "actionable_tip": "A short 10-minute walk after meals is an easy way to restore movement.",
                })
                drift_signals.append("Activity ↓")
            elif pct_steps >= 25.0:
                dimensions.append({
                    "name": "Daily Movement",
                    "status": "higher",
                    "indicator": "↑",
                    "badge": "Active boost",
                    "shift_amount": f"+{int(pct_steps)}% higher",
                    "message": f"Daily movement is up +{int(pct_steps)}% above your typical pattern ({int(cur_steps):,} steps).",
                    "actionable_tip": "Great momentum! Remember to hydrate and stretch accordingly.",
                })
            else:
                dimensions.append({
                    "name": "Daily Movement",
                    "status": "consistent",
                    "indicator": "→",
                    "badge": "Steady",
                    "shift_amount": "Typical",
                    "message": f"Daily movement matches your usual ~{int(b_steps):,} steps pattern.",
                    "actionable_tip": "Maintaining this consistent baseline builds lasting stamina.",
                })

        # 3. Hydration Dimension
        b_water = baseline["water_mean"]
        if b_water >= 1.0 and cur_water > 0:
            diff_water = round(cur_water - b_water, 1)
            if diff_water <= -0.7:
                dimensions.append({
                    "name": "Hydration",
                    "status": "lower",
                    "indicator": "↓",
                    "badge": "Needs attention",
                    "shift_amount": f"{abs(diff_water)}L lower",
                    "message": f"Recorded water intake is lower than your usual pattern ({cur_water:.1f}L vs {b_water:.1f}L).",
                    "actionable_tip": "Keeping a water bottle near your desk can help you re-hydrate smoothly.",
                })
                drift_signals.append("Hydration ↓")
            elif diff_water >= 0.6:
                dimensions.append({
                    "name": "Hydration",
                    "status": "higher",
                    "indicator": "↑",
                    "badge": "Well hydrated",
                    "shift_amount": f"+{diff_water}L",
                    "message": f"Hydration is noticeably higher than your normal pattern ({cur_water:.1f}L).",
                    "actionable_tip": "Excellent hydration discipline.",
                })
            else:
                dimensions.append({
                    "name": "Hydration",
                    "status": "consistent",
                    "indicator": "→",
                    "badge": "Steady",
                    "shift_amount": "Typical",
                    "message": f"Hydration intake is on track with your usual {b_water:.1f}L pattern.",
                    "actionable_tip": "Consistent daily fluid intake supports energy and focus.",
                })

        # 4. Routine Consistency (Logging regularity over the past 7 days)
        week_start = target_date - timedelta(days=6)
        week_count = DailyActivity.query.filter(
            DailyActivity.user_id == user_id,
            DailyActivity.date >= week_start,
            DailyActivity.date <= target_date,
        ).count()
        consistency_status = "Consistent" if week_count >= 5 else ("Building" if week_count >= 3 else "Variable")
        dimensions.append({
            "name": "Consistency",
            "status": "consistent" if week_count >= 5 else "variable",
            "indicator": "↑" if week_count >= 5 else "→",
            "badge": consistency_status,
            "shift_amount": f"{week_count}/7 days logged",
            "message": f"You logged activity on {week_count} of the last 7 days.",
            "actionable_tip": "Regular daily check-ins make personalized insights increasingly accurate.",
        })

        has_drift = len(drift_signals) > 0

        if has_drift:
            drift_summary = f"Your routine looks different this week ({', '.join(drift_signals)})."
            main_change = f"Your recent pattern shows lower {', '.join([s.split(' ')[0].lower() for s in drift_signals])} than your usual baseline."
        else:
            drift_summary = "Your routine is steady and consistent with your baseline."
            main_change = "Your activity, sleep, and hydration are tracking closely with your established pattern."

        return {
            "has_drift": has_drift,
            "status": "evaluated",
            "drift_summary": drift_summary,
            "message": "Your recent pattern is different from your usual activity." if has_drift else "Your recent pattern is close to your usual activity.",
            "dimensions": dimensions,
            "main_change": main_change,
            "drift_signals": drift_signals,
            "confidence": 0.85 if baseline_res["reliability"] == "full" else 0.70,
            "baseline": baseline,
        }
