"""Which agents earn their place (owner's list no. 47): once a month every built-in agent's results of the last 30 days
are counted from what's in the memory. None at all = "Pause it?" with the evidence, one tap. A paused agent does no
work until he taps Wake; nothing of it is deleted. Agents he hired have their own check (factory.review_hires)."""
from __future__ import annotations

import logging
import sqlite3
from datetime import datetime, timedelta, timezone

from . import bus, db, telegram
from .money import ledger

log = logging.getLogger("diablo.results")
DAYS = 30
ASK_AGAIN_DAYS = 90  # he said no: leave it for a while
ACTION = "team.pause"
KV = "agent_paused:"
CORE = {"diablo", "senna", "valkyrie", "chiron", "countach"}  # the CEO, the money, the doctor, and the posting path

# What counts as a result: something that went out, was accepted by him, or brought a lead, a rupee or an answer.
EVERYONE = {
    "approvals you accepted": "SELECT COUNT(*) FROM approvals WHERE agent=:a AND status IN ('done','approved') AND decided_at>=:s",
    "payments": "SELECT COUNT(*) FROM revenue WHERE agent=:a AND amount>0 AND at>=:s",
    "leads": "SELECT COUNT(*) FROM leads WHERE agent=:a AND created_at>=:s",
    "goals reached": "SELECT COUNT(*) FROM goals WHERE agent=:a AND status='hit' AND created_at>=:s",
    "questions of yours answered": "SELECT COUNT(*) FROM messages WHERE recipient=:a AND sender='owner' AND status='done' AND done_at>=:s",
}
OWN = {
    "ultima": {"products listed": "SELECT COUNT(*) FROM products WHERE listed_at>=:s"},
    "carrera": {"affiliate programs joined": "SELECT COUNT(*) FROM affiliates WHERE signup_status='joined' AND updated_at>=:s",
                "deals": "SELECT COUNT(*) FROM deals WHERE created_at>=:s"},
    "monza": {"budgets you set": "SELECT COUNT(*) FROM budgets WHERE set_at>=:s"},
    "miura": {"blog posts live": "SELECT COUNT(*) FROM blog_posts WHERE status='live' AND published_at>=:s",
              "newsletters sent": "SELECT COUNT(*) FROM newsletters WHERE status='sent' AND sent_at>=:s",
              "community posts": "SELECT COUNT(*) FROM community_posts WHERE status='posted' AND posted_at>=:s"},
    "zonda": {"programs applied for": "SELECT COUNT(*) FROM monetization_programs WHERE status IN ('applied','active') AND updated_at>=:s"},
    "huayra": {"search titles written": "SELECT COUNT(*) FROM seo_meta WHERE created_at>=:s"},
    "veyron": {"long videos posted": "SELECT COUNT(*) FROM longform WHERE status='posted' AND updated_at>=:s"},
    "enzo": {"tools on trial": "SELECT COUNT(*) FROM enzo_finds WHERE status='approved_for_trial' AND updated_at>=:s"},
}


def _one(conn, sql: str, **p):
    try:
        return conn.execute(sql, p).fetchone()[0]
    except sqlite3.OperationalError:  # that agent never made its table: nothing there
        return None


def count(agent: str, now: datetime) -> dict[str, int]:
    """{what: how many} for the last 30 days, only what isn't zero."""
    since = (now - timedelta(days=DAYS)).isoformat()
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        bus.ensure_tables(conn)
        got = {k: _one(conn, sql, a=agent, s=since) or 0 for k, sql in {**EVERYONE, **OWN.get(agent, {})}.items()}
    return {k: n for k, n in got.items() if n}


