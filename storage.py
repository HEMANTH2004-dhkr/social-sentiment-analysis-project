import json
import os
from decimal import Decimal
from uuid import uuid4

import mysql.connector


class MySQLStorage:
    def _settings(self):
        names = {
            "host": "MYSQL_HOST",
            "user": "MYSQL_USER",
            "database": "MYSQL_DATABASE",
        }
        values = {key: os.environ.get(env_name, "").strip() for key, env_name in names.items()}
        configured_values = [
            os.environ.get(env_name, "").strip()
            for env_name in (*names.values(), "MYSQL_PASSWORD", "MYSQL_PORT")
        ]
        if not any(configured_values):
            return None

        missing = [names[key] for key, value in values.items() if not value]
        if missing:
            raise ValueError("Incomplete MySQL configuration. Set " + ", ".join(missing) + ".")

        try:
            port = int(os.environ.get("MYSQL_PORT", "3306"))
        except ValueError as exc:
            raise ValueError("MYSQL_PORT must be a valid port number.") from exc
        if not 1 <= port <= 65535:
            raise ValueError("MYSQL_PORT must be between 1 and 65535.")

        values["port"] = port
        values["password"] = os.environ.get("MYSQL_PASSWORD", "")
        return values

    def status(self):
        settings = self._settings()
        if settings is None:
            return {"configured": False, "message": "MySQL is not configured; analyses will not be saved."}
        return {"configured": True, "message": "MySQL persistence is configured."}

    def _connect(self):
        settings = self._settings()
        if settings is None:
            raise ValueError("MySQL is not configured.")
        return mysql.connector.connect(**settings)

    @staticmethod
    def _ensure_schema(cursor):
        cursor.execute(
            """
            CREATE TABLE IF NOT EXISTS sentiment_analyses (
                id BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
                batch_id CHAR(36) NOT NULL,
                analysis_type VARCHAR(16) NOT NULL,
                source_name VARCHAR(255) NULL,
                review_text MEDIUMTEXT NOT NULL,
                sentiment VARCHAR(16) NOT NULL,
                compound_score DECIMAL(6,4) NOT NULL,
                analysis_payload JSON NOT NULL,
                created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                INDEX idx_sentiment_created (created_at, sentiment),
                INDEX idx_sentiment_batch (batch_id)
            ) CHARACTER SET utf8mb4
            """
        )

    def save_records(self, records):
        settings = self._settings()
        if settings is None:
            return {"configured": False, "saved_records": 0}
        if not records:
            return {"configured": True, "saved_records": 0}

        batch_id = str(uuid4())
        values = []
        for record in records:
            result = record["result"]
            payload = {key: value for key, value in result.items() if key not in {"text", "review"}}
            values.append((
                batch_id,
                record["analysis_type"],
                record.get("source_name"),
                record["review_text"],
                result["sentiment"],
                result["compound_score"],
                json.dumps(payload, ensure_ascii=False),
            ))

        connection = self._connect()
        try:
            cursor = connection.cursor()
            try:
                self._ensure_schema(cursor)
                statement = """
                    INSERT INTO sentiment_analyses
                    (batch_id, analysis_type, source_name, review_text, sentiment, compound_score, analysis_payload)
                    VALUES (%s, %s, %s, %s, %s, %s, %s)
                """
                for start in range(0, len(values), 500):
                    cursor.executemany(statement, values[start:start + 500])
                connection.commit()
            finally:
                cursor.close()
        finally:
            connection.close()
        return {"configured": True, "saved_records": len(values), "batch_id": batch_id}

    @staticmethod
    def _where_clause(filters):
        clauses = []
        params = []
        if filters.get("start_date"):
            clauses.append("sentiment_analyses.created_at >= %s")
            params.append(filters["start_date"])
        if filters.get("end_date"):
            clauses.append("sentiment_analyses.created_at < DATE_ADD(%s, INTERVAL 1 DAY)")
            params.append(filters["end_date"])
        if filters.get("sentiment"):
            clauses.append("sentiment_analyses.sentiment = %s")
            params.append(filters["sentiment"])
        if filters.get("emotion"):
            clauses.append(
                "JSON_SEARCH(sentiment_analyses.analysis_payload, 'one', %s, NULL, '$.emotions[*].emotion') IS NOT NULL"
            )
            params.append(filters["emotion"])
        if filters.get("aspect"):
            clauses.append(
                "JSON_SEARCH(sentiment_analyses.analysis_payload, 'one', %s, NULL, '$.aspects[*].aspect') IS NOT NULL"
            )
            params.append(filters["aspect"])
        if filters.get("batch_id"):
            clauses.append("sentiment_analyses.batch_id = %s")
            params.append(filters["batch_id"])
        return (" WHERE " + " AND ".join(clauses) if clauses else ""), params

    def list_records(self, filters=None, limit=50):
        if not 1 <= limit <= 200:
            raise ValueError("History limit must be between 1 and 200.")
        filters = filters or {}
        where, params = self._where_clause(filters)
        connection = self._connect()
        try:
            cursor = connection.cursor(dictionary=True)
            try:
                self._ensure_schema(cursor)
                cursor.execute(
                    """
                    SELECT id, batch_id, created_at, analysis_type, source_name, review_text,
                           sentiment, compound_score, analysis_payload
                    FROM sentiment_analyses
                    """
                    + where
                    + " ORDER BY created_at DESC, id DESC LIMIT %s",
                    [*params, limit],
                )
                records = cursor.fetchall()
            finally:
                cursor.close()
        finally:
            connection.close()

        for record in records:
            payload = record["analysis_payload"]
            if isinstance(payload, str):
                record["analysis_payload"] = json.loads(payload)
            if isinstance(record.get("compound_score"), Decimal):
                record["compound_score"] = float(record["compound_score"])
        return records

    def delete_record(self, record_id):
        if record_id < 1:
            raise ValueError("History record ID must be positive.")
        connection = self._connect()
        try:
            cursor = connection.cursor()
            try:
                self._ensure_schema(cursor)
                cursor.execute("DELETE FROM sentiment_analyses WHERE id = %s", (record_id,))
                deleted = cursor.rowcount > 0
                connection.commit()
            finally:
                cursor.close()
        finally:
            connection.close()
        return deleted

    def dashboard(self, filters=None):
        filters = filters or {}
        where, params = self._where_clause(filters)
        trend_where, trend_params = where, list(params)
        if not filters.get("start_date") and not filters.get("end_date"):
            trend_where += (" AND " if trend_where else " WHERE ")
            trend_where += "created_at >= CURRENT_TIMESTAMP - INTERVAL 30 DAY"

        connection = self._connect()
        try:
            cursor = connection.cursor(dictionary=True)
            try:
                self._ensure_schema(cursor)
                cursor.execute(
                    """
                    SELECT DATE_FORMAT(created_at, '%Y-%m-%d') AS day, sentiment, COUNT(*) AS count
                    FROM sentiment_analyses
                    """
                    + trend_where
                    + """
                    GROUP BY DATE(created_at), sentiment
                    ORDER BY DATE(created_at), sentiment
                    """,
                    trend_params,
                )
                trend = cursor.fetchall()
                cursor.execute(
                    "SELECT sentiment, COUNT(*) AS count FROM sentiment_analyses"
                    + where + " GROUP BY sentiment",
                    params,
                )
                totals = cursor.fetchall()
                cursor.execute(
                    """
                    SELECT batch_id, MAX(created_at) AS created_at, MAX(analysis_type) AS analysis_type,
                           MAX(source_name) AS source_name, COUNT(*) AS records
                    FROM sentiment_analyses
                    """
                    + where
                    + """
                    GROUP BY batch_id
                    ORDER BY MAX(created_at) DESC
                    LIMIT 10
                    """,
                    params,
                )
                recent = cursor.fetchall()
                cursor.execute(
                    """
                    SELECT aspect_data.aspect, COUNT(*) AS count,
                           SUM(aspect_data.sentiment = 'Positive') AS positive,
                           SUM(aspect_data.sentiment = 'Negative') AS negative,
                           SUM(aspect_data.sentiment = 'Neutral') AS neutral
                    FROM sentiment_analyses
                    JOIN JSON_TABLE(analysis_payload, '$.aspects[*]'
                        COLUMNS(aspect VARCHAR(100) PATH '$.aspect',
                                sentiment VARCHAR(16) PATH '$.sentiment')) AS aspect_data
                    """
                    + where
                    + " GROUP BY aspect_data.aspect ORDER BY count DESC",
                    params,
                )
                aspects = cursor.fetchall()
                cursor.execute(
                    """
                    SELECT emotion_data.emotion, COUNT(*) AS count
                    FROM sentiment_analyses
                    JOIN JSON_TABLE(analysis_payload, '$.emotions[*]'
                        COLUMNS(emotion VARCHAR(50) PATH '$.emotion')) AS emotion_data
                    """
                    + where
                    + " GROUP BY emotion_data.emotion ORDER BY count DESC",
                    params,
                )
                emotions = cursor.fetchall()
            finally:
                cursor.close()
        finally:
            connection.close()

        total_count = sum(row["count"] for row in totals)
        counts = {sentiment: 0 for sentiment in ("Positive", "Negative", "Neutral")}
        counts.update({row["sentiment"]: row["count"] for row in totals})
        return {
            "configured": True,
            "total_reviews": total_count,
            "summary": {
                sentiment: {
                    "count": counts[sentiment],
                    "percentage": round(counts[sentiment] * 100 / total_count, 2) if total_count else 0,
                }
                for sentiment in counts
            },
            "trend": trend,
            "aspect_summary": aspects,
            "emotion_summary": [
                {
                    "emotion": row["emotion"],
                    "count": row["count"],
                    "percentage": round(row["count"] * 100 / total_count, 2) if total_count else 0,
                }
                for row in emotions
            ],
            "recent": recent,
        }
