import os
import sqlite3
import threading
from datetime import date

from .config import settings

_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS ai_shift_run (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shift_code TEXT,
  shift_date TEXT,
  status TEXT,
  summary TEXT,
  kpi_json TEXT,
  started_at TEXT,
  finished_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_ops_work_log (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  shift_run_id INTEGER,
  action TEXT,
  target_type TEXT,
  target_id TEXT,
  detail TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_inspector_run (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  scanned_count INTEGER,
  group_count INTEGER,
  ticket_nos TEXT,
  external_notice TEXT,
  summary TEXT,
  detail_json TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_rnd_ticket (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_no TEXT UNIQUE,
  title TEXT,
  requirement TEXT,
  source TEXT,
  status TEXT,
  plan_text TEXT,
  execution_log TEXT,
  test_result TEXT,
  approval_note TEXT,
  created_at TEXT,
  updated_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_rnd_step (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ticket_no TEXT,
  step TEXT,
  title TEXT,
  model TEXT,
  content TEXT,
  created_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_release (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  version TEXT,
  ticket_no TEXT,
  change_summary TEXT,
  approved_by TEXT,
  deployed_at TEXT
);
CREATE TABLE IF NOT EXISTS ai_daily_spend (
  spend_date TEXT PRIMARY KEY,
  amount REAL
);
"""


def _connect() -> sqlite3.Connection:
    os.makedirs(os.path.dirname(settings.db_path), exist_ok=True)
    conn = sqlite3.connect(settings.db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db() -> None:
    with _lock:
        conn = _connect()
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()


def query_all(sql: str, params: tuple = ()) -> list[dict]:
    with _lock:
        conn = _connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


def query_one(sql: str, params: tuple = ()) -> dict | None:
    rows = query_all(sql, params)
    return rows[0] if rows else None


def execute(sql: str, params: tuple = ()) -> int:
    with _lock:
        conn = _connect()
        try:
            cur = conn.execute(sql, params)
            conn.commit()
            return cur.lastrowid
        finally:
            conn.close()


def add_spend(amount: float) -> float:
    today = date.today().isoformat()
    current = query_one("SELECT amount FROM ai_daily_spend WHERE spend_date = ?", (today,))
    total = round((current["amount"] if current else 0.0) + amount, 4)
    if current:
        execute("UPDATE ai_daily_spend SET amount = ? WHERE spend_date = ?", (total, today))
    else:
        execute("INSERT INTO ai_daily_spend (spend_date, amount) VALUES (?, ?)", (today, total))
    return total


def get_today_spend() -> float:
    row = query_one("SELECT amount FROM ai_daily_spend WHERE spend_date = ?", (date.today().isoformat(),))
    return float(row["amount"]) if row else 0.0
