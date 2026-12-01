"""Goal department: track followers toward the owner's target, measure the pace, and say how hard
Diablo should push (escalation levels the planner reads).

This is a plan with pacing, not a promise: follower growth depends on reach Diablo cannot control.

Daily (06:00 IST run): snapshot() -> pace() -> daily_line() into the morning Telegram message.
"""
from __future__ import annotations

import logging
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from .. import meta
from ..config import env, settings
from ..db import connect, now

log = logging.getLogger("diablo.goal")

DEFAULTS = {
    "followers": 1000,
    "deadline": "2027-01-01",   # "by Jan 2027" read as Jan 1; set "2027-01-31" for end of January
    "start_date": "2026-11-28",
    "start_followers": 2,       # used until the first snapshot exists
    "count": "instagram",       # instagram | combined (Instagram followers + YouTube subscribers)
    "max_level": 3,             # cap on escalation (0-3)
}

# Escalation levers per level. The planner turns these into calendar slots; the lead turns
# hook_trials / double_down / time_tests into the existing hooktest / strategy behaviour.
LEVELS = {
    0: {"reels_per_day": 1, "daily_carousel": False, "stories": True, "hook_trials": False,
        "double_down": False, "time_tests": False, "summary": "1 reel/day + stories, carousels 3x/week"},
    1: {"reels_per_day": 1, "daily_carousel": False, "stories": True, "hook_trials": True,
        "double_down": True, "time_tests": False, "summary": "1 reel/day + hook trials + doubling down on top topics"},
    2: {"reels_per_day": 1, "daily_carousel": True, "stories": True, "hook_trials": True,
        "double_down": True, "time_tests": True, "summary": "1 reel/day + daily carousel + hook trials + posting-time tests"},
    3: {"reels_per_day": 2, "daily_carousel": True, "stories": True, "hook_trials": True,
        "double_down": True, "time_tests": True, "summary": "2 reels/day + daily carousel + hook trials + time tests"},
}
STATUS_TEXT = {"ahead": "ahead", "on_track": "on track", "behind": "behind", "far_behind": "far behind"}


def opts() -> dict:
    return {**DEFAULTS, **(settings().get("goal") or {})}


def _today() -> date:
    return datetime.now(ZoneInfo(settings().get("timezone", "Asia/Kolkata"))).date()


