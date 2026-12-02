from sklearn.metrics import (
    accuracy_score,
    classification_report,
    confusion_matrix,
    f1_score,
    precision_score,
    recall_score,
)

SENTIMENT_LABELS = ["Positive", "Negative", "Neutral"]


def evaluate_predictions(y_true, y_pred):
    return {
        "accuracy_percent": round(accuracy_score(y_true, y_pred) * 100, 2),
        "macro_precision_percent": round(
            precision_score(y_true, y_pred, labels=SENTIMENT_LABELS, average="macro", zero_division=0) * 100, 2
        ),
        "macro_recall_percent": round(
            recall_score(y_true, y_pred, labels=SENTIMENT_LABELS, average="macro", zero_division=0) * 100, 2
        ),
        "macro_f1_percent": round(
            f1_score(y_true, y_pred, labels=SENTIMENT_LABELS, average="macro", zero_division=0) * 100, 2
        ),
        "confusion_matrix_labels": SENTIMENT_LABELS,
        "confusion_matrix": confusion_matrix(y_true, y_pred, labels=SENTIMENT_LABELS).tolist(),
        "classification_report": classification_report(
            y_true, y_pred, labels=SENTIMENT_LABELS, target_names=SENTIMENT_LABELS,
            output_dict=True, zero_division=0,
        ),
    }


def majority_vote(predictions):
    if not predictions:
        raise ValueError("At least one model prediction is required.")
    counts = {label: sum(prediction == label for prediction in predictions) for label in SENTIMENT_LABELS}
    highest_count = max(counts.values())
    winners = [label for label, count in counts.items() if count == highest_count]
    if len(winners) == 1:
        return winners[0]
    return "Neutral" if "Neutral" in winners else predictions[0]
