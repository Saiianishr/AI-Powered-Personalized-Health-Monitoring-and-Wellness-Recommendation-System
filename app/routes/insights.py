"""
Vitalis AI — Consolidated Insights Blueprint.
Unifies Visual Progress Analytics, Trend Telemetry, Routine Drift, and Weekly Story.
Route: /insights
"""

from datetime import date, timedelta
from typing import Dict, Any, List
import numpy as np
from flask import Blueprint, render_template, g, request
from app.routes.auth import login_required
from app.models.activity import DailyActivity
from app.models.wellness_score import WellnessScore
from app.models.weekly_report import WeeklyReport
from app.services.report_service import ReportService
from app.services.drift_service import RoutineDriftService

insights_bp = Blueprint("insights", __name__)


@insights_bp.route("/insights")
@login_required
def index():
    user = g.user
    today = date.today()

    days = int(request.args.get("days", 7))
    if days not in [7, 14, 30]:
        days = 7

    start_date = today - timedelta(days=days - 1)

    # 1. Activities in selected range
    activities = DailyActivity.query.filter(
        DailyActivity.user_id == user.id,
        DailyActivity.date >= start_date,
        DailyActivity.date <= today,
    ).order_by(DailyActivity.date.asc()).all()

    scores = WellnessScore.query.filter(
        WellnessScore.user_id == user.id,
        WellnessScore.date >= start_date,
        WellnessScore.date <= today,
    ).order_by(WellnessScore.date.asc()).all()

    score_map = {s.date.isoformat(): s.total_score for s in scores}
    act_map = {a.date.isoformat(): a for a in activities}

    # 2. Contiguous time-series data for trend visualization
    labels = []
    steps_data = []
    water_data = []
    sleep_data = []
    score_data = []

    curr = start_date
    while curr <= today:
        d_str = curr.isoformat()
        labels.append(curr.strftime("%b %d"))
        act = act_map.get(d_str)
        if act:
            steps_data.append(act.steps)
            water_data.append(round(act.water_liters, 2))
            sleep_data.append(round(act.sleep_hours, 1))
        else:
            steps_data.append(0)
            water_data.append(0.0)
            sleep_data.append(0.0)
        score_data.append(round(score_map.get(d_str, 0.0), 1))
        curr += timedelta(days=1)

    # 3. Routine Drift & Baseline
    routine_drift = RoutineDriftService.detect_routine_drift(user_id=user.id, target_date=today)
    baseline_res = RoutineDriftService.calculate_personal_baseline(user_id=user.id, target_date=today)
    has_baseline = baseline_res.get("status") == "established"
    base_data = baseline_res.get("baseline") or {}
    what_changed = ReportService.get_what_changed_summary(user_id=user.id, week_end_date=today)

    # Compute actual What Changed deltas (Never fabricate for real users)
    cur_week_start = today - timedelta(days=6)
    prev_week_start = today - timedelta(days=13)
    prev_week_end = today - timedelta(days=7)

    cur_week_acts = [a for a in activities if cur_week_start <= a.date <= today]
    prev_week_acts = DailyActivity.query.filter(
        DailyActivity.user_id == user.id,
        DailyActivity.date >= prev_week_start,
        DailyActivity.date <= prev_week_end
    ).all()

    if cur_week_acts and prev_week_acts:
        cur_steps_avg = sum(a.steps for a in cur_week_acts) / len(cur_week_acts)
        prev_steps_avg = sum(a.steps for a in prev_week_acts) / len(prev_week_acts)
        steps_delta_pct = round(((cur_steps_avg - prev_steps_avg) / max(prev_steps_avg, 1)) * 100, 1)

        cur_sleep_avg = sum(a.sleep_hours for a in cur_week_acts) / len(cur_week_acts)
        prev_sleep_avg = sum(a.sleep_hours for a in prev_week_acts) / len(prev_week_acts)
        sleep_delta_h = round(cur_sleep_avg - prev_sleep_avg, 1)

        cur_water_avg = sum(a.water_liters for a in cur_week_acts) / len(cur_week_acts)
        prev_water_avg = sum(a.water_liters for a in prev_week_acts) / len(prev_week_acts)
        if cur_water_avg > prev_water_avg * 1.05:
            water_status = "increased"
        elif cur_water_avg < prev_water_avg * 0.95:
            water_status = "decreased"
        else:
            water_status = "stable"
    elif cur_week_acts and base_data.get("steps_mean", 0) > 0:
        cur_steps_avg = sum(a.steps for a in cur_week_acts) / len(cur_week_acts)
        steps_delta_pct = round(((cur_steps_avg - base_data["steps_mean"]) / max(base_data["steps_mean"], 1)) * 100, 1)
        cur_sleep_avg = sum(a.sleep_hours for a in cur_week_acts) / len(cur_week_acts)
        sleep_delta_h = round(cur_sleep_avg - base_data.get("sleep_mean", 0.0), 1)
        water_status = "stable"
    else:
        steps_delta_pct = 0.0
        sleep_delta_h = 0.0
        water_status = "stable"

    what_changed["steps_delta_pct"] = steps_delta_pct
    what_changed["sleep_delta_h"] = sleep_delta_h
    what_changed["water_status"] = water_status

    # 4. Today's comparison against Personal Baseline
    today_act = act_map.get(today.isoformat())
    today_steps = today_act.steps if today_act else 0
    today_sleep = today_act.sleep_hours if today_act else 0.0
    today_water = today_act.water_liters if today_act else 0.0

    usual_steps = int(base_data.get("steps_mean", 0))
    usual_sleep = float(base_data.get("sleep_mean", 0.0))
    usual_water = float(base_data.get("water_mean", 0.0))

    if usual_steps > 0:
        if today_steps >= usual_steps * 1.05:
            step_status = "Above your usual pattern"
        elif today_steps <= usual_steps * 0.90 and today_steps > 0:
            step_status = "Below your usual pattern"
        else:
            step_status = "In line with usual pattern"
    else:
        step_status = "Building personal baseline"

    baseline_comparison = {
        "usual_steps": usual_steps,
        "today_steps": today_steps,
        "step_status": step_status,
        "usual_sleep": usual_sleep,
        "today_sleep": today_sleep,
        "usual_water": usual_water,
        "today_water": today_water,
        "has_baseline": has_baseline,
    }

    # 5. Dynamic Story interpretation
    if routine_drift["status"] == "insufficient_history":
        story_headline = "Vitalis is still learning your routine."
        story_subtext = "Log a few more days of activity so your personalized baseline and routine changes can be unlocked."
    elif routine_drift.get("has_drift"):
        story_headline = "Your routine has shifted slightly this week."
        story_subtext = routine_drift.get("neutral_summary", "Recent patterns differ slightly from your historical baseline.")
    else:
        story_headline = "Your routine has stayed steady this week."
        story_subtext = "Your movement, hydration, and sleep consistency are closely tracking your personal baseline."

    # 6. Dynamic Keep Doing & Try Next
    if today_steps >= usual_steps and usual_steps > 0:
        keep_doing = {
            "title": "Consistent Daily Movement",
            "desc": "Your recent movement volume is matching or exceeding your personal baseline.",
            "action_label": "View Pattern",
            "action_url": "#chart-container",
        }
    elif today_water >= 2.0:
        keep_doing = {
            "title": "Steady Daily Hydration",
            "desc": "You are maintaining healthy baseline fluid intake throughout your active hours.",
            "action_label": "View History",
            "action_url": "/activity",
        }
    else:
        keep_doing = {
            "title": "Routine Awareness",
            "desc": "Logging your daily habits regularly establishes the bedrock for accurate wellness intelligence.",
            "action_label": "Log Today",
            "action_url": "/activity",
        }

    if today_sleep < 7.0 and today_sleep > 0:
        try_next = {
            "title": "Protect tonight's sleep window",
            "desc": "Recent rest duration has been slightly abbreviated. An earlier wind-down supports restorative deep sleep.",
            "action_label": "View Plan Recovery",
            "action_url": "/plan#recovery-section",
        }
    elif today_steps < 6000 and today_steps > 0:
        try_next = {
            "title": "Take a 20-min afternoon stroll",
            "desc": "A brisk walk will help re-energize your afternoon and balance daily metabolic expenditure.",
            "action_label": "Explore Movement",
            "action_url": "/plan#movement-section",
        }
    else:
        try_next = {
            "title": "Build a balanced dinner",
            "desc": "Anchor your evening with an easily digestible, wholesome meal to prepare for restful sleep.",
            "action_label": "View Today's Dinner",
            "action_url": "/plan#meal-flow-section",
        }

    # 7. Weekly Story: "Your Week In One View"
    report = ReportService.generate_weekly_report(user_id=user.id, week_end_date=today)
    past_reports = WeeklyReport.query.filter(
        WeeklyReport.user_id == user.id,
        WeeklyReport.id != report.id,
    ).order_by(WeeklyReport.week_start.desc()).limit(8).all()

    logged_days_count = DailyActivity.query.filter(
        DailyActivity.user_id == user.id,
        DailyActivity.date >= report.week_start,
        DailyActivity.date <= report.week_end,
    ).count()

    weekly_story = {
        "main_pattern": story_headline,
        "biggest_change": what_changed.get("summary", "Routine metrics tracking steady with your baseline."),
        "keep_doing": keep_doing["title"],
        "try_next": try_next["title"],
        "next_focus": "Metabolic balance & evening rest recovery",
    }

    return render_template(
        "insights.html",
        user=user,
        profile=user.profile,
        today=today,
        days=days,
        story_headline=story_headline,
        story_subtext=story_subtext,
        what_changed=what_changed,
        baseline=baseline_comparison,
        routine_drift=routine_drift,
        keep_doing=keep_doing,
        try_next=try_next,
        weekly_story=weekly_story,
        labels=labels,
        steps_data=steps_data,
        water_data=water_data,
        sleep_data=sleep_data,
        score_data=score_data,
        report=report,
        past_reports=past_reports,
        logged_days_count=logged_days_count,
        is_demo=user.is_demo,
    )
