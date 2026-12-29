"""Once a week Diablo's memory is slimmed (owner's list no. 49): finished working papers go, everything that matters stays.

Only what is NAMED here is ever deleted. Never touched: leads (agency_lead, room_lead, leadlist, li:*), opt-outs and
bounces (cm:stop, cm:dom, cm:pr), sent records (cm:sent, cm:seen, client_room_sent), money tables, reels that exist,
approvals, testimonials, notes and anything else he wrote, and the markers that stop a second post or a second contact
(chiron:queued, elsewhere, post_tries, orch.pushed, board_sent).

Two runs saving at once: dbmerge applies a run's deletes to the other run's file, and a delete wins over a change made
meanwhile. So only finished rows that nobody updates any more are on the list; a row that does come back goes next week.

VACUUM: it renumbers hidden rowids, which matters only for tables without a primary key (dbmerge matches those by
rowid). All of Diablo's tables have one today; shrink() checks that every time and leaves the file alone if not."""
from __future__ import annotations

import json
import logging
import re
import sqlite3
from datetime import datetime, timedelta, timezone

from . import db

log = logging.getLogger("diablo.slim")

# kv rows with their day in the key: prefix -> days to keep. Counters and "done today" flags.
DATED = {"cm:find:": 14, "cm:hot:": 14, "cm:card:": 14, "cm:week:": 14, "cm:authfail:": 14, "co_props:": 14,
         "daily_done:": 30, "claude_runs:": 30, "tts_spent:": 30, "team_llm_calls:": 30, "qc_stats:": 30, "llm_calls_": 30,
         "orch.sent.": 30, "orch.llm.": 30, "orch.reels.": 30, "ceo_report:": 14,
         "li:invday:": 30, "li:prosp:": 30, "li:acc:": 30, "li:week:": 30, "li:plan_started:": 30}
SPEC_JOB_D, CO_WORK_D, CO_WORK_KEEP, MESSAGE_D, SLOT_D, CAPTION_D, RESEARCH_D = 14, 30, 5, 30, 14, 60, 45
DAY = re.compile(r"\d{4}-\d{2}-\d{2}")


def _kv(conn, prefix: str) -> list[tuple[str, str]]:
    return [tuple(r) for r in conn.execute("SELECT key, value FROM kv WHERE substr(key, 1, ?)=? ORDER BY key", (len(prefix), prefix))]


def _json(value: str) -> dict:
    try:
        got = json.loads(value or "{}")
        return got if isinstance(got, dict) else {}
    except ValueError:
        return {}


def _old_kv(conn, now: datetime) -> dict[str, list[str]]:
    """{group: kv keys that may go}."""
    def day(n: int) -> str:
        return (now - timedelta(days=n)).date().isoformat()

    out: dict[str, list[str]] = {}
    for prefix, keep in DATED.items():
        out[prefix.rstrip(":._")] = [k for k, _ in _kv(conn, prefix) if (m := DAY.search(k)) and m.group(0) < day(keep)]
    out["spec_job"] = [k for k, v in _kv(conn, "spec_job:") if (j := _json(v)).get("status") == "done"
                       and "" < str(j.get("day") or "") < day(SPEC_JOB_D)]
    seen: dict[tuple, int] = {}
    out["co_work"] = []
    for k, v in reversed(_kv(conn, "co_work:")):  # newest first
        w = _json(v)
        who = (k.split(":")[1], w.get("role"))
        seen[who] = seen.get(who, 0) + 1
        if seen[who] > CO_WORK_KEEP and "" < str(w.get("at") or "")[:10] < day(CO_WORK_D):
            out["co_work"].append(k)
    for prefix in ("slot_tries:", "slot_failed_told:"):  # today's retry looks at these: only days long gone
        out[prefix[:-1]] = [k for k, _ in _kv(conn, prefix) if (d := _cell(
            conn, "SELECT date FROM calendar WHERE id=?", k.split(":")[1])) and d < day(SLOT_D)]
    out["chiron:captions"] = [k for k, _ in _kv(conn, "chiron:captions:") if (d := _cell(
        conn, "SELECT posted_at FROM reels r WHERE id=? AND status='posted' AND NOT EXISTS (SELECT 1 FROM crossposts c "
              "WHERE c.reel_id=r.id AND c.status IN ('pending','waiting'))", k.rsplit(":", 1)[1])) and d[:10] < day(CAPTION_D)]
    return out


def _cell(conn, sql: str, *args):
    try:
        row = conn.execute(sql, args).fetchone()
    except sqlite3.OperationalError:  # that table was never made
        return None
    return row[0] if row else None


