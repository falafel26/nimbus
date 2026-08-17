import os
import logging
from flask import Flask, jsonify
import psycopg2
from psycopg2 import OperationalError

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

app = Flask(__name__)

DB_HOST = os.environ.get("DB_HOST", "postgres-service")
DB_PORT = os.environ.get("DB_PORT", "5432")
DB_NAME = os.environ.get("DB_NAME", "appdb")
DB_USER = os.environ.get("DB_USER", "appuser")
DB_PASSWORD = os.environ.get("DB_PASSWORD", "")


def get_db_connection(timeout=2):
    """Attempt a DB connection. Returns None on failure instead of raising,
    so callers can fail gracefully."""
    try:
        conn = psycopg2.connect(
            host=DB_HOST,
            port=DB_PORT,
            dbname=DB_NAME,
            user=DB_USER,
            password=DB_PASSWORD,
            connect_timeout=timeout,
        )
        return conn
    except OperationalError as e:
        logger.error(f"Database connection failed: {e}")
        return None


@app.route("/")
def index():
    return jsonify({
        "service": "nimbus-app",
        "status": "running"
    })


@app.route("/health")
def health():
    """Liveness: is the process itself alive and able to respond?
    This must NOT depend on the database — a DB outage should not kill the pod."""
    return jsonify({"status": "alive"}), 200


@app.route("/ready")
def ready():
    """Readiness: is the app actually able to serve real traffic?
    This DOES depend on the database being reachable."""
    conn = get_db_connection(timeout=1)
    if conn is None:
        return jsonify({"status": "not ready", "reason": "database unreachable"}), 503
    conn.close()
    return jsonify({"status": "ready"}), 200


@app.route("/api/dbtime")
def db_time():
    """Demonstrates real DB connectivity. Fails gracefully (503, JSON error)
    instead of crashing the process if the DB is down."""
    conn = get_db_connection()
    if conn is None:
        return jsonify({
            "error": "database unavailable",
            "detail": "could not connect to postgres"
        }), 503

    try:
        cur = conn.cursor()
        cur.execute("SELECT NOW();")
        result = cur.fetchone()
        cur.close()
        conn.close()
        return jsonify({"db_time": str(result[0])})
    except Exception as e:
        logger.error(f"Query failed: {e}")
        return jsonify({"error": "query failed", "detail": str(e)}), 500


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8080)
