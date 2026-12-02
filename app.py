from datetime import date
import json
from pathlib import Path

from flask import Flask, request, jsonify, render_template
from flask_cors import CORS
from dotenv import load_dotenv
from mysql.connector import Error as MySQLConnectorError
from werkzeug.exceptions import RequestEntityTooLarge

ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")

from analyzer import ASPECT_PATTERNS, EMOTION_WORDS, SENTIMENTS, SentimentAnalyzer
from dataset_analyzer import analyze_dataset
from storage import MySQLStorage

app = Flask(__name__, template_folder="templates", static_folder="static")
app.config["MAX_CONTENT_LENGTH"] = 64 * 1024 * 1024
CORS(app, resources={r"/api/*": {
    "origins": [
        "http://127.0.0.1:5000",
        "http://localhost:5000",
        r"chrome-extension://[a-p]{32}",
    ],
}})
analyzer = SentimentAnalyzer()
storage = MySQLStorage()
MODEL_COMPARISON_PATH = ROOT / "models" / "model_comparison.json"

def save_analysis_records(records):
    try:
        return storage.save_records(records), None
    except ValueError as exc:
        return None, (jsonify({"error": str(exc)}), 503)
    except MySQLConnectorError:
        app.logger.exception("MySQL persistence failed")
        return None, (jsonify({"error": "MySQL persistence failed. Check the connection and database permissions."}), 503)

@app.get("/")
def index():
    return render_template("index.html")

@app.get("/health")
def health():
    return jsonify({"status": "ok", "engine": analyzer.engine_name})

@app.errorhandler(RequestEntityTooLarge)
def request_too_large(_error):
    return jsonify({"error": "Upload exceeds the 64 MB request limit."}), 413

@app.post("/api/analyze")
def api_analyze():
    body = request.get_json(silent=True) or {}
    text = str(body.get("text", "")).strip()
    if not text: return jsonify({"error": "Please provide non-empty text."}), 400
    if len(text) > 20000: return jsonify({"error": "Text exceeds 20,000 characters."}), 413
    result = analyzer.analyze(text)
    result["lime_explanation"] = analyzer.explain(text)
    persistence, error = save_analysis_records([{
        "analysis_type": "single", "review_text": text, "result": result,
    }])
    if error: return error
    result["persistence"] = persistence
    return jsonify(result)

@app.post("/api/explain")
def api_explain():
    body = request.get_json(silent=True) or {}
    text = str(body.get("text", "")).strip()
    if not text: return jsonify({"error": "Please provide non-empty text."}), 400
    if len(text) > 20000: return jsonify({"error": "Text exceeds 20,000 characters."}), 413
    return jsonify(analyzer.explain(text))

@app.post("/api/analyze-dataset")
def api_dataset():
    if "file" not in request.files: return jsonify({"error": "Upload a CSV, XLSX, XLS, or JSON file."}), 400
    upload = request.files["file"]
    try:
        result = analyze_dataset(upload, analyzer)
        records = [{
            "analysis_type": "dataset", "source_name": result["filename"],
            "review_text": review["review"], "result": review,
        } for review in result["reviews"]]
        persistence, error = save_analysis_records(records)
        if error: return error
        result["persistence"] = persistence
        return jsonify(result)
    except ValueError as e: return jsonify({"error": str(e)}), 400
    except Exception as e:
        app.logger.exception("Dataset analysis failed")
        return jsonify({"error": f"Could not analyze file: {e}"}), 500

def dashboard_filters():
    filters = {}
    for key in ("start_date", "end_date"):
        value = request.args.get(key, "").strip()
        if value:
            try:
                parsed = date.fromisoformat(value)
            except ValueError as exc:
                raise ValueError(f"{key} must use YYYY-MM-DD format.") from exc
            if parsed.isoformat() != value:
                raise ValueError(f"{key} must use YYYY-MM-DD format.")
            filters[key] = parsed.isoformat()
    if filters.get("start_date") and filters.get("end_date") and filters["start_date"] > filters["end_date"]:
        raise ValueError("start_date must be on or before end_date.")

    sentiment = request.args.get("sentiment", "").strip()
    if sentiment:
        normalized = sentiment.title()
        if normalized not in SENTIMENTS:
            raise ValueError("sentiment must be Positive, Negative, or Neutral.")
        filters["sentiment"] = normalized
    for key, allowed in (("emotion", EMOTION_WORDS), ("aspect", ASPECT_PATTERNS)):
        value = request.args.get(key, "").strip()
        if value:
            normalized = next((name for name in allowed if name.casefold() == value.casefold()), None)
            if normalized is None:
                raise ValueError(f"Unsupported {key} filter.")
            filters[key] = normalized
    return filters

@app.get("/api/dashboard")
def api_dashboard():
    try:
        filters = dashboard_filters()
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        status = storage.status()
        if not status["configured"]:
            return jsonify({**status, "filters": filters})
        return jsonify({**storage.dashboard(filters), "filters": filters})
    except ValueError as exc:
        return jsonify({"configured": False, "error": str(exc)}), 503
    except MySQLConnectorError:
        app.logger.exception("MySQL dashboard query failed")
        return jsonify({"error": "Could not load the MySQL dashboard. Check the connection and database permissions."}), 503

@app.get("/api/history")
def api_history():
    try:
        filters = dashboard_filters()
        limit = int(request.args.get("limit", "50"))
        if not 1 <= limit <= 200:
            raise ValueError("limit must be between 1 and 200.")
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    try:
        status = storage.status()
        if not status["configured"]:
            return jsonify({**status, "records": []}), 503
        return jsonify({"records": storage.list_records(filters, limit)})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 503
    except MySQLConnectorError:
        app.logger.exception("MySQL history retrieval failed")
        return jsonify({"error": "Could not retrieve analysis history from MySQL."}), 503

@app.delete("/api/history/<int:record_id>")
def api_delete_history(record_id):
    try:
        status = storage.status()
        if not status["configured"]:
            return jsonify({**status, "error": status["message"]}), 503
        if not storage.delete_record(record_id):
            return jsonify({"error": "History record not found."}), 404
        return jsonify({"deleted": True, "id": record_id})
    except ValueError as exc:
        return jsonify({"error": str(exc)}), 400
    except MySQLConnectorError:
        app.logger.exception("MySQL history deletion failed")
        return jsonify({"error": "Could not delete the analysis history record."}), 503

@app.get("/api/model-comparison")
def api_model_comparison():
    try:
        report = json.loads(MODEL_COMPARISON_PATH.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return jsonify({
            "ready": False,
            "message": "Run python scripts/evaluate_models.py to generate the model comparison.",
        })
    except (OSError, json.JSONDecodeError):
        app.logger.exception("Could not read the model comparison report")
        return jsonify({"error": "The model comparison report is unreadable. Re-run the evaluation script."}), 500
    if not isinstance(report, dict):
        return jsonify({"error": "The model comparison report has an invalid format."}), 500
    return jsonify({"ready": True, **report})

if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000, debug=False, threaded=True)