def ensure_tables(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS follower_history (
        date TEXT PRIMARY KEY,        -- IST date
        instagram INTEGER,            -- followers_count
        youtube INTEGER,              -- subscriberCount (NULL when YouTube is not connected)
        posts INTEGER,                -- Instagram media_count
        fetched_at TEXT)""")


def _yt_subscribers() -> int | None:
    """Own channel's subscriber count, or None (not connected, hidden count, quota, network)."""
    if not env("YT_REFRESH_TOKEN", required=False):
        return None
    try:
        from ..publish import youtube

        items = youtube.api("GET", "channels", {"part": "statistics", "mine": "true"}).get("items") or []
        stats = items[0].get("statistics", {}) if items else {}
        return None if stats.get("hiddenSubscriberCount") or "subscriberCount" not in stats else int(stats["subscriberCount"])
    except Exception as e:  # YouTube must never block the Instagram number
        log.warning("YouTube subscribers unavailable: %s", e)
        return None


def snapshot(day: date | None = None) -> dict:
    """Read followers now and store today's row in follower_history. Returns the row."""
    day = day or _today()
    ig = meta.get(env("IG_USER_ID"), {"fields": "followers_count,media_count"})
    row = {"date": day.isoformat(), "instagram": int(ig.get("followers_count") or 0),
           "youtube": _yt_subscribers(), "posts": int(ig.get("media_count") or 0), "fetched_at": now()}
    with connect() as db:
        ensure_tables(db)
        db.execute("INSERT INTO follower_history (date, instagram, youtube, posts, fetched_at) VALUES (?,?,?,?,?) "
                   "ON CONFLICT(date) DO UPDATE SET instagram=excluded.instagram, youtube=excluded.youtube, "
                   "posts=excluded.posts, fetched_at=excluded.fetched_at", tuple(row.values()))
    return row


def history() -> list[dict]:
    with connect() as db:
        ensure_tables(db)
        return [dict(r) for r in db.execute("SELECT * FROM follower_history ORDER BY date")]


def _count(row: dict) -> int:
    n = row.get("instagram") or 0
    return n + (row.get("youtube") or 0) if opts()["count"] == "combined" else n


def level_for(ratio: float | None) -> tuple[str, int]:
    """Status and escalation level from actual growth / needed growth. No measurement yet counts as 0 growth."""
    r = ratio or 0
    if r >= 1.1:
        return "ahead", 0
    if r >= 0.9:
        return "on_track", 0
    if r >= 0.6:
        return "behind", 1
    if r >= 0.3:
        return "behind", 2
    return "far_behind", 3


def pace(today: date | None = None) -> dict:
    """Where we are vs the goal. actual_per_day is None until two snapshots a day+ apart exist."""
    o, today = opts(), today or _today()
    rows = history()
    current = _count(rows[-1]) if rows else int(o["start_followers"])
    target, deadline = int(o["followers"]), date.fromisoformat(str(o["deadline"]))
    days_left = max(0, (deadline - today).days)
    remaining = max(0, target - current)
    needed = round(remaining / max(days_left, 1), 1) if remaining else 0.0

    actual, window = None, 0
    if len(rows) >= 2:
        last = rows[-1]
        last_d = date.fromisoformat(last["date"])
        older = [r for r in rows if date.fromisoformat(r["date"]) <= last_d - timedelta(days=7)]
        base = older[-1] if older else rows[0]
        window = (last_d - date.fromisoformat(base["date"])).days
        if window > 0:
            actual = round((_count(last) - _count(base)) / window, 1)

    projected = round(current + actual * days_left) if actual is not None else None
    if remaining == 0:
        status, level = "ahead", 0
    else:
        status, level = level_for(actual / needed if actual is not None and needed else None)
    level = min(level, int(o["max_level"]))
    return {"current": current, "target": target, "deadline": deadline.isoformat(), "days_left": days_left,
            "remaining": remaining, "needed_per_day": needed, "actual_per_day": actual, "window_days": window,
            "measured": actual is not None, "projected": projected, "status": status, "level": level}


def escalation(level: int) -> dict:
    """Concrete levers for a level (clamped to 0-3), e.g. {"reels_per_day": 2, "daily_carousel": True, ...}."""
    lv = max(0, min(3, int(level)))
    return {"level": lv, **LEVELS[lv]}


def daily_line(p: dict | None = None) -> str:
    """One line for the morning message, e.g. '🎯 12/1000 followers · need 29/day · last 7d +4/day · behind → 2 reels/day'."""
    p = p or pace()
    if p["remaining"] == 0:
        return f"🎯 {p['current']}/{p['target']} followers · goal reached 🎉 · keeping the normal cadence"
    if p["days_left"] == 0:
        return f"🎯 {p['current']}/{p['target']} followers · deadline {p['deadline']} reached · {p['remaining']} short, keep going"
    needed = f"{p['needed_per_day']:.0f}" if p["needed_per_day"] >= 10 else f"{p['needed_per_day']:g}"
    if p["measured"]:
        got = f"last {p['window_days']}d {p['actual_per_day']:+g}/day"
        proj = f" · on this pace ~{p['projected']} by {p['deadline']}"
    else:
        got, proj = "growth: measuring (need 2 days of data)", ""
    return (f"🎯 {p['current']}/{p['target']} followers · need {needed}/day for {p['days_left']}d · {got}{proj} · "
            f"{STATUS_TEXT[p['status']]} → {escalation(p['level'])['summary']}")
