"""Notes API - a small Flask service built for the ESOF401 deployment project."""
import json
import logging
import os
import sys
import threading
import time
from datetime import datetime, timezone

from flask import Flask, Response, g, jsonify, request
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest
from werkzeug.exceptions import HTTPException

STUDENT_ID = os.getenv("STUDENT_ID", "20222022755")
LOG_FILE = os.getenv("LOG_FILE", "")
SLOW_SECONDS = float(os.getenv("SLOW_SECONDS", "2"))

REQUESTS = Counter(
    "http_requests_total", "Total HTTP requests", ["method", "endpoint", "status"]
)
LATENCY = Histogram(
    "http_request_duration_seconds",
    "HTTP request latency in seconds",
    ["method", "endpoint"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1, 2.5, 5, 10),
)
NOTES_GAUGE = Gauge("notes_total", "Number of notes currently stored")


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "timestamp": datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "message": record.getMessage(),
            "student_id": STUDENT_ID,
        }
        payload.update(getattr(record, "fields", {}))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload)


def configure_logging():
    logger = logging.getLogger("notes")
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    logger.propagate = False
    formatter = JsonFormatter()
    handlers = [logging.StreamHandler(sys.stdout)]
    if LOG_FILE:
        os.makedirs(os.path.dirname(LOG_FILE), exist_ok=True)
        handlers.append(logging.FileHandler(LOG_FILE))
    for handler in handlers:
        handler.setFormatter(formatter)
        logger.addHandler(handler)
    return logger


def log(logger, level, message, **fields):
    logger.log(level, message, extra={"fields": fields})


def create_app():
    app = Flask(__name__)
    logger = configure_logging()
    started_at = time.time()
    notes = {}
    lock = threading.Lock()
    counter = {"next_id": 1}

    @app.before_request
    def _start_timer():
        g.start = time.perf_counter()

    @app.after_request
    def _record(response):
        if request.path == "/metrics":
            return response
        duration = time.perf_counter() - g.get("start", time.perf_counter())
        endpoint = request.url_rule.rule if request.url_rule else "unmatched"
        REQUESTS.labels(request.method, endpoint, str(response.status_code)).inc()
        LATENCY.labels(request.method, endpoint).observe(duration)
        if request.path == "/health":
            return response
        status = response.status_code
        level = logging.ERROR if status >= 500 else logging.WARNING if status >= 400 else logging.INFO
        log(logger, level, "request completed", method=request.method,
            path=request.path, status=status, duration_ms=round(duration * 1000, 2))
        return response

    @app.errorhandler(Exception)
    def _handle_error(exc):
        if isinstance(exc, HTTPException):
            return jsonify(error=exc.name, detail=exc.description), exc.code
        logger.exception("unhandled exception", extra={"fields": {"path": request.path}})
        return jsonify(error="Internal Server Error"), 500

    @app.get("/health")
    def health():
        return jsonify(status="ok", student_id=STUDENT_ID, notes=len(notes),
                       uptime_seconds=round(time.time() - started_at, 1))

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

    @app.get("/notes")
    def list_notes():
        return jsonify(list(notes.values()))

    @app.post("/notes")
    def create_note():
        data = request.get_json(silent=True) or {}
        title = str(data.get("title", "")).strip()
        if not title:
            log(logger, logging.WARNING, "note rejected: title is required")
            return jsonify(error="title is required"), 400
        with lock:
            note_id = counter["next_id"]
            counter["next_id"] += 1
            note = {
                "id": note_id,
                "title": title,
                "content": str(data.get("content", "")),
                "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            }
            notes[note_id] = note
            NOTES_GAUGE.set(len(notes))
        log(logger, logging.INFO, "note created", note_id=note_id, title=title)
        return jsonify(note), 201

    @app.get("/notes/<int:note_id>")
    def get_note(note_id):
        note = notes.get(note_id)
        if note is None:
            log(logger, logging.WARNING, "note not found", note_id=note_id)
            return jsonify(error="note not found"), 404
        return jsonify(note)

    @app.delete("/notes/<int:note_id>")
    def delete_note(note_id):
        with lock:
            note = notes.pop(note_id, None)
            NOTES_GAUGE.set(len(notes))
        if note is None:
            log(logger, logging.WARNING, "delete failed: note not found", note_id=note_id)
            return jsonify(error="note not found"), 404
        log(logger, logging.INFO, "note deleted", note_id=note_id)
        return "", 204

    @app.get("/demo/<kind>")
    def demo(kind):
        if kind == "slow":
            log(logger, logging.WARNING, "slow operation started", seconds=SLOW_SECONDS)
            time.sleep(SLOW_SECONDS)
            return jsonify(status="slow request finished", seconds=SLOW_SECONDS)
        if kind == "error":
            raise RuntimeError("simulated failure for the demo")
        return jsonify(error="unknown demo kind"), 404

    log(logger, logging.INFO, "application started")
    return app


app = create_app()
