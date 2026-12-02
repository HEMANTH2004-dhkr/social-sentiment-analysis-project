import pytest

from storage import MySQLStorage


def test_mysql_insert_retrieve_delete_round_trip():
    storage = MySQLStorage()
    try:
        status = storage.status()
    except ValueError as exc:
        pytest.skip(f"MySQL configuration is incomplete: {exc}")
    if not status["configured"]:
        pytest.skip("Set MYSQL_HOST, MYSQL_USER, and MYSQL_DATABASE to run live MySQL CRUD validation.")

    text = "Integration test review: the camera is excellent."
    batch_id = None
    try:
        saved = storage.save_records([{
            "analysis_type": "single",
            "review_text": text,
            "result": {
                "sentiment": "Positive",
                "compound_score": 0.75,
                "aspects": [{"aspect": "Camera", "sentiment": "Positive"}],
                "emotions": [{"emotion": "Joy", "count": 1, "evidence": ["excellent"]}],
            },
        }])
        batch_id = saved["batch_id"]
        records = storage.list_records({"batch_id": batch_id}, limit=10)
        assert len(records) == 1
        assert records[0]["review_text"] == text
        assert records[0]["analysis_payload"]["aspects"][0]["aspect"] == "Camera"

        assert storage.delete_record(records[0]["id"]) is True
        assert storage.list_records({"batch_id": batch_id}, limit=10) == []
    finally:
        if batch_id:
            for record in storage.list_records({"batch_id": batch_id}, limit=10):
                storage.delete_record(record["id"])
