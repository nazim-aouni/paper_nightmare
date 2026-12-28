"""SQLite storage for runs and for every model call."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  id TEXT PRIMARY KEY, created REAL, status TEXT, json TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS calls (
  id INTEGER PRIMARY KEY, run_id TEXT, step TEXT, key TEXT, model TEXT, served_by TEXT,
  prompt TEXT, response TEXT, tokens_in INTEGER, tokens_cached INTEGER, tokens_out INTEGER,
  cost REAL, seconds REAL, created REAL);
CREATE INDEX IF NOT EXISTS calls_key ON calls (run_id, key);
"""


class Store:
    def __init__(self, folder: Path):
        folder.mkdir(parents=True, exist_ok=True)
        self.folder = folder
        self._lock = threading.RLock()
        self._db = sqlite3.connect(folder / "paper_nightmare.db", check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def run_folder(self, run_id: str) -> Path:
        path = self.folder / "runs" / run_id
        path.mkdir(parents=True, exist_ok=True)
        return path

    def save_run(self, run: dict) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO runs VALUES (?,?,?,?) ON CONFLICT(id) DO UPDATE SET status=excluded.status, json=excluded.json",
                (run["id"], run["created"], run["status"], json.dumps(run, ensure_ascii=False)),
            )

    def get_run(self, run_id: str) -> dict | None:
        with self._lock:
            row = self._db.execute("SELECT json FROM runs WHERE id=?", (run_id,)).fetchone()
        return json.loads(row["json"]) if row else None

    def list_runs(self) -> list[dict]:
        with self._lock:
            rows = self._db.execute("SELECT json FROM runs ORDER BY created DESC").fetchall()
        return [json.loads(r["json"]) for r in rows]

    def delete_run(self, run_id: str) -> None:
        with self._lock, self._db:
            self._db.execute("DELETE FROM calls WHERE run_id=?", (run_id,))
            self._db.execute("DELETE FROM runs WHERE id=?", (run_id,))

    def cached_call(self, run_id: str, key: str) -> dict | None:
        with self._lock:
            row = self._db.execute(
                "SELECT * FROM calls WHERE run_id=? AND key=? ORDER BY id DESC LIMIT 1", (run_id, key)
            ).fetchone()
        return dict(row) if row else None

    def save_call(self, run_id: str, step: str, key: str, model: str, prompt: str, reply) -> None:
        with self._lock, self._db:
            self._db.execute(
                "INSERT INTO calls (run_id, step, key, model, served_by, prompt, response, tokens_in, tokens_cached,"
                " tokens_out, cost, seconds, created) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (run_id, step, key, model, reply.served_by, prompt, json.dumps(reply.data, ensure_ascii=False),
                 reply.tokens_in, reply.tokens_cached, reply.tokens_out, reply.cost, reply.seconds, time.time()),
            )

    def calls(self, run_id: str) -> list[dict]:
        with self._lock:
            rows = self._db.execute(
                "SELECT step, model, served_by, tokens_in, tokens_cached, tokens_out, cost, seconds"
                " FROM calls WHERE run_id=? ORDER BY id", (run_id,)
            ).fetchall()
        return [dict(r) for r in rows]

    def model_costs_since(self, since: float) -> dict[str, float]:
        """Recorded model cost since a period boundary, grouped by model id."""
        with self._lock:
            rows = self._db.execute(
                "SELECT model, COALESCE(SUM(cost), 0) AS cost FROM calls WHERE created >= ? GROUP BY model",
                (since,),
            ).fetchall()
        return {row["model"]: float(row["cost"] or 0) for row in rows}
