"""Feladatkezelő – backend API (Flask + PostgreSQL)."""
import os
import socket
import time

import psycopg2
from flask import Flask, jsonify, request

app = Flask(__name__)

DB_HOST = os.environ.get("DB_HOST", "db")
DB_NAME = os.environ.get("DB_NAME", "feladatok")
DB_USER = os.environ.get("DB_USER", "app")
DB_PASSWORD_FILE = os.environ.get("DB_PASSWORD_FILE", "/run/secrets/db_password")


def db_password():
    # A jelszó Docker secretből jön, nincs a kódban / repóban.
    with open(DB_PASSWORD_FILE) as f:
        # ugyanúgy olvassuk, mint a postgres image (csak a sorvégi \n-eket vágjuk le)
        return f.read().rstrip("\n")


def get_conn(retries=5):
    last = None
    for _ in range(retries):
        try:
            conn = psycopg2.connect(host=DB_HOST, dbname=DB_NAME, user=DB_USER,
                                    password=db_password(), connect_timeout=3)
            with conn, conn.cursor() as cur:
                cur.execute("""CREATE TABLE IF NOT EXISTS tasks (
                    id SERIAL PRIMARY KEY,
                    title TEXT NOT NULL,
                    created_at TIMESTAMP NOT NULL DEFAULT NOW())""")
            return conn
        except psycopg2.OperationalError as e:
            last = e
            time.sleep(1)
    raise last


@app.get("/api/health")
def health():
    return {"status": "ok", "container": socket.gethostname()}


@app.get("/api/tasks")
def list_tasks():
    conn = get_conn()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT id, title, created_at FROM tasks ORDER BY id DESC")
            rows = [{"id": r[0], "title": r[1], "created_at": r[2].isoformat(timespec="seconds")}
                    for r in cur.fetchall()]
    finally:
        conn.close()
    return jsonify(tasks=rows, served_by=socket.gethostname())


@app.post("/api/tasks")
def add_task():
    title = ((request.get_json(silent=True) or {}).get("title") or "").strip()
    if not title:
        return {"error": "A cím nem lehet üres"}, 400
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("INSERT INTO tasks (title) VALUES (%s) RETURNING id", (title[:200],))
            new_id = cur.fetchone()[0]
    finally:
        conn.close()
    return {"id": new_id, "title": title, "served_by": socket.gethostname()}, 201


@app.delete("/api/tasks/<int:task_id>")
def delete_task(task_id):
    conn = get_conn()
    try:
        with conn, conn.cursor() as cur:
            cur.execute("DELETE FROM tasks WHERE id = %s", (task_id,))
    finally:
        conn.close()
    return {"deleted": task_id}