# table rows: name -> (table, which rows, days). His own messages stay; so does a question that is still open, and every
# agent's very first message (results.known_days reads from it how long the agent is here).
ROWS = {
    "messages": ("messages", "status IN ('done','failed','expired') AND sender!='owner' AND created_at<:day AND id NOT IN "
                 "(SELECT parent_id FROM messages WHERE parent_id IS NOT NULL AND (status='open' OR sender='owner')) AND id NOT IN "
                 "(SELECT MIN(id) FROM messages GROUP BY sender UNION SELECT MIN(id) FROM messages GROUP BY recipient)", MESSAGE_D),
    "agent research": ("custom_notes", "kind IN ('query','research') AND at<:day", MESSAGE_D),
    "competitor reels": ("competitor_posts", "is_outlier=0 AND fetched_at<:day", RESEARCH_D),
    "reel numbers": ("metrics_history", "fetched_at<:day AND id NOT IN (SELECT MAX(id) FROM metrics_history GROUP BY reel_id, platform)", 60),
    "page checks": ("seo_audit", "date<:day AND date!=(SELECT MAX(date) FROM seo_audit)", 60),
}
# cells: a competitor's video link dies after a few days; the hook was already taken from it
CELLS = {"dead video links": ("competitor_posts", "media_url", "media_url IS NOT NULL AND fetched_at<:day AND (is_outlier=0 OR hook_done=1)", 14)}


def slim(dry: bool = False, now: datetime | None = None) -> dict[str, int]:
    """Delete what is past its time. Returns {group: rows}, plus "total". dry=True puts everything back."""
    now = now or datetime.now(timezone.utc)
    out: dict[str, int] = {}
    with db.connect() as conn:
        for group, keys in _old_kv(conn, now).items():
            conn.executemany("DELETE FROM kv WHERE key=?", [(k,) for k in keys])
            out[group] = len(keys)
        jobs = [(g, f'DELETE FROM "{t}" WHERE {w}', d) for g, (t, w, d) in ROWS.items()]
        jobs += [(g, f'UPDATE "{t}" SET "{c}"=NULL WHERE {w}', d) for g, (t, c, w, d) in CELLS.items()]
        for group, sql, keep in jobs:
            try:
                out[group] = conn.execute(sql, {"day": (now - timedelta(days=keep)).date().isoformat()}).rowcount
            except sqlite3.OperationalError:  # that table was never made
                out[group] = 0
        if dry:
            conn.rollback()
    out = {k: n for k, n in out.items() if n}
    return {**out, "total": sum(out.values())}


def no_key_tables(conn) -> list[str]:
    """Tables without a primary key: with even one of them VACUUM is not safe for the row-by-row merge."""
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")]
    return [t for t in names if not any(c[5] for c in conn.execute(f'PRAGMA table_info("{t}")'))]


def shrink() -> tuple[int, int]:
    """Give the space of deleted rows back (VACUUM). Returns (KB before, KB after); the same number twice = left alone."""
    before = db.DB_PATH.stat().st_size // 1024
    conn = sqlite3.connect(db.DB_PATH, isolation_level=None, timeout=10)
    try:
        bad = no_key_tables(conn)
        if bad:
            log.warning("Memory not vacuumed: no primary key in %s", ", ".join(bad))
        else:
            conn.execute("VACUUM")
    except sqlite3.OperationalError as e:  # someone is writing: next week
        log.warning("Memory not vacuumed: %s", e)
    finally:
        conn.close()
    return before, db.DB_PATH.stat().st_size // 1024


def sizes(top: int = 12) -> list[tuple[str, int, int]]:
    """The biggest parts, for a look by hand: ("table.column", rows, KB). Names and numbers only, no content."""
    out = []
    with db.connect() as conn:
        for (t,) in conn.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
            for c in conn.execute(f'PRAGMA table_info("{t}")').fetchall():
                rows, size = conn.execute(f'SELECT COUNT("{c[1]}"), COALESCE(SUM(LENGTH(CAST("{c[1]}" AS BLOB))), 0) FROM "{t}"').fetchone()
                out.append((f"{t}.{c[1]}", rows, size // 1024))
    return sorted(out, key=lambda x: -x[2])[:top]


def tick(now: datetime | None = None) -> list[str]:
    """Once a week."""
    now = now or datetime.now(timezone.utc)
    week = now.strftime("%G-W%V")
    with db.connect() as conn:
        if db.kv_get(conn, "slim_week") == week:
            return []
        db.kv_set(conn, "slim_week", week)
    n = slim(now=now)["total"]
    before, after = shrink()
    return [f"Memory slimmed: {n} old rows, {before} KB to {after} KB"]
