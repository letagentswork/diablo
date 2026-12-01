"""The team's message bus: agents (and Diablo) talk to each other here.

An agent asks another for something with `post(...)`. On every 2-hour check, `team.deliver_all()` hands
each agent its open messages through the agent's `on_message(msg) -> dict | None`. Whatever it returns
is recorded as the reply (and sent back to the asker as a new message), so work can hop between agents
until it's done. Diablo's orchestrator (diablo/agents/orchestrator.py) sets weekly goals and routes work.

Rules every agent follows:
- Anything public, any money, any first contact with a person still goes through ledger.queue_approval.
- Keep messages small and concrete: subject = the ask, payload = the data.
- A message nobody handles expires after `ttl_days` (default 7) so the bus never clogs.
"""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from . import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    sender      TEXT NOT NULL,            -- agent name, 'diablo' or 'owner'
    recipient   TEXT NOT NULL,            -- agent name, 'diablo', 'owner' or '*' (everyone)
    kind        TEXT NOT NULL DEFAULT 'request',  -- request | reply | handoff | fyi
    subject     TEXT NOT NULL,
    body        TEXT,
    payload     TEXT,
    status      TEXT NOT NULL DEFAULT 'open',     -- open | done | failed | expired
    parent_id   INTEGER,                  -- the message this replies to
    reply       TEXT,                     -- JSON the recipient returned
    attempts    INTEGER DEFAULT 0,
    created_at  TEXT,
    done_at     TEXT
);
CREATE INDEX IF NOT EXISTS messages_inbox ON messages(recipient, status);
CREATE TABLE IF NOT EXISTS goals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    week        TEXT NOT NULL,            -- ISO week, e.g. 2026-W49
    agent       TEXT NOT NULL,
    goal        TEXT NOT NULL,
    metric      TEXT,
    target      REAL,
    current     REAL,
    status      TEXT DEFAULT 'open',      -- open | hit | missed
    created_at  TEXT,
    UNIQUE(week, agent, goal)
);
"""


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def post(sender: str, to: str, subject: str, body: str = "", payload: dict | None = None,
         kind: str = "request", parent_id: int | None = None) -> int:
    with db.connect() as conn:
        ensure_tables(conn)
        cur = conn.execute(
            "INSERT INTO messages (sender, recipient, kind, subject, body, payload, parent_id, created_at)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (sender, to, kind, subject, body, json.dumps(payload or {}), parent_id, db.now()))
        return cur.lastrowid


def inbox(agent: str, limit: int = 10) -> list[dict]:
    """Open messages for `agent` (including broadcasts it hasn't answered), oldest first."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute(
            "SELECT * FROM messages WHERE status='open' AND (recipient=? OR recipient='*') AND sender!=?"
            " ORDER BY id LIMIT ?", (agent, agent, limit)).fetchall()
    out = []
    for r in rows:
        m = dict(r)
        m["payload"] = json.loads(m["payload"] or "{}")
        out.append(m)
    return out


def finish(msg_id: int, by: str, result: dict | None, ok: bool = True) -> None:
    """Record the recipient's answer and, for requests, send it back to the asker as a reply."""
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT * FROM messages WHERE id=?", (msg_id,)).fetchone()
        if not row:
            return
        if row["recipient"] == "*":  # a broadcast stays open for the others; remember who answered
            seen = json.loads(row["reply"] or "{}")
            seen[by] = result
            conn.execute("UPDATE messages SET reply=? WHERE id=?", (json.dumps(seen), msg_id))
        else:
            conn.execute("UPDATE messages SET status=?, reply=?, done_at=?, attempts=attempts+1 WHERE id=?",
                         ("done" if ok else "failed", json.dumps(result or {}), db.now(), msg_id))
    if row["kind"] == "request" and result and row["sender"] not in (by,):
        post(by, row["sender"], f"Re: {row['subject']}", str(result.get("text", ""))[:2000],
             result, kind="reply", parent_id=msg_id)


def answered_by(msg: dict, agent: str) -> bool:
    return msg["recipient"] == "*" and agent in json.loads(msg.get("reply") or "{}")


def expire(ttl_days: int = 7) -> int:
    cutoff = (datetime.now(timezone.utc) - timedelta(days=ttl_days)).isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        cur = conn.execute("UPDATE messages SET status='expired' WHERE status='open' AND created_at < ?", (cutoff,))
        return cur.rowcount


def thread(msg_id: int) -> list[dict]:
    """A message and every reply under it, for the HQ office page and debugging."""
    with db.connect() as conn:
        ensure_tables(conn)
        out, todo = [], [msg_id]
        while todo:
            mid = todo.pop()
            r = conn.execute("SELECT * FROM messages WHERE id=?", (mid,)).fetchone()
            if r:
                out.append(dict(r))
                todo += [x["id"] for x in conn.execute("SELECT id FROM messages WHERE parent_id=?", (mid,))]
    return sorted(out, key=lambda m: m["id"])


def recent(limit: int = 50) -> list[dict]:
    with db.connect() as conn:
        ensure_tables(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM messages ORDER BY id DESC LIMIT ?", (limit,))]


# ---------------------------------------------------------------- weekly goals

def set_goal(week: str, agent: str, goal: str, metric: str = "", target: float | None = None) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("INSERT OR IGNORE INTO goals (week, agent, goal, metric, target, created_at) VALUES (?,?,?,?,?,?)",
                     (week, agent, goal, metric, target, db.now()))


def goals_for(agent: str, week: str) -> list[dict]:
    with db.connect() as conn:
        ensure_tables(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM goals WHERE agent=? AND week=?", (agent, week))]


def update_goal(goal_id: int, current: float | None = None, status: str | None = None) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        if current is not None:
            conn.execute("UPDATE goals SET current=? WHERE id=?", (current, goal_id))
        if status:
            conn.execute("UPDATE goals SET status=? WHERE id=?", (status, goal_id))
