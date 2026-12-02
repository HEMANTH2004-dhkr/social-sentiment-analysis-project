from io import BytesIO
from unittest.mock import Mock

import pytest
from werkzeug.datastructures import FileStorage

from analyzer import SentimentAnalyzer
from dataset_analyzer import analyze_dataset


def test_analyzer_reports_aspect_sentiment_and_emotions():
    result = SentimentAnalyzer().analyze(
        "I love the camera, but the battery is awful and I am frustrated."
    )

    aspects = {item["aspect"]: item["sentiment"] for item in result["aspects"]}
    emotions = {item["emotion"] for item in result["emotions"]}
    assert aspects["Camera"] == "Positive"
    assert aspects["Battery"] == "Negative"
    assert {"Joy", "Anger"} <= emotions


def test_lime_returns_local_word_attributions():
    explanation = SentimentAnalyzer().explain("The food was delightful and delicious.")

    assert explanation["sentiment"] == "Positive"
    assert explanation["features"]
    assert all(item["effect"] in {"supports", "opposes"} for item in explanation["features"])


def test_dataset_includes_aspect_and_emotion_summaries():
    content = b'review\n"I love the camera and feel happy"\n"The battery is awful and frustrating"\n'
    upload = FileStorage(stream=BytesIO(content), filename="reviews.csv")

    result = analyze_dataset(upload, SentimentAnalyzer())

    assert result["rows_analyzed"] == 2
    assert {item["aspect"] for item in result["aspect_summary"]} >= {"Camera", "Battery"}
    assert {item["emotion"] for item in result["emotion_summary"]} >= {"Joy", "Anger"}
    assert all("aspects" in review and "emotions" in review for review in result["reviews"])


def test_dataset_normalizes_duplicates_and_reports_skipped_rows():
    upload = FileStorage(
        stream=BytesIO(b'review,metadata\n"Great camera",x\n" Great   CAMERA ",x\n,x\n"   ",x\n'),
        filename="reviews.csv",
    )
    analyzer = Mock(engine_name="test")
    analyzer.analyze.return_value = {
        "sentiment": "Positive", "percentages": {"Positive": 100, "Negative": 0, "Neutral": 0},
        "compound_score": 0.8, "explanation": "positive", "aspects": [], "emotions": [],
    }

    result = analyze_dataset(upload, analyzer)

    assert result["rows_received"] == 4
    assert result["rows_analyzed"] == 2
    assert result["unique_reviews"] == 1
    assert result["duplicate_reviews"] == 1
    assert result["rows_skipped_missing"] == 1
    assert result["rows_skipped_empty"] == 1
    analyzer.analyze.assert_called_once_with("Great camera")


def test_dataset_rejects_long_reviews_and_invalid_alert_threshold(monkeypatch):
    long_review = FileStorage(
        stream=BytesIO(("review\n" + "x" * 20001 + "\n").encode()),
        filename="long.csv",
    )
    with pytest.raises(ValueError, match="character limit"):
        analyze_dataset(long_review, SentimentAnalyzer())

    monkeypatch.setenv("MSKE_NEGATIVE_ALERT_THRESHOLD", "101")
    upload = FileStorage(stream=BytesIO(b"review\nGreat product\n"), filename="reviews.csv")
    with pytest.raises(ValueError, match="0 to 100"):
        analyze_dataset(upload, SentimentAnalyzer())


def test_dataset_accepts_excel_upload():
    import pandas as pd

    buffer = BytesIO()
    pd.DataFrame({"review": ["The food was delicious."]}).to_excel(buffer, index=False)
    buffer.seek(0)
    upload = FileStorage(stream=buffer, filename="reviews.xlsx")

    result = analyze_dataset(upload, SentimentAnalyzer())

    assert result["rows_analyzed"] == 1
    assert result["reviews"][0]["review"] == "The food was delicious."
