import os
import logging
import threading
import psycopg2
from flask import Flask, request, redirect, render_template_string

logging.basicConfig(level=os.getenv("LOG_LEVEL", "info").upper())
log = logging.getLogger("notes")

app = Flask(__name__)
TITLE = os.getenv("APP_TITLE", "Notes")
_init_lock = threading.Lock()
_initialized = False

def db():
    """Open a DB connection using settings from env vars only."""
    return psycopg2.connect(
        host=os.environ["DB_HOST"],
        dbname=os.environ["DB_NAME"],
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        connect_timeout=3,
    )

def ensure_table():
    """Create the table on first successful DB access (retries later)."""
    global _initialized
    if _initialized:
        return
    with _init_lock:
        if _initialized:
            return
        conn = db()
        try:
            with conn, conn.cursor() as cur:
                cur.execute(
                    "CREATE TABLE IF NOT EXISTS notes ("
                    "id serial PRIMARY KEY, "
                    "text text NOT NULL, "
                    "created_at timestamptz DEFAULT now())"
                )
        finally:
            conn.close()
        _initialized = True
        log.info("table ready")

PAGE = """<!doctype html>
<title>{{ title }}</title>
<h1>{{ title }}</h1>
<p>Served by pod: <b>{{ pod }}</b> | Version: <b>1.1.0</b></p>
<form method="post" action="/add">
  <input name="text" required maxlength="200" placeholder="Write a note">
  <button>Add</button>
</form>
<ul>{% for n in notes %}<li>{{ n[0] }}</li>{% endfor %}</ul>
"""

@app.get("/")
def index():
    ensure_table()
    conn = db()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("SELECT text FROM notes ORDER BY id DESC LIMIT 100")
            rows = cur.fetchall()
    finally:
        conn.close()
    return render_template_string(
        PAGE, title=TITLE, notes=rows, pod=os.getenv("HOSTNAME", "local")
    )

@app.post("/add")
def add():
    ensure_table()
    conn = db()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("INSERT INTO notes (text) VALUES (%s)", (request.form["text"],))
    finally:
        conn.close()
    log.info("note added")
    return redirect("/")

@app.get("/healthz")
def healthz():
    # Liveness: process is up. Does not touch the DB.
    return "ok", 200

@app.get("/readyz")
def readyz():
    # Readiness: the app can reach the database.
    try:
        db().close()
        return "ready", 200
    except Exception as e:
        log.warning("readiness failed: %s", e)
        return "db unavailable", 503
