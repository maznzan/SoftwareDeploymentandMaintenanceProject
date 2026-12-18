"""Notes Web App - ESOF401 Final Project
Student: Muzun Abdulrahim (20222022755)
"""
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

STUDENT_NAME = os.getenv("STUDENT_NAME", "Muzun Abdulrahim")
STUDENT_ID = os.getenv("STUDENT_ID", "20222022755")
LOG_FILE = os.getenv("LOG_FILE", "")
SLOW_SECONDS = float(os.getenv("SLOW_SECONDS", "2"))

REQUESTS = Counter("http_requests_total", "Total HTTP requests", ["method", "endpoint", "status"])
LATENCY = Histogram(
    "http_request_duration_seconds", "HTTP request latency", ["method", "endpoint"],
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
        log(logger, level, "request completed", method=request.method, path=request.path,
            status=status, duration_ms=round(duration * 1000, 2))
        return response

    @app.errorhandler(Exception)
    def _handle_error(exc):
        if isinstance(exc, HTTPException):
            return jsonify(error=exc.name, detail=exc.description), exc.code
        logger.exception("unhandled exception", extra={"fields": {"path": request.path}})
        return jsonify(error="Internal Server Error"), 500

    @app.get("/")
    def home():
        note_items = "".join(
            f"<div style='display:flex;justify-content:space-between;align-items:center;padding:12px;border-bottom:1px solid #eee;'>"
            f"<div><b>{n['title']}</b><br><small style='color:#666'>{n['content']}</small></div>"
            f"<button onclick=\"fetch('/notes/{n['id']}',{{method:'DELETE'}}).then(()=>location.reload())\" "
            f"style='background:#e74c3c;color:white;border:none;padding:6px 10px;border-radius:6px;cursor:pointer;'>Delete</button>"
            f"</div>"
            for n in notes.values()
        ) or "<p style='color:#999;text-align:center;'>No notes yet. Add one above!</p>"

        return f"""
        <!DOCTYPE html>
        <html>
        <head>
          <title>Moonquill | {STUDENT_NAME}</title>
          <meta name="viewport" content="width=device-width, initial-scale=1">
          <style>
            body {{ font-family:'Georgia',serif; background:#f6f3ed; margin:0; padding:40px 15px; color:#3c352c; }}
            .container {{ max-width:750px; margin:auto; }}
            .top {{ display:flex; justify-content:space-between; align-items:center; border-bottom:1px solid #d6cfc2; padding-bottom:15px; }}
            .top h1 {{ margin:0; font-size:24px; }}
            .top p {{ margin:0; font-size:13px; color:#7a7263; }}
            .hero {{ padding:50px 0 30px; }}
            .hero small {{ letter-spacing:3px; color:#8a8272; }}
            .hero h2 {{ font-size:52px; line-height:1.1; margin:15px 0; font-weight:400; }}
            .hero p {{ color:#6b6355; max-width:450px; }}
            .card {{ background:#fffdf9; border:1px solid #e3dccf; border-radius:10px; padding:20px; }}
            input, textarea {{ width:100%; padding:10px; border:none; border-bottom:1px solid #e3dccf; background:transparent; font-family:inherit; font-size:15px; margin-bottom:10px; }}
            button.add {{ background:#3c352c; color:#fff; border:none; padding:12px 25px; border-radius:6px; cursor:pointer; }}
          </style>
        </head>
        <body>
          <div class="container">
            <div class="top">
              <h1>🌙 Moonquill</h1>
              <p>{STUDENT_NAME} · {STUDENT_ID}</p>
            </div>
            <div class="hero">
              <small>YOUR SPACE, YOUR THOUGHTS</small>
              <h2>A little room<br>for big ideas.</h2>
              <p>Keep the important things close. Capture a thought, come back to it whenever you need.</p>
            </div>
            <div class="card">
              <form method="POST" action="/notes">
                <input name="title" placeholder="Give your note a title..." required>
                <textarea name="content" placeholder="What's on your mind?" rows="3"></textarea>
                <button class="add" type="submit">Save note</button>
              </form>
              <div style="margin-top:20px;">{note_items}</div>
            </div>
          </div>
        </body>
        </html>
        """

    @app.get("/health")
    def health():
        return jsonify(
            status="ok", service="notes-app", student_name=STUDENT_NAME,
            student_id=STUDENT_ID, notes=len(notes),
            uptime_seconds=round(time.time() - started_at, 1),
        )

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), mimetype=CONTENT_TYPE_LATEST)

    @app.get("/notes")
    def list_notes():
        return jsonify(list(notes.values()))

    @app.post("/notes")
    def create_note():
        data = request.get_json(silent=True) or request.form.to_dict() or {}
        title = str(data.get("title", "")).strip()
        if not title:
            log(logger, logging.WARNING, "note rejected: title is required")
            return jsonify(error="title is required"), 400
        with lock:
            note_id = counter["next_id"]
            counter["next_id"] += 1
            note = {
                "id": note_id, "title": title, "content": str(data.get("content", "")),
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

    log(logger, logging.INFO, "application started", student_id=STUDENT_ID)
    return app


app = create_app()
