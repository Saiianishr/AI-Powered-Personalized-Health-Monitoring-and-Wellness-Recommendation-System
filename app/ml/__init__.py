"""Machine-learning components, imported lazily to keep web startup lightweight."""

from importlib import import_module

_EXPORTS = {
    "ALL_FEATURES": ("feature_engineering", "ALL_FEATURES"),
    "NUMERICAL_FEATURES": ("feature_engineering", "NUMERICAL_FEATURES"),
    "CATEGORICAL_FEATURES": ("feature_engineering", "CATEGORICAL_FEATURES"),
    "extract_features_from_history": ("feature_engineering", "extract_features_from_history"),
    "build_preprocessor": ("preprocessing", "build_preprocessor"),
    "ModelRegistry": ("model_registry", "ModelRegistry"),
    "ModelHealthMonitor": ("model_health", "ModelHealthMonitor"),
    "PredictionService": ("prediction_service", "PredictionService"),
    "FallbackRecommendationEngine": ("fallback", "FallbackRecommendationEngine"),
    "DriftDetector": ("drift_detection", "DriftDetector"),
}

__all__ = list(_EXPORTS)


def __getattr__(name):
    if name not in _EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attribute_name = _EXPORTS[name]
    return getattr(import_module(f"{__name__}.{module_name}"), attribute_name)