def known_days(agent: str, now: datetime) -> int:
    """How long this agent has left traces: under 30 days nothing can be said about it."""
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        bus.ensure_tables(conn)
        first = [_one(conn, sql, a=agent) for sql in (
            "SELECT MIN(created_at) FROM goals WHERE agent=:a", "SELECT MIN(created_at) FROM approvals WHERE agent=:a",
            "SELECT MIN(created_at) FROM messages WHERE recipient=:a OR sender=:a")]
    first = [datetime.fromisoformat(f) for f in first if f]
    if not first:
        return 0
    start = min(f if f.tzinfo else f.replace(tzinfo=timezone.utc) for f in first)
    return (now - start).days


def paused() -> set[str]:
    try:
        with db.connect() as conn:
            return {k[len(KV):] for k, v in conn.execute("SELECT key, value FROM kv WHERE substr(key, 1, ?)=?", (len(KV), KV)) if v}
    except Exception as e:  # noqa: BLE001 - when in doubt everyone works
        log.warning("Can't read who is paused: %s", type(e).__name__)
        return set()


@ledger.register_action(ACTION)
def _pause(payload: dict) -> None:
    from . import team

    agent = str(payload.get("agent") or "")
    if agent not in team.AGENTS or agent in CORE:
        raise ValueError(f"{agent or 'nobody'} can't be paused")
    with db.connect() as conn:
        db.kv_set(conn, KV + agent, db.now())
    telegram.send(f"⏸ {agent.title()} is paused. Nothing is deleted; wake it whenever you like.",
                  buttons=[[(f"▶️ Wake {agent.title()}", f"dg:wake:{agent}")]])


def wake(agent: str) -> str:
    if agent not in paused():
        return f"{agent.title()} is already working."
    with db.connect() as conn:
        db.kv_set(conn, KV + agent, "")
    return f"▶️ {agent.title()} is back at work from the next check."


def _asked(agent: str, now: datetime) -> bool:
    """Waiting for his answer, or he said no lately."""
    since = (now - timedelta(days=ASK_AGAIN_DAYS)).isoformat()
    with db.connect() as conn:
        return bool(conn.execute("SELECT 1 FROM approvals WHERE action=? AND payload LIKE ? AND (status='pending' OR "
                                 "(status='rejected' AND decided_at>=?))", (ACTION, f'%"agent": "{agent}"%', since)).fetchone())


def review(now: datetime) -> list[str]:
    """Look at every built-in agent that isn't core; propose a pause for the ones without a single result."""
    from . import standing, team

    since, lines = (now - timedelta(days=DAYS)).isoformat(), []
    for agent in team.AGENTS:
        if agent in CORE or agent not in team.enabled():
            continue
        days = known_days(agent, now)
        if days < DAYS:
            lines.append(f"{agent.title()}: not enough data yet ({days} of {DAYS} days)")
            continue
        got = count(agent, now)
        if got:
            lines.append(f"{agent.title()}: " + ", ".join(f"{n} {k}" for k, n in got.items()))
            continue
        with db.connect() as conn:
            asked = _one(conn, "SELECT COUNT(*) FROM approvals WHERE agent=:a AND created_at>=:s", a=agent, s=since) or 0
        drafts = sum(1 for d in standing.recent(60) if d.get("agent") == agent and str(d.get("at") or "") >= since)
        lines.append(f"{agent.title()}: no results")
        if not _asked(agent, now):
            ledger.queue_approval("diablo", ACTION, f"Pause {agent.title()}? No results in {DAYS} days",
                                  f"Nothing of it went out, earned or was accepted. It made {drafts} draft{'s' if drafts != 1 else ''} and "
                                  f"asked you {asked} time{'s' if asked != 1 else ''}. You can wake it with one tap.", {"agent": agent})
    return lines


def tick(now: datetime | None = None) -> list[str]:
    """Once a month."""
    now = now or datetime.now(timezone.utc)
    month = now.strftime("%Y-%m")
    with db.connect() as conn:
        if db.kv_get(conn, "results_month") == month:
            return []
        db.kv_set(conn, "results_month", month)
    idle = sum(line.endswith(": no results") for line in review(now))
    return [f"Results check: {idle} agent(s) without results in {DAYS} days"]
