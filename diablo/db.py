"""SQLite storage: competitor reels, hook bank, content map, reels and lessons."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .config import DATA_DIR

DB_PATH = DATA_DIR / "diablo.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS competitor_posts (
    media_id      TEXT PRIMARY KEY,
    username      TEXT NOT NULL,
    permalink     TEXT,
    caption       TEXT,
    media_type    TEXT,
    product_type  TEXT,
    media_url     TEXT,
    posted_at     TEXT,
    views         INTEGER,
    likes         INTEGER,
    comments      INTEGER,
    account_median REAL,
    multiplier    REAL,
    is_outlier    INTEGER DEFAULT 0,
    hook_done     INTEGER DEFAULT 0,
    fetched_at    TEXT
);

CREATE TABLE IF NOT EXISTS hooks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    media_id      TEXT,
    username      TEXT,
    hook_text     TEXT NOT NULL,
    hook_type     TEXT,
    template      TEXT,
    multiplier    REAL,
    views         INTEGER,
    source        TEXT,          -- transcript | caption
    used_count    INTEGER DEFAULT 0,
    created_at    TEXT
);

CREATE TABLE IF NOT EXISTS content_map (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    topic         TEXT NOT NULL,
    summary       TEXT,
    source        TEXT,          -- competitor:@handle | lesson | manual | remake
    source_media  TEXT,
    score         REAL DEFAULT 0,
    status        TEXT DEFAULT 'idea',   -- idea | planned | made | posted | skipped
    created_at    TEXT,
    updated_at    TEXT
);

CREATE TABLE IF NOT EXISTS reels (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    topic_id      INTEGER,
    hook_id       INTEGER,
    keyword       TEXT,
    status        TEXT DEFAULT 'planned', -- planned | scripted | needs_review | rendered | approved | posted | rejected
    plan_json     TEXT,
    script_json   TEXT,
    factcheck_json TEXT,
    guide_path    TEXT,
    video_path    TEXT,
    ig_media_id   TEXT,
    yt_video_id   TEXT,
    posted_at     TEXT,
    created_at    TEXT,
    updated_at    TEXT
);

CREATE TABLE IF NOT EXISTS kv (
    key           TEXT PRIMARY KEY,
    value         TEXT
);

CREATE TABLE IF NOT EXISTS lessons (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    lesson        TEXT NOT NULL,
    reel_id       INTEGER,
    created_at    TEXT
);
"""


# Columns added after the first release: added in place on existing databases.
MIGRATIONS = {
    "reels": {
        "parent_id": "INTEGER",
        "variant_hook": "TEXT",
        "variant_angle": "TEXT",
        "trial_strategy": "TEXT",
        "insights_json": "TEXT",
        "trial_score": "REAL",
        "is_winner": "INTEGER DEFAULT 0",
        "production_json": "TEXT",
        "telegram_file_id": "TEXT",
    }
}


def _migrate(conn) -> None:
    for table, cols in MIGRATIONS.items():
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        for col, kind in cols.items():
            if col not in have:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {kind}")


def now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@contextmanager
def connect(path: Path | None = None):
    path = path or DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        conn.executescript(SCHEMA)
        _migrate(conn)
        yield conn
        conn.commit()
    finally:
        conn.close()


def kv_get(conn, key: str, default: str | None = None) -> str | None:
    row = conn.execute("SELECT value FROM kv WHERE key=?", (key,)).fetchone()
    return row[0] if row else default


def kv_set(conn, key: str, value: str) -> None:
    conn.execute("INSERT INTO kv (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def to_json(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2)
