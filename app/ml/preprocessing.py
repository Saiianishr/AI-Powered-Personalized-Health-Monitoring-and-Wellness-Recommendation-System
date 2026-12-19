"""
Preprocessing Pipeline using scikit-learn ColumnTransformer.
Ensures standardized normalization for numerical features and one-hot encoding for categorical variables.
"""

from typing import Any

try:
    from sklearn.compose import ColumnTransformer
    from sklearn.preprocessing import StandardScaler, OneHotEncoder
    SKLEARN_AVAILABLE = True
except ImportError:
    ColumnTransformer = None
    StandardScaler = None
    OneHotEncoder = None
    SKLEARN_AVAILABLE = False

from app.ml.feature_engineering import NUMERICAL_FEATURES, CATEGORICAL_FEATURES


class IdentityPreprocessor:
    """Pass-through preprocessor used when scikit-learn is unavailable."""

    def transform(self, values: Any) -> Any:
        return values


def build_preprocessor() -> Any:
    """Create a ColumnTransformer preprocessor handling numerical and categorical features."""
    if not SKLEARN_AVAILABLE:
        return IdentityPreprocessor()
    preprocessor = ColumnTransformer(
        transformers=[
            (
                "num",
                StandardScaler(),
                NUMERICAL_FEATURES,
            ),
            (
                "cat",
                OneHotEncoder(handle_unknown="ignore", sparse_output=False),
                CATEGORICAL_FEATURES,
            ),
        ],
        remainder="drop",
    )
    return preprocessor
