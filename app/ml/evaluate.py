"""
Model Evaluation Utilities.
Calculates rigorous, real metrics (accuracy, precision, recall, F1, confusion matrix)
without hard-coded or fabricated numbers.
"""

from typing import Dict, Any, List

try:
    import numpy as np
    from sklearn.metrics import (
        accuracy_score,
        precision_score,
        recall_score,
        f1_score,
        confusion_matrix,
        classification_report,
    )
    SKLEARN_AVAILABLE = True
except ImportError:
    np = None
    SKLEARN_AVAILABLE = False


def evaluate_classifier(
    y_true: Any,
    y_pred: Any,
    classes: List[str]
) -> Dict[str, Any]:
    """Calculate comprehensive classification metrics."""
    if not SKLEARN_AVAILABLE:
        raise RuntimeError("Classifier evaluation requires numpy and scikit-learn.")
    acc = float(accuracy_score(y_true, y_pred))
    prec_macro = float(precision_score(y_true, y_pred, average="macro", zero_division=0))
    rec_macro = float(recall_score(y_true, y_pred, average="macro", zero_division=0))
    f1_macro = float(f1_score(y_true, y_pred, average="macro", zero_division=0))

    prec_weighted = float(precision_score(y_true, y_pred, average="weighted", zero_division=0))
    rec_weighted = float(recall_score(y_true, y_pred, average="weighted", zero_division=0))
    f1_weighted = float(f1_score(y_true, y_pred, average="weighted", zero_division=0))

    cm = confusion_matrix(y_true, y_pred, labels=classes).tolist()
    clf_report = classification_report(y_true, y_pred, labels=classes, output_dict=True, zero_division=0)

    return {
        "accuracy": round(acc, 4),
        "precision_macro": round(prec_macro, 4),
        "recall_macro": round(rec_macro, 4),
        "f1_macro": round(f1_macro, 4),
        "precision_weighted": round(prec_weighted, 4),
        "recall_weighted": round(rec_weighted, 4),
        "f1_weighted": round(f1_weighted, 4),
        "confusion_matrix": cm,
        "classes": list(classes),
        "classification_report": clf_report,
    }
