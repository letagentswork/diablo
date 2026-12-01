"""Shared ledger every business agent writes to. Senna reads it.

Tables
- revenue:   one row per money event (sale, refund, affiliate commission, sponsor payment, payout).
- leads:     Offdefault / collab / buyer leads with a pipeline stage.
- approvals: anything that needs the owner's tap, collected into one daily digest
             ("Approve all / Review each"). Agents queue items here instead of messaging Telegram directly.
"""
from __future__ import annotations

import json
from typing import Any

from .. import db

SCHEMA = """
CREATE TABLE IF NOT EXISTS revenue (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agent       TEXT NOT NULL,          -- ultima | carrera | testarossa | miura | ...
    source      TEXT NOT NULL,          -- gumroad | lemonsqueezy | payhip | topmate | affiliate:<tool> | sponsor:<brand> | offdefault
    kind        TEXT NOT NULL,          -- sale | refund | commission | sponsorship | service | payout
    amount      REAL NOT NULL,          -- in `currency`, negative for refunds/payouts
    currency    TEXT NOT NULL DEFAULT 'USD',
    reel_id     INTEGER,                -- reel that brought it, if known
    ref         TEXT,                   -- external id (order id ...) - unique per source
    note        TEXT,
    at          TEXT NOT NULL,
    UNIQUE(source, ref)
);
CREATE TABLE IF NOT EXISTS leads (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agent       TEXT NOT NULL,          -- testarossa | carrera
    kind        TEXT NOT NULL,          -- offdefault | collab | affiliate | buyer
    name        TEXT,
    contact     TEXT,                   -- email / handle / url (never a password)
    company     TEXT,
    detail      TEXT,
    score       INTEGER,                -- 1-10
    stage       TEXT NOT NULL DEFAULT 'new',  -- new | contacted | call | proposal | won | lost
    value       REAL,                   -- expected deal value
    currency    TEXT DEFAULT 'USD',
    reel_id     INTEGER,
    ref         TEXT,                   -- external id (form response id ...)
    created_at  TEXT,
    updated_at  TEXT,
    UNIQUE(agent, ref)
);
CREATE TABLE IF NOT EXISTS approvals (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    agent       TEXT NOT NULL,
    action      TEXT NOT NULL,          -- what to run on approve, e.g. 'carrera.send_pitch'
    title       TEXT NOT NULL,          -- one line shown in the digest
    detail      TEXT,                   -- longer preview shown on "Review each"
    payload     TEXT,                   -- JSON passed to the action
    status      TEXT NOT NULL DEFAULT 'pending',  -- pending | approved | rejected | done | failed
    created_at  TEXT,
    decided_at  TEXT
);
"""

_ACTIONS: dict[str, Any] = {}


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def record_revenue(agent: str, source: str, kind: str, amount: float, currency: str = "USD",
                   ref: str | None = None, reel_id: int | None = None, note: str | None = None,
                   at: str | None = None) -> bool:
    """Add a money event. Returns False if (source, ref) was already recorded."""
    with db.connect() as conn:
        ensure_tables(conn)
        cur = conn.execute(
            "INSERT OR IGNORE INTO revenue (agent, source, kind, amount, currency, reel_id, ref, note, at)"
            " VALUES (?,?,?,?,?,?,?,?,?)",
            (agent, source, kind, float(amount), currency.upper(), reel_id, ref, note, at or db.now()))
        return cur.rowcount > 0


def upsert_lead(agent: str, kind: str, ref: str, **fields) -> int:
    """Create or update a lead keyed by (agent, ref). Returns the lead id."""
    allowed = {"name", "contact", "company", "detail", "score", "stage", "value", "currency", "reel_id"}
    data = {k: v for k, v in fields.items() if k in allowed}
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT id FROM leads WHERE agent=? AND ref=?", (agent, ref)).fetchone()
        if row:
            if data:
                sets = ", ".join(f"{k}=?" for k in data)
                conn.execute(f"UPDATE leads SET {sets}, updated_at=? WHERE id=?", (*data.values(), db.now(), row["id"]))
            return row["id"]
        cols = ["agent", "kind", "ref", "created_at", "updated_at", *data]
        vals = [agent, kind, ref, db.now(), db.now(), *data.values()]
        cur = conn.execute(f"INSERT INTO leads ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", vals)
        return cur.lastrowid


def queue_approval(agent: str, action: str, title: str, detail: str = "", payload: dict | None = None) -> int:
    """Ask the owner. The item shows up in the daily digest; on approve Diablo runs `action(payload)`."""
    with db.connect() as conn:
        ensure_tables(conn)
        cur = conn.execute(
            "INSERT INTO approvals (agent, action, title, detail, payload, created_at) VALUES (?,?,?,?,?,?)",
            (agent, action, title, detail, json.dumps(payload or {}), db.now()))
        return cur.lastrowid


def pending_approvals() -> list[dict]:
    with db.connect() as conn:
        ensure_tables(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM approvals WHERE status='pending' ORDER BY id")]


def register_action(name: str):
    """Decorator: agents register the function Diablo runs when an approval with this action is approved."""
    def wrap(fn):
        _ACTIONS[name] = fn
        return fn
    return wrap


def decide(approval_id: int, approve: bool) -> str:
    """Approve (runs the registered action) or reject one queued item. Returns the new status."""
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT * FROM approvals WHERE id=?", (approval_id,)).fetchone()
        if not row or row["status"] != "pending":
            return row["status"] if row else "missing"
        if not approve:
            conn.execute("UPDATE approvals SET status='rejected', decided_at=? WHERE id=?", (db.now(), approval_id))
            return "rejected"
        conn.execute("UPDATE approvals SET status='approved', decided_at=? WHERE id=?", (db.now(), approval_id))
    fn = _ACTIONS.get(row["action"])
    status = "done"
    try:
        if fn is None:
            raise KeyError(f"no action registered for {row['action']}")
        fn(json.loads(row["payload"] or "{}"))
    except Exception as e:  # noqa: BLE001 - record and carry on
        status = "failed"
        with db.connect() as conn:
            conn.execute("UPDATE approvals SET detail=COALESCE(detail,'') || ? WHERE id=?", (f"\n[error] {e}", approval_id))
    with db.connect() as conn:
        conn.execute("UPDATE approvals SET status=? WHERE id=?", (status, approval_id))
    return status
