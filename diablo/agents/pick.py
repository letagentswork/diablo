"""Which finished reel goes out next (owner, 29 Dec: one strong reel a day). The best approved reel first, not the oldest,
by plain points anyone can read: a strong opening line, what did well for us before, how fresh it is, and how different
it is from the last three posts. Same points = the oldest first. Code only: no AI call, so every check picks the same one."""
from __future__ import annotations

import logging
import re
import statistics
from datetime import datetime, timedelta, timezone

from ..config import settings
from ..db import connect, kv_get
from . import analytics, patterns, retire

log = logging.getLogger("diablo.pick")

MIN_SAMPLE = 3  # reels of one kind before its numbers count
WEAK_START = re.compile(r"^(in this (video|reel)|today|hey|hi |hello|welcome|did you know|let me|here'?s a video)", re.I)


def hook_points(hook: str) -> tuple[float, list[str]]:
    words = str(hook or "").split()
    if not words:
        return -2, ["no opening line"]
    pts, why = 0.0, []
    for ok, p, text in (
            (len(words) <= 10, 1, "short opening line"),
            (len(words) > 16, -1, "long opening line"),
            (bool(re.search(r"\d", hook)), 1, "a number in the opening line"),
            (bool(re.search(r"\b(you|your|you're|you’re)\b", hook, re.I)), 1, "speaks to the viewer"),
            (bool(WEAK_START.search(hook.strip())), -2, "weak first words")):
        if ok:
            pts, why = pts + p, why + [text]
    return pts, why


def group_ratios(perf: list[dict], min_n: int = MIN_SAMPLE) -> dict[str, float]:
    """How each kind of reel did against our normal reel (1.0 = normal), for kinds with at least min_n reels.
    Each platform is compared with itself, so YouTube's bigger numbers don't drown Instagram's."""
    out: dict[str, list[float]] = {}
    for side in (0, 1):
        known = [(patterns.groups(p), patterns.views(p)[side]) for p in perf]
        known = [(g, v) for g, v in known if v is not None]
        mid = statistics.median(v for _, v in known) if known else 0
        if not mid:
            continue
        for g in {g for gs, _ in known for g in gs}:
            vs = [v for gs, v in known if g in gs]
            if len(vs) >= min_n:
                out.setdefault(g, []).append(statistics.median(vs) / mid)
    return {g: round(statistics.mean(r), 2) for g, r in out.items()}


def score(f: dict, ratios: dict[str, float], recent: list[dict], at: datetime) -> tuple[float, list[str]]:
    """(points, reasons) for one waiting reel. f and recent are patterns.facts()."""
    pts, why = hook_points(f["hook"])
    known = {g: ratios[g] for g in patterns.groups(f) if g in ratios}
    if known:  # up to 3 points either way: twice our normal views = +2, half = -2
        ratio = statistics.mean(known.values())
        p = max(-3.0, min(3.0, (ratio - 1) * 2 if ratio >= 1 else (1 - 1 / max(ratio, 0.1)) * 2))
        pts, why = pts + p, why + [f"reels like it did {ratio:.1f}x our normal"]
    made = analytics._dt(f.get("created_at"))
    if made:
        weeks = max(0, (at - made).days) // 7
        if weeks:
            pts, why = pts - min(3, 0.5 * weeks), why + [f"{weeks} week{'s' * (weeks > 1)} old"]
    if f.get("dated"):
        pts, why = pts - 4, why + [f"out of date: {f['dated']}"]
    for r in recent:
        same = (1.0 if f["series"] and f["series"] == r["series"] else 0) \
            + (0.5 if f["hook_type"] and f["hook_type"] == r["hook_type"] else 0) \
            + (1.0 if len(patterns.topic_words(f["topic"]) & patterns.topic_words(r["topic"])) >= 2 else 0)
        if same:
            pts, why = pts - same, why + [f"close to reel #{r['id']}, just posted"]
    return round(pts, 2), why


def ranked(rows: list, perf: list[dict] | None = None, recent: list | None = None, at: datetime | None = None) -> list:
    """The same rows, best first; equal points = oldest (lowest id) first."""
    at, ratios = at or datetime.now(timezone.utc), group_ratios(perf or [])
    last = [patterns.facts(r) for r in (recent or [])[:3]]
    facts = lambda r: {**patterns.facts(r), "dated": retire.dated(r, at.date())}  # noqa: E731
    return sorted(rows, key=lambda r: (-score(facts(r), ratios, last, at)[0], r["id"]))


def best_waiting(rows: list, perf: list[dict] | None = None, recent: list | None = None, at: datetime | None = None):
    """The reel to post next, or None."""
    return next(iter(ranked(rows, perf, recent, at)), None)


def queue(rows: list) -> list:
    """ranked() with our real numbers and the last three posts. If those can't be read: the order it was given."""
    if len(rows) < 2:
        return list(rows)
    try:
        with connect() as db:
            recent = db.execute("SELECT * FROM reels WHERE posted_at IS NOT NULL AND parent_id IS NULL "
                                "ORDER BY posted_at DESC LIMIT 3").fetchall()
        return ranked(rows, analytics.performance(min_hours=48), recent)
    except Exception as e:  # noqa: BLE001 - choosing must never stop posting
        log.warning("Could not rank the waiting reels: %s", type(e).__name__)
        return list(rows)


# ---------------------------------------------------------------- how many a day

def max_posts_day() -> int:
    from . import planner

    return int(planner.opts()["max_posts_day"])


def posted_today(local: datetime) -> int:
    """Reels that went out since midnight (his time), YouTube-only ones during an Instagram pause too.
    Trial Reels (hook tests) don't count: only strangers see them."""
    start = local.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)
    with connect() as db:
        ids = {str(r[0]) for r in db.execute("SELECT id FROM reels WHERE parent_id IS NULL AND posted_at>=?",
                                             (start.isoformat(timespec="seconds"),))}
        ids |= {k.split(":")[1] for k, v in db.execute("SELECT key, value FROM kv WHERE key LIKE 'elsewhere:%'")
                if (analytics._dt(v) or start - timedelta(days=1)) >= start}
    return len(ids)


def post_time(local: datetime) -> str:
    """Today's reel time: the calendar's, else the usual one."""
    from . import planner

    with connect() as db:
        planner.ensure_tables(db)
        r = db.execute("SELECT MIN(slot_time) FROM calendar WHERE format='reel' AND date=?", (local.date().isoformat(),)).fetchone()
    return (r and r[0]) or planner.prefs().get("reel_time") or planner.opts()["reel_time"]


def may_post(local: datetime) -> bool:
    """Room for one more today, and it is between today's post time and 23:00. Reels that waited past their own slot are
    'due' at any hour; without this the first check after midnight would post one."""
    h, m = map(int, post_time(local).split(":"))
    return posted_today(local) < max_posts_day() and (h, m) <= (local.hour, local.minute) and local.hour < 23


def on_pace(at: datetime | None = None) -> bool:
    """A reel went out in the last 36 hours: the others are waiting their turn, not stuck."""
    with connect() as db:
        last = analytics._dt(kv_get(db, "last_post_at"))
    return bool(last) and (at or datetime.now(timezone.utc)) - last < timedelta(hours=36)
