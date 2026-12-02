import json
from unittest.mock import Mock

import pytest
from mysql.connector import Error as MySQLConnectorError

from app import analyzer as app_analyzer
from app import app as flask_app
from app import storage as app_storage
from storage import MySQLStorage


def clear_mysql_environment(monkeypatch):
    for name in ("MYSQL_HOST", "MYSQL_PORT", "MYSQL_USER", "MYSQL_DATABASE", "MYSQL_PASSWORD"):
        monkeypatch.delenv(name, raising=False)


def test_mysql_is_optional_when_no_configuration_is_present(monkeypatch):
    clear_mysql_environment(monkeypatch)

    storage = MySQLStorage()

    assert storage.status() == {
        "configured": False,
        "message": "MySQL is not configured; analyses will not be saved.",
    }
    assert storage.save_records([]) == {"configured": False, "saved_records": 0}


def test_mysql_persists_result_payloads_when_configured(monkeypatch):
    monkeypatch.setenv("MYSQL_HOST", "localhost")
    monkeypatch.setenv("MYSQL_USER", "sentiment")
    monkeypatch.setenv("MYSQL_DATABASE", "sentiment_app")
    connection = Mock()
    cursor = Mock()
    connection.cursor.return_value = cursor
    monkeypatch.setattr("storage.mysql.connector.connect", lambda **settings: connection)

    result = MySQLStorage().save_records([{
        "analysis_type": "single",
        "review_text": "The camera is excellent.",
        "result": {
            "text": "The camera is excellent.",
            "review": "The camera is excellent.",
            "sentiment": "Positive",
            "compound_score": 0.7,
            "aspects": [{"aspect": "Camera", "sentiment": "Positive"}],
        },
    }])

    assert result["configured"] is True
    assert result["saved_records"] == 1
    assert len(result["batch_id"]) == 36
    connection.commit.assert_called_once()
    connection.close.assert_called_once()
    inserted = cursor.executemany.call_args.args[1][0]
    saved_payload = json.loads(inserted[6])
    assert "text" not in saved_payload
    assert "review" not in saved_payload
    assert saved_payload["aspects"][0]["aspect"] == "Camera"


def test_mysql_history_retrieval_and_delete_are_parameterized(monkeypatch):
    connection = Mock()
    cursor = Mock()
    cursor.fetchall.return_value = [{
        "id": 8, "analysis_payload": '{"emotions": []}', "review_text": "The camera is good.",
    }]
    connection.cursor.return_value = cursor
    storage = MySQLStorage()
    monkeypatch.setattr(storage, "_connect", lambda: connection)

    records = storage.list_records({
        "start_date": "2026-01-01", "end_date": "2026-01-31",
        "sentiment": "Positive", "emotion": "Joy", "aspect": "Camera",
    })
    select_call = cursor.execute.call_args_list[1]
    query, params = select_call.args
    assert "created_at >= %s" in query
    assert "created_at < DATE_ADD(%s, INTERVAL 1 DAY)" in query
    assert "sentiment_analyses.sentiment = %s" in query
    assert params == ["2026-01-01", "2026-01-31", "Positive", "Joy", "Camera", 50]
    assert records[0]["analysis_payload"] == {"emotions": []}

    cursor.rowcount = 1
    assert storage.delete_record(8) is True
    assert cursor.execute.call_args.args == ("DELETE FROM sentiment_analyses WHERE id = %s", (8,))
    connection.commit.assert_called_once()


def test_history_endpoints_reject_invalid_filters(monkeypatch):
    client = flask_app.test_client()

    dashboard = client.get("/api/dashboard?sentiment=unknown")
    history = client.get("/api/history?start_date=20260101")

    assert dashboard.status_code == 400
    assert history.status_code == 400


def test_history_endpoints_report_unconfigured_mysql(monkeypatch):
    clear_mysql_environment(monkeypatch)
    client = flask_app.test_client()

    response = client.get("/api/history")

    assert response.status_code == 503
    assert response.get_json()["configured"] is False


def test_api_cors_allows_local_ui_and_chrome_extension_but_not_arbitrary_sites():
    client = flask_app.test_client()

    local = client.get("/api/model-comparison", headers={"Origin": "http://127.0.0.1:5000"})
    extension = client.get(
        "/api/model-comparison",
        headers={"Origin": "chrome-extension://abcdefghijklmnopabcdefghijklmnop"},
    )
    external = client.get("/api/model-comparison", headers={"Origin": "https://example.com"})

    assert local.headers.get("Access-Control-Allow-Origin") == "http://127.0.0.1:5000"
    assert extension.headers.get("Access-Control-Allow-Origin") == "chrome-extension://abcdefghijklmnopabcdefghijklmnop"
    assert "Access-Control-Allow-Origin" not in external.headers


def test_mysql_dashboard_summarizes_sentiment_aspects_and_emotions():
    connection = Mock()
    cursor = Mock()
    cursor.fetchall.side_effect = [
        [{"day": "2026-01-02", "sentiment": "Negative", "count": 1}],
        [{"sentiment": "Positive", "count": 1}, {"sentiment": "Negative", "count": 1}],
        [],
        [{"aspect": "Camera", "count": 1, "positive": 1, "negative": 0, "neutral": 0}],
        [{"emotion": "Joy", "count": 1}],
    ]
    connection.cursor.return_value = cursor
    storage = MySQLStorage()
    storage._connect = lambda: connection

    dashboard = storage.dashboard({"sentiment": "Positive"})

    assert dashboard["total_reviews"] == 2
    assert dashboard["summary"]["Positive"]["percentage"] == 50
    assert dashboard["aspect_summary"][0]["aspect"] == "Camera"
    assert dashboard["emotion_summary"][0]["emotion"] == "Joy"
    assert dashboard["emotion_summary"][0]["percentage"] == 50
    assert all("sentiment_analyses.sentiment = %s" in call.args[0]
               for call in cursor.execute.call_args_list[1:])


def test_partial_mysql_configuration_is_explicit(monkeypatch):
    clear_mysql_environment(monkeypatch)
    monkeypatch.setenv("MYSQL_HOST", "localhost")

    with pytest.raises(ValueError, match="MYSQL_USER, MYSQL_DATABASE"):
        MySQLStorage().status()


def test_dashboard_reports_mysql_setup_when_unconfigured(monkeypatch):
    clear_mysql_environment(monkeypatch)

    response = flask_app.test_client().get("/api/dashboard")

    assert response.status_code == 200
    assert response.get_json()["configured"] is False


def test_analysis_reports_mysql_connection_failure(monkeypatch):
    monkeypatch.setenv("MYSQL_HOST", "localhost")
    monkeypatch.setenv("MYSQL_USER", "sentiment")
    monkeypatch.setenv("MYSQL_DATABASE", "sentiment_app")
    monkeypatch.setattr(app_analyzer, "analyze", lambda text: {
        "text": text, "sentiment": "Positive", "compound_score": 0.6,
    })
    monkeypatch.setattr(app_analyzer, "explain", lambda text: {"features": []})

    def fail_saving(records):
        raise MySQLConnectorError("connection refused")

    monkeypatch.setattr(app_storage, "save_records", fail_saving)
    response = flask_app.test_client().post("/api/analyze", json={"text": "Good"})

    assert response.status_code == 503
    assert "MySQL persistence failed" in response.get_json()["error"]
