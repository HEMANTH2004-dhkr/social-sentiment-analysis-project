from analyzer import SentimentAnalyzer

def test_analyzer_returns_three_percentages():
    result = SentimentAnalyzer().analyze("This is wonderful!")
    assert result["sentiment"] in {"Positive", "Negative", "Neutral"}
    assert set(result["percentages"]) == {"Positive", "Negative", "Neutral"}
    assert abs(sum(result["percentages"].values()) - 100) < 0.1
