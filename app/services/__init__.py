"""Application services, imported lazily to avoid unnecessary startup dependencies."""

from importlib import import_module

_EXPORTS = {
    "get_curated_meal_plan": ("food_db", "get_curated_meal_plan"),
    "get_personalized_exercise_plan": ("exercise_db", "get_personalized_exercise_plan"),
    "ScoringService": ("scoring_service", "ScoringService"),
    "RecommendationService": ("recommendation_service", "RecommendationService"),
    "ActivityService": ("activity_service", "ActivityService"),
    "get_user_data_availability": ("activity_service", "get_user_data_availability"),
    "ReportService": ("report_service", "ReportService"),
    "WellnessAssistantService": ("assistant_service", "WellnessAssistantService"),
    "AuditService": ("audit_service", "AuditService"),
    "ErrorTrackingService": ("error_service", "ErrorTrackingService"),
    "EmailService": ("email_service", "EmailService"),
    "EmailOTPService": ("email_otp_service", "EmailOTPService"),
    "FirebaseAuthService": ("firebase_service", "FirebaseAuthService"),
}

__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = _EXPORTS[name]
    return getattr(import_module(f"{__name__}.{module_name}"), attribute_name)
