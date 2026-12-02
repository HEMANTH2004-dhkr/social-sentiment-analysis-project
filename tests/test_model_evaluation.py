import pytest

from model_evaluation import evaluate_predictions, majority_vote


def test_evaluation_reports_metrics_confusion_matrix_and_per_class_scores():
    result = evaluate_predictions(
        ["Positive", "Negative", "Neutral", "Negative"],
        ["Positive", "Neutral", "Neutral", "Negative"],
    )

    assert result["accuracy_percent"] == 75
    assert result["confusion_matrix"] == [[1, 0, 0], [0, 1, 1], [0, 0, 1]]
    assert set(result["classification_report"]) >= {"Positive", "Negative", "Neutral"}
    assert result["classification_report"]["Negative"]["recall"] == pytest.approx(0.5)


def test_majority_vote_prefers_neutral_for_a_three_way_tie():
    assert majority_vote(["Positive", "Negative", "Neutral"]) == "Neutral"
    assert majority_vote(["Positive", "Positive", "Negative"]) == "Positive"


def test_majority_vote_rejects_empty_predictions():
    with pytest.raises(ValueError, match="At least one"):
        majority_vote([])
