"""Planner department: the monthly content calendar (reels, carousels, stories for Instagram and
YouTube), paced by the follower goal and corrected from our own analytics.

Code decides counts, days and times; the LLM only picks topics and angles for reel slots.
Carousels and stories are made from a reel (production/carousel.py), so their slots point at a
source reel slot (`source_id`) and borrow its topic.

06:00 IST: corrections() -> due_to_make(now) -> make each slot -> link_slot() -> one approval batch.
Hourly: sync_statuses().  Sunday: replan() + month_image().  25th: plan_month(next month).
"""
from __future__ import annotations

import calendar as _cal
import json
import logging
import statistics
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .. import llm
from ..config import ROOT, settings
from ..db import connect, kv_get, kv_set, now
from .. import series as _series
from . import analytics, goal, weak_topics

log = logging.getLogger("diablo.planner")

FORMATS = ("reel", "carousel", "story")
STATUSES = ("planned", "making", "awaiting_approval", "approved", "posted", "skipped", "failed")
KEEP = ("making", "awaiting_approval", "approved", "posted", "skipped", "failed")  # never re-planned
DONE = ("posted", "skipped", "failed")
OUT_DIR = ROOT / "renders" / "calendar"
FONTS = ROOT / "remotion" / "public" / "fonts"

DEFAULTS = {
    "reel_time": None,                 # None = schedule.post (19:00)
    "second_reel_time": "13:00",       # used at escalation level 3 (2 reels/day)
    "test_times": ["09:00", "13:00", "21:00"],
    "time_test_every": 4,              # with time tests on, every Nth reel posts at a test time
    "carousel_alt_time": "10:00",      # carousel time when extras.carousel_time collides with a reel
    "max_posts_day": 1,                # one strong reel a day goes out (owner, 29 Dec); Trial Reels don't count
    "max_items_per_day": 5,            # never ask the owner to approve more than this per day
    "make_ahead_before": "12:00",      # slots before this IST time are made the evening/morning before
    "platforms": {"reel": "instagram,youtube", "carousel": "instagram", "story": "instagram"},
    "ideas_for_llm": 30,
    # self-correction
    "min_reels_to_correct": 6,         # below this many judged reels nothing changes
    "theme_margin": 0.25,              # one theme must beat the other by >25% ...
    "theme_min_each": 3,               # ... with at least this many reels each
    "hour_min_reels": 2,               # an hour needs this many reels to be compared
    "hour_margin": 0.25,
    "top_n": 4, "top_hits": 3,         # "3 of the last 4 top reels posted then"
    "allowed_hours": [8, 22],          # slot times are only ever moved inside this window (IST)
    "feature_min_reels": 3,            # visual / hook types need this many reels to be judged
    "weak_ratio": 0.75, "strong_ratio": 1.3,
}

STATUS_ICON = {"planned": "·", "making": "🛠", "awaiting_approval": "⏳", "approved": "👍",
               "posted": "✅", "skipped": "⏭", "failed": "⚠️"}
FORMAT_ICON = {"reel": "🎬", "carousel": "🗂", "story": "📱"}

TOPIC_PROMPT = """You plan the content calendar for {brand}, a faceless Instagram + YouTube Shorts account.
Niche: {niche}
Audience: {audience}
Goal: {goal_line}
{double_down}

Give each numbered reel slot below ONE topic and OUR angle (concrete tools, a real workflow, what it costs).
Rules:
- Every topic must be different from the others and from the topics we already made.
- Prefer ideas from the candidate list (they went viral for competitors; score = x their normal views) and say
  which idea_id you used, or null for your own topic.
- Spread topics over the month: do not put two similar topics on consecutive days.
- Follow the lessons and preferences. Never invent stats.

A slot with a series must fit that series (its brief says what every part is about).

Reel slots (n | date | weekday | time IST | theme | series):
{slots}

Candidate ideas (id | score | topic | summary):
{ideas}

Competitor outlier captions (for inspiration only):
{outliers}

What over-performed for us (ratio = x our median): {boosts}

Topics we already made or planned:
{made}

Lessons from our own reels:
{lessons}

Preferences: {prefs}

Return JSON: {{"reels": [{{"n": int, "topic": str, "angle": str, "idea_id": int|null}}]}}"""


# ---------------------------------------------------------------- settings / storage

def opts() -> dict:
    o = {**DEFAULTS, **(settings().get("planner") or {})}
    o["platforms"] = {**DEFAULTS["platforms"], **(o.get("platforms") or {})}
    o["reel_time"] = o["reel_time"] or settings().get("schedule", {}).get("post", "19:00")
    return o


def extras_opts() -> dict:
    d = {"carousel_days": ["tue", "thu", "sat"], "carousel_time": "13:00", "stories": True, "story_delay_min": 30}
    return {**d, **(settings().get("extras") or {})}


def _tz() -> ZoneInfo:
    return ZoneInfo(settings().get("timezone", "Asia/Kolkata"))


def _today() -> date:
    return datetime.now(_tz()).date()


def ensure_tables(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS calendar (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        date TEXT NOT NULL,            -- IST date the item goes out
        slot_time TEXT NOT NULL,       -- IST HH:MM
        platforms TEXT,                -- e.g. "instagram,youtube"
        format TEXT NOT NULL,          -- reel | carousel | story
        theme TEXT,                    -- light | dark (reels; extras inherit their reel's theme)
        topic TEXT,                    -- NULL = strategy picks on the day
        angle TEXT,
        status TEXT DEFAULT 'planned', -- planned | making | awaiting_approval | approved | posted | skipped | failed
        reel_id INTEGER,
        extra_id INTEGER,
        source_id INTEGER,             -- carousel/story: the calendar reel slot it is made from
        idea_id INTEGER,               -- content_map idea the topic came from
        notes TEXT,
        created_at TEXT,
        updated_at TEXT)""")
    conn.execute("CREATE INDEX IF NOT EXISTS ix_calendar_date ON calendar (date, slot_time)")
    if "series" not in {r[1] for r in conn.execute("PRAGMA table_info(calendar)")}:
        conn.execute("ALTER TABLE calendar ADD COLUMN series TEXT")  # weekly series id (diablo/series.py)
    tag_series(conn)


def tag_series(conn, today: date | None = None) -> int:
    """Days planned before the weekly series existed get their series now (no replan needed): the day's first planned
    reel slot, and Thursday's planned carousel. Days that already carry a series are left alone. Returns slots tagged."""
    rows = conn.execute("SELECT id, date, slot_time, format, series, status FROM calendar WHERE date >= ? ORDER BY date, "
                        "slot_time", ((today or _today()).isoformat(),)).fetchall()
    days: dict[str, list] = {}
    for r in rows:
        days.setdefault(r["date"], []).append(r)
    n, dropped = 0, weak_topics.dropped(conn)
    for d, slots in days.items():
        if any(r["series"] for r in slots):
            continue
        wd = date.fromisoformat(d).weekday()
        for fmt in ("reel", "carousel"):
            sid = _series.for_day(wd, fmt)
            slot = next((r for r in slots if r["format"] == fmt and r["status"] == "planned"), None)
            if sid and slot and f"series:{sid}" not in dropped:
                conn.execute("UPDATE calendar SET series=?, source_id=CASE WHEN ?='carousel' THEN NULL ELSE source_id END "
                             "WHERE id=?", (sid, fmt, slot["id"]))
                n += 1
    return n


def prefs() -> dict:
    """Self-correction state (kv planner_prefs). The lead injects prompt_notes() into the script prompt."""
    with connect() as db:
        return json.loads(kv_get(db, "planner_prefs", "{}") or "{}")


def _save_prefs(p: dict) -> None:
    p["updated_at"] = now()
    with connect() as db:
        kv_set(db, "planner_prefs", json.dumps(p, ensure_ascii=False))


def _rows(sql: str, args: tuple = ()) -> list[dict]:
    with connect() as db:
        ensure_tables(db)
        return [dict(r) for r in db.execute(sql, args)]


def get(slot_id: int) -> dict | None:
    r = _rows("SELECT * FROM calendar WHERE id=?", (slot_id,))
    return r[0] if r else None


def _update(slot_id: int, **cols) -> None:
    cols["updated_at"] = now()
    with connect() as db:
        ensure_tables(db)
        db.execute(f"UPDATE calendar SET {', '.join(f'{k}=?' for k in cols)} WHERE id=?", (*cols.values(), slot_id))


def _hm(t: str) -> tuple[int, int]:
    h, m = str(t).split(":")
    return int(h), int(m)


def _add_min(t: str, minutes: int) -> str:
    h, m = _hm(t)
    total = min(23 * 60 + 59, h * 60 + m + minutes)
    return f"{total // 60:02d}:{total % 60:02d}"


def slot_due_utc(slot: dict) -> datetime:
    """When the slot goes out, in UTC (use it as extras.due_at so the calendar is the source of truth)."""
    h, m = _hm(slot["slot_time"])
    return datetime.combine(date.fromisoformat(slot["date"]), time(h, m), _tz()).astimezone(timezone.utc)


# ---------------------------------------------------------------- planning

def reel_times(level: int, p: dict | None = None) -> list[str]:
    """Reel slot times for a day at this escalation level, earliest first."""
    o, p = opts(), p if p is not None else prefs()
    primary = p.get("reel_time") or o["reel_time"]
    if goal.escalation(level)["reels_per_day"] < 2:
        return [primary]
    second = o["second_reel_time"] if o["second_reel_time"] != primary else "19:00" if primary != "19:00" else "13:00"
    return sorted({primary, second})


def _theme_cycle(last: str | None, pattern: list[str]):
    """Yield themes forever following pattern (default light/dark alternation), continuing after `last`."""
    start = 0
    if last:
        for i in range(len(pattern)):
            if pattern[i - 1] == last:
                start = i
                break
    i = start
    while True:
        yield pattern[i % len(pattern)]
        i += 1


def _last_theme(before: date) -> str | None:
    r = _rows("SELECT theme FROM calendar WHERE format='reel' AND date<? AND theme IS NOT NULL "
              "ORDER BY date DESC, slot_time DESC LIMIT 1", (before.isoformat(),))
    if r:
        return r[0]["theme"]
    with connect() as db:
        return kv_get(db, "last_theme")


def _carousel_day(d: date, level: int) -> bool:
    """Carousels post the day after a carousel day (carousel.py makes them from that day's reel), or daily when escalated."""
    if goal.escalation(level)["daily_carousel"]:
        return True
    days = [str(x).lower()[:3] for x in extras_opts()["carousel_days"]]
    return ["mon", "tue", "wed", "thu", "fri", "sat", "sun"][(d - timedelta(days=1)).weekday()] in days


def _skeleton(days: list[date], level: int, kept: list[dict], p: dict) -> list[dict]:
    """Deterministic slots (no topics yet). Reels first each day, then carousel, then stories, capped per day."""
    o, ex, esc = opts(), extras_opts(), goal.escalation(level)
    cycle = _theme_cycle(_last_theme(days[0]) if days else None, p.get("theme_pattern") or ["light", "dark"])
    kept_keys = {(k["date"], k["format"], k["slot_time"]) for k in kept}
    out: list[dict] = []
    with connect() as db:
        dropped = weak_topics.dropped(db)
    n_reel = 0
    for d in days:
        times = reel_times(level, p)
        day: list[dict] = []
        for t in times:
            n_reel += 1
            if esc["time_tests"] and o["time_test_every"] and n_reel % int(o["time_test_every"]) == 0:
                alt = [x for x in o["test_times"] if x not in times]
                if alt:
                    t = alt[(n_reel // int(o["time_test_every"])) % len(alt)]
            day.append({"date": d.isoformat(), "slot_time": t, "format": "reel", "theme": next(cycle),
                        "platforms": o["platforms"]["reel"], "notes": "posting-time test" if t not in times else None})
        reels = sorted(day, key=lambda s: s["slot_time"])
        if reels and (sid := _series.for_day(d.weekday(), "reel")) and f"series:{sid}" not in dropped:
            reels[0]["series"] = sid
        tools = _series.for_day(d.weekday(), "carousel")
        if tools:  # the weekly tools carousel stands on its own (not made from yesterday's reel)
            day.append({"date": d.isoformat(), "slot_time": ex["carousel_time"], "format": "carousel",
                        "theme": None, "platforms": o["platforms"]["carousel"], "series": tools,
                        "notes": "weekly series: " + _series.SERIES[tools]["name"]})
        elif _carousel_day(d, level):
            ct = ex["carousel_time"]
            if ct in {r["slot_time"] for r in reels}:
                ct = o["carousel_alt_time"]
            day.append({"date": d.isoformat(), "slot_time": ct, "format": "carousel", "theme": None,
                        "platforms": o["platforms"]["carousel"], "notes": "made from the previous day's reel"})
        if ex.get("stories", True) and esc["stories"]:
            for r in reels:
                day.append({"date": d.isoformat(), "slot_time": _add_min(r["slot_time"], int(ex["story_delay_min"])),
                            "format": "story", "theme": r["theme"], "platforms": o["platforms"]["story"],
                            "notes": "drives to the reel", "_source": r})
        cap = int(o["max_items_per_day"]) - sum(1 for k in kept if k["date"] == d.isoformat())
        day = [s for s in day if (s["date"], s["format"], s["slot_time"]) not in kept_keys][:max(0, cap)]
        out += day
    return out


def _context(level: int) -> dict:
    """Everything the topic prompt needs, each piece optional (fresh account = mostly empty)."""
    ctx: dict = {"boosts": {}, "lessons": [], "ideas": [], "outliers": [], "made": []}
    try:
        b = analytics.topic_boosts()
        ctx["boosts"] = {"topics": b.get("topics", [])[:5], "hook_types": b.get("hook_types", {}), "words": b.get("words", [])}
    except Exception as e:
        log.warning("topic_boosts unavailable: %s", e)
    with connect() as db:
        ensure_tables(db)
        ctx["lessons"] = [r[0] for r in db.execute("SELECT lesson FROM lessons ORDER BY id DESC LIMIT 15")]
        ctx["ideas"] = [dict(r) for r in db.execute(
            "SELECT id, topic, summary, score FROM content_map WHERE status='idea' ORDER BY score DESC, id DESC LIMIT ?",
            (int(opts()["ideas_for_llm"]),))]
        ctx["dropped"] = weak_topics.dropped(db)
        ctx["ideas"] = [i for i in ctx["ideas"] if not weak_topics.blocked(i["topic"], ctx["dropped"])]
        ctx["outliers"] = [r[0] for r in db.execute(
            "SELECT caption FROM competitor_posts WHERE is_outlier=1 AND caption IS NOT NULL ORDER BY multiplier DESC LIMIT 12")]
        ctx["made"] = [r[0] for r in db.execute(
            "SELECT topic FROM content_map WHERE status IN ('planned','made','posted') ORDER BY id DESC LIMIT 60")]
        ctx["made"] += [r[0] for r in db.execute(
            "SELECT DISTINCT topic FROM calendar WHERE format='reel' AND topic IS NOT NULL ORDER BY id DESC LIMIT 60")]
    return ctx


def _fill_topics(reels: list[dict], level: int) -> None:
    """LLM picks topic/angle per reel slot; unused ideas fill gaps; else topic stays None (strategy picks that day)."""
    if not reels:
        return
    ctx, p = _context(level), prefs()
    s = settings()["brand"]
    try:
        line = goal.daily_line(goal.pace())
    except Exception:
        line = "grow followers steadily"
    esc = goal.escalation(level)
    prompt = TOPIC_PROMPT.format(
        brand=s["name"], niche=s["niche"], audience=str(s.get("audience", "")).strip(), goal_line=line,
        double_down="We are behind the goal: double down on the topic families that over-performed for us "
                    "(use about half the slots for new angles on them)." if esc["double_down"] and ctx["boosts"].get("topics") else "",
        slots="\n".join(f"{i} | {r['date']} | {date.fromisoformat(r['date']):%a} | {r['slot_time']} | {r['theme']}"
                        + (f" | {_series.SERIES[r['series']]['name']}: {_series.SERIES[r['series']]['brief']}"
                           if r.get("series") in _series.SERIES else " | -")
                        for i, r in enumerate(reels, 1)),
        ideas="\n".join(f"{i['id']} | {i['score'] or 0:.1f}x | {i['topic']} | {(i['summary'] or '')[:120]}" for i in ctx["ideas"]) or "(none yet)",
        outliers="\n".join(f"- {c[:160]}" for c in ctx["outliers"]) or "(none yet)",
        boosts=json.dumps(ctx["boosts"], ensure_ascii=False) if ctx["boosts"].get("topics") else "(not enough data yet)",
        made="\n".join(f"- {m}" for m in dict.fromkeys(ctx["made"])) or "- (none yet)",
        lessons="\n".join(f"- {l}" for l in ctx["lessons"]) or "- (none yet)",
        prefs=(prompt_notes(p) + (" Never plan topics about: " + ", ".join(sorted(g[6:] for g in ctx["dropped"] if g.startswith("topic:")))
                                  + "." if any(g.startswith("topic:") for g in ctx["dropped"]) else "")).strip() or "(none yet)",
    )
    try:
        out = llm.ask_json(prompt, tier="smart", max_tokens=min(8000, 400 + 120 * len(reels)))
        items = out.get("reels", []) if isinstance(out, dict) else out if isinstance(out, list) else []
    except Exception as e:
        log.warning("Topic planning LLM failed, using ideas in score order: %s", e)
        items = []
    valid = {i["id"] for i in ctx["ideas"]}
    seen = {str(m).lower() for m in ctx["made"]}
    used_ideas: set[int] = set()
    for it in items:
        if not isinstance(it, dict) or not isinstance(it.get("n"), int) or not 1 <= it["n"] <= len(reels):
            continue
        topic = str(it.get("topic") or "").strip()
        if not topic or topic.lower() in seen or weak_topics.blocked(topic, ctx["dropped"]):
            continue
        r = reels[it["n"] - 1]
        if r.get("topic"):
            continue
        idea = it.get("idea_id") if it.get("idea_id") in valid and it.get("idea_id") not in used_ideas else None
        r.update(topic=topic[:200], angle=str(it.get("angle") or "").strip()[:300] or None, idea_id=idea)
        seen.add(topic.lower())
        if idea:
            used_ideas.add(idea)
    spare = [i for i in ctx["ideas"] if i["id"] not in used_ideas and str(i["topic"]).lower() not in seen]
    for r in reels:
        if not r.get("topic") and spare:
            i = spare.pop(0)
            r.update(topic=i["topic"], angle=None, idea_id=i["id"])


def _insert(slots: list[dict]) -> None:
    with connect() as db:
        ensure_tables(db)
        ids: dict[int, int] = {}
        for s in sorted(slots, key=lambda x: FORMATS.index(x["format"])):  # reels first so stories can point at them
            src = s.get("_source")
            source_id = ids.get(id(src)) if src is not None else s.get("source_id")
            if src is not None and source_id is None:  # its reel was kept from an earlier plan
                k = db.execute("SELECT id FROM calendar WHERE format='reel' AND date=? AND slot_time=? LIMIT 1",
                               (src["date"], src["slot_time"])).fetchone()
                source_id = k["id"] if k else None
            if s["format"] == "story" and src is not None:
                s.update(topic=src.get("topic"), angle=src.get("angle"))
            cur = db.execute(
                "INSERT INTO calendar (date, slot_time, platforms, format, theme, topic, angle, status, source_id, "
                "idea_id, notes, series, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (s["date"], s["slot_time"], s["platforms"], s["format"], s.get("theme"), s.get("topic"), s.get("angle"),
                 "planned", source_id, s.get("idea_id"), s.get("notes"), s.get("series"), now(), now()))
            ids[id(s)] = cur.lastrowid
        # carousels: source = the last reel of the previous day (planned now or already on the calendar)
        for c in db.execute("SELECT id, date FROM calendar WHERE format='carousel' AND source_id IS NULL AND status='planned'").fetchall():
            prev = (date.fromisoformat(c["date"]) - timedelta(days=1)).isoformat()
            r = db.execute("SELECT id, topic, angle, theme FROM calendar WHERE format='reel' AND date=? AND status!='skipped' "
                           "ORDER BY slot_time DESC LIMIT 1", (prev,)).fetchone()
            if r:
                db.execute("UPDATE calendar SET source_id=?, topic=?, angle=?, theme=? WHERE id=?",
                           (r["id"], r["topic"], r["angle"], r["theme"], c["id"]))


def _level(level: int | None) -> int:
    if level is not None:
        return level
    try:
        return goal.pace()["level"]
    except Exception as e:
        log.warning("Goal pace unavailable, planning at level 0: %s", e)
        return 0


def plan_month(year: int, month: int, replan_from: date | None = None, level: int | None = None) -> list[dict]:
    """(Re)plan a month. Slots on/after replan_from (default: the later of the 1st and today) that are still
    'planned' are replaced; anything being made, awaiting approval, approved, posted, skipped or failed stays.
    Returns every slot of the month, by date and time."""
    first, last = date(year, month, 1), date(year, month, _cal.monthrange(year, month)[1])
    start = max(first, replan_from or _today())
    lv = _level(level)
    p = prefs()
    with connect() as db:
        ensure_tables(db)
        db.execute("DELETE FROM calendar WHERE date>=? AND date<=? AND status='planned'", (start.isoformat(), last.isoformat()))
        kept = [dict(r) for r in db.execute("SELECT * FROM calendar WHERE date>=? AND date<=?", (start.isoformat(), last.isoformat()))]
    days = [start + timedelta(days=i) for i in range((last - start).days + 1)] if start <= last else []
    slots = _skeleton(days, lv, kept, p)
    _fill_topics([s for s in slots if s["format"] == "reel"], lv)
    _insert(slots)
    with connect() as db:
        kv_set(db, "planner_level", str(lv))
    log.info("Planned %d slot(s) for %d-%02d at level %d", len(slots), year, month, lv)
    return month_slots(year, month)


def replan(today: date | None = None, level: int | None = None) -> list[dict]:
    """Weekly: keep what's in progress or done, re-plan every future 'planned' slot (from tomorrow) with fresh
    analytics and pace. Also re-plans next month if it is already on the calendar. Returns the re-planned slots."""
    today = today or _today()
    start = today + timedelta(days=1)
    lv = _level(level)
    out = plan_month(start.year, start.month, replan_from=start, level=lv)
    nxt = date(start.year + (start.month == 12), start.month % 12 + 1, 1)
    if _rows("SELECT 1 FROM calendar WHERE date>=? LIMIT 1", (nxt.isoformat(),)):
        out += plan_month(nxt.year, nxt.month, replan_from=nxt, level=lv)
    return [s for s in out if s["date"] >= start.isoformat()]


def month_slots(year: int, month: int) -> list[dict]:
    a, b = date(year, month, 1), date(year, month, _cal.monthrange(year, month)[1])
    return _rows("SELECT * FROM calendar WHERE date>=? AND date<=? ORDER BY date, slot_time, id", (a.isoformat(), b.isoformat()))


def today(day: date | None = None) -> list[dict]:
    return _rows("SELECT * FROM calendar WHERE date=? ORDER BY slot_time, id", ((day or _today()).isoformat(),))


def _make_date(s: dict, by_id: dict[int, dict]) -> date:
    """The 06:00 run that makes a slot: same day, or the day before for morning reels and for carousels
    (a carousel is made in the same batch as the reel it repurposes)."""
    d = date.fromisoformat(s["date"])
    if s["format"] == "carousel":
        return d - timedelta(days=1)
    src = by_id.get(s["source_id"]) if s["format"] == "story" else s
    t = (src or s)["slot_time"]
    return d - timedelta(days=1) if t < opts()["make_ahead_before"] else d


def due_to_make(at: datetime | None = None) -> list[dict]:
    """'planned' slots whose make day has come and whose time hasn't passed: reels first, then carousels,
    then stories. Make them all in the 06:00 run and send one approval batch."""
    at = at or datetime.now(timezone.utc)
    local = at.astimezone(_tz()).date()
    rows = _rows("SELECT * FROM calendar WHERE date>=? AND date<=? ORDER BY date, slot_time, id",
                 ((local - timedelta(days=1)).isoformat(), (local + timedelta(days=2)).isoformat()))
    by_id = {r["id"]: r for r in rows}
    out = []
    for r in rows:
        if r["status"] != "planned" or slot_due_utc(r) <= at or _make_date(r, by_id) > local:
            continue
        src = by_id.get(r["source_id"]) if r["source_id"] else None
        out.append({**r, "make_date": _make_date(r, by_id).isoformat(), "source_reel_id": src["reel_id"] if src else None})
    out = _worth_making(out, rows)
    return sorted(out, key=lambda r: (FORMATS.index(r["format"]), r["date"], r["slot_time"]))


def reels_waiting() -> int:
    """Finished reels not posted yet (approved, or waiting for his OK)."""
    with connect() as db:
        return db.execute("SELECT COUNT(*) FROM reels WHERE parent_id IS NULL AND status IN "
                          "('approved','awaiting_approval','needs_review')").fetchone()[0]


def _worth_making(due: list[dict], rows: list[dict]) -> list[dict]:
    """Owner, 29 Dec: no new reels while more than `max_waiting_reels` are waiting, and one strong reel a day."""
    o = opts()
    cap, per_day = o.get("max_waiting_reels"), o.get("max_reels_day")
    if cap is not None and reels_waiting() > int(cap):
        return [r for r in due if r["format"] != "reel"]
    if per_day is None:
        return due
    made = {}
    for r in rows:
        if r["format"] == "reel" and r["reel_id"]:
            made[r["date"]] = made.get(r["date"], 0) + 1
    out = []
    for r in due:
        if r["format"] == "reel":
            if made.get(r["date"], 0) >= int(per_day):
                continue
            made[r["date"]] = made.get(r["date"], 0) + 1
        out.append(r)
    return out


def topic_for(slot: dict) -> str | None:
    """Topic string for ceo.daily(topic=...); None = let strategy pick from fresh research."""
    if not slot.get("topic"):
        return None
    return slot["topic"] + (f". Angle: {slot['angle']}" if slot.get("angle") else "")


# ---------------------------------------------------------------- statuses

def link_slot(slot_id: int, reel_id: int | None = None, extra_id: int | None = None, status: str | None = None) -> dict:
    """Attach made content to a slot. Default status 'making'. Linking a reel also pins the slot's theme
    (produce.pick_theme keeps an existing production_json theme) and marks the calendar's idea as planned."""
    s = get(slot_id)
    if not s:
        raise ValueError(f"calendar slot {slot_id} not found")
    status = status or ("making" if (reel_id or extra_id) and s["status"] == "planned" else s["status"])
    if status not in STATUSES:
        raise ValueError(f"bad status {status}")
    cols: dict = {"status": status}
    if reel_id is not None:
        cols["reel_id"] = reel_id
    if extra_id is not None:
        cols["extra_id"] = extra_id
    _update(slot_id, **cols)
    with connect() as db:
        if reel_id is not None and s["format"] == "reel":
            if s["theme"]:
                db.execute("UPDATE reels SET production_json=? WHERE id=? AND (production_json IS NULL OR production_json='')",
                           (json.dumps({"theme": s["theme"]}), reel_id))
            if s["idea_id"]:
                db.execute("UPDATE content_map SET status='planned', updated_at=? WHERE id=? AND status='idea'", (now(), s["idea_id"]))
            db.execute("UPDATE calendar SET reel_id=? WHERE source_id=? AND reel_id IS NULL", (reel_id, slot_id))
    return get(slot_id)


REEL_MAP = {"planned": "making", "scripted": "making", "needs_review": "awaiting_approval", "rendered": "making",
            "awaiting_approval": "awaiting_approval", "approved": "approved", "posted": "posted", "rejected": "skipped", "retired": "skipped", "post_failed": "failed"}
EXTRA_MAP = {"planned": "making", "rendered": "making", "awaiting_approval": "awaiting_approval",
             "approved": "approved", "posted": "posted", "rejected": "skipped", "retired": "skipped", "failed": "failed"}


def sync_statuses(at: datetime | None = None, grace_hours: float = 6) -> list[dict]:
    """Mirror reels/extras statuses into the calendar, auto-link extras made from a slot's reel, and mark
    slots that passed `grace_hours` ago without content as skipped. Returns [{id, from, to}] changes."""
    at = at or datetime.now(timezone.utc)
    changes = []
    with connect() as db:
        ensure_tables(db)
        has_extras = bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='extras'").fetchone())
        slots = [dict(r) for r in db.execute("SELECT * FROM calendar WHERE status NOT IN ('posted','skipped') ORDER BY id")]
        by_id = {s["id"]: s for s in slots}
        linked = {r[0] for r in db.execute("SELECT extra_id FROM calendar WHERE extra_id IS NOT NULL")}
        for s in slots:
            new = s["status"]
            if s["format"] == "reel" and s["reel_id"]:
                r = db.execute("SELECT status FROM reels WHERE id=?", (s["reel_id"],)).fetchone()
                new = REEL_MAP.get(r["status"], new) if r else new
            elif s["format"] != "reel" and has_extras:
                if not s["extra_id"] and s["source_id"]:
                    src = by_id.get(s["source_id"]) or dict(db.execute("SELECT * FROM calendar WHERE id=?", (s["source_id"],)).fetchone() or {})
                    if src.get("reel_id"):
                        x = db.execute("SELECT id FROM extras WHERE reel_id=? AND kind=? ORDER BY id DESC LIMIT 1",
                                       (src["reel_id"], s["format"])).fetchone()
                        if x and x["id"] not in linked:
                            s["extra_id"] = x["id"]
                            linked.add(x["id"])
                            db.execute("UPDATE calendar SET extra_id=?, updated_at=? WHERE id=?", (x["id"], now(), s["id"]))
                if s["extra_id"]:
                    x = db.execute("SELECT status FROM extras WHERE id=?", (s["extra_id"],)).fetchone()
                    new = EXTRA_MAP.get(x["status"], new) if x else new
            if new == "planned" and slot_due_utc(s) < at - timedelta(hours=grace_hours):
                new = "skipped"
                db.execute("UPDATE calendar SET notes=? WHERE id=?", ("missed: nothing was made for this slot", s["id"]))
            if new != s["status"]:
                db.execute("UPDATE calendar SET status=?, updated_at=? WHERE id=?", (new, now(), s["id"]))
                changes.append({"id": s["id"], "from": s["status"], "to": new})
    return changes


# ---------------------------------------------------------------- self-correction

def _group(reels: list[dict], key) -> dict:
    g: dict = {}
    for r in reels:
        for k in key(r):
            if k is not None:
                g.setdefault(k, []).append(r["ratio"])
    return g


def corrections() -> list[str]:
    """Turn analytics into bounded setting/plan changes, store them in kv planner_prefs, apply them to future
    planned slots, and return human lines for Telegram. Changes nothing below `min_reels_to_correct` judged reels."""
    o = opts()
    try:
        reels = [r for r in analytics.performance(min_hours=analytics._cfg().get("collect_after_hours", 48))
                 if r.get("ratio") is not None]
    except Exception as e:
        log.warning("Corrections skipped, analytics unavailable: %s", e)
        return []
    if len(reels) < int(o["min_reels_to_correct"]):
        return []
    p, lines = prefs(), []
    old = json.dumps(p, sort_keys=True)

    # 1) theme: bias 2:1 toward a clear winner, never drop the other theme
    th = analytics.theme_averages(reels)
    lt, dk = th.get("light"), th.get("dark")
    pattern = p.get("theme_pattern") or ["light", "dark"]
    if lt and dk and min(lt["reels"], dk["reels"]) >= int(o["theme_min_each"]):
        hi, lo = ("light", "dark") if lt["avg_score"] >= dk["avg_score"] else ("dark", "light")
        a, b = th[hi]["avg_score"], th[lo]["avg_score"]
        if b > 0 and a / b - 1 > float(o["theme_margin"]):
            want = [hi, hi, lo]
            if pattern != want:
                lines.append(f"🔧 Biasing toward the {hi} theme (2 {hi} : 1 {lo}): {hi} averages score {a} vs {b} "
                             f"over {th[hi]['reels']}+{th[lo]['reels']} reels (+{round((a / b - 1) * 100)}%).")
            p["theme_pattern"] = want
        elif pattern != ["light", "dark"]:
            p["theme_pattern"] = ["light", "dark"]
            lines.append(f"🔧 Back to alternating light/dark: the gap closed (light {lt['avg_score']} vs dark {dk['avg_score']}).")

    # 2) posting hour: move the main reel slot when one hour clearly wins
    cur = p.get("reel_time") or o["reel_time"]
    by_hour = {h: v for h, v in _group(reels, lambda r: [r.get("hour_ist")]).items() if len(v) >= int(o["hour_min_reels"])}
    if len(by_hour) >= 2:
        avg = {h: statistics.mean(v) for h, v in by_hour.items()}
        best = max(avg, key=avg.get)
        recent = sorted(reels, key=lambda r: r["posted_at"] or "")[-max(12, int(o["top_n"]) * 3):]
        top = sorted(recent, key=lambda r: r["ratio"], reverse=True)[:int(o["top_n"])]
        hits = sum(1 for r in top if r.get("hour_ist") == best)
        cur_h = _hm(cur)[0]
        others = [x for h, x in avg.items() if h != best]
        base = avg.get(cur_h, statistics.mean(others) if others else 0)
        lo_h, hi_h = o["allowed_hours"]
        if (best != cur_h and lo_h <= best <= hi_h and hits >= int(o["top_hits"]) and base > 0
                and avg[best] / base - 1 > float(o["hour_margin"])):
            p["reel_time"] = f"{best:02d}:00"
            lines.append(f"🔧 Moving reels to {best:02d}:00: {hits} of the last {len(top)} top reels posted then "
                         f"(avg {avg[best]:.1f}x our median vs {base:.1f}x at {cur}).")

    # 3) visual types and hook types: prefer / avoid notes for the script prompt
    n = int(o["feature_min_reels"])
    for key, label, fn in (("visuals", "visual type", lambda r: list(dict.fromkeys(r.get("visuals") or []))),
                           ("hook_types", "hook type", lambda r: [r.get("hook_type")])):
        groups = {k: v for k, v in _group(reels, fn).items() if len(v) >= n}
        avoid = sorted(k for k, v in groups.items() if statistics.mean(v) < float(o["weak_ratio"]))
        prefer = sorted(k for k, v in groups.items() if statistics.mean(v) > float(o["strong_ratio"]))
        for k in set(avoid) - set(p.get(f"avoid_{key}") or []):
            lines.append(f"🔧 Using fewer '{k}' {label}s: {len(groups[k])} reels with it average {statistics.mean(groups[k]):.2f}x our median.")
        for k in set(prefer) - set(p.get(f"prefer_{key}") or []):
            lines.append(f"🔧 Using more '{k}' {label}s: {len(groups[k])} reels with it average {statistics.mean(groups[k]):.2f}x our median.")
        p[f"avoid_{key}"], p[f"prefer_{key}"] = avoid, prefer

    # 4) topic words that keep over-performing (strategy / planner prompt only)
    try:
        words = analytics.topic_boosts().get("words", [])[:6]
    except Exception:
        words = []
    if words and words != p.get("prefer_topic_words"):
        lines.append("🔧 Doubling down on topics around: " + ", ".join(words) + ".")
    p["prefer_topic_words"] = words

    if json.dumps(p, sort_keys=True) != old:
        _save_prefs(p)
        moved = apply_prefs_to_future(p)
        if moved:
            lines.append(f"🗓 Updated {moved} upcoming calendar slot(s) to match.")
    return lines


def apply_prefs_to_future(p: dict | None = None, after: date | None = None) -> int:
    """Re-time and re-theme 'planned' reel slots (and their stories) after `after` (default today). Returns slots changed."""
    p = p if p is not None else prefs()
    after = after or _today()
    o, ex = opts(), extras_opts()
    rows = _rows("SELECT * FROM calendar WHERE date>? AND status='planned' ORDER BY date, slot_time, id", (after.isoformat(),))
    reels = [r for r in rows if r["format"] == "reel"]
    if not reels:
        return 0
    try:
        level = int(_rows("SELECT value FROM kv WHERE key='planner_level'")[0]["value"])
    except (IndexError, ValueError):
        level = 0
    cycle = _theme_cycle(_last_theme(date.fromisoformat(reels[0]["date"])), p.get("theme_pattern") or ["light", "dark"])
    changed = 0
    by_day: dict[str, list[dict]] = {}
    for r in reels:
        by_day.setdefault(r["date"], []).append(r)
    for d, rs in by_day.items():
        times = reel_times(level, p)
        for i, r in enumerate(rs):
            t = r["slot_time"] if (r["notes"] or "").startswith("posting-time test") or i >= len(times) else times[i]
            theme = next(cycle)
            if (t, theme) != (r["slot_time"], r["theme"]):
                _update(r["id"], slot_time=t, theme=theme)
                changed += 1
            for st in (x for x in rows if x["format"] == "story" and x["source_id"] == r["id"]):
                _update(st["id"], slot_time=_add_min(t, int(ex["story_delay_min"])), theme=theme)
    return changed


def prompt_notes(p: dict | None = None) -> str:
    """Short text the lead can append to the script/strategy prompt ('' when there is nothing yet)."""
    p = p if p is not None else prefs()
    parts = []
    for key, label in (("prefer_visuals", "Prefer these visual types"), ("avoid_visuals", "Avoid these visual types"),
                       ("prefer_hook_types", "Prefer these hook types"), ("avoid_hook_types", "Avoid these hook types"),
                       ("prefer_topic_words", "Topics around these words over-performed")):
        if p.get(key):
            parts.append(f"{label}: {', '.join(p[key])}.")
    return " ".join(parts)


# ---------------------------------------------------------------- views

def week_text(start: date | None = None) -> str:
    """Plain-text 7-day view for the Telegram /calendar command."""
    start = start or _today()
    end = start + timedelta(days=6)
    rows = _rows("SELECT * FROM calendar WHERE date>=? AND date<=? ORDER BY date, slot_time, id", (start.isoformat(), end.isoformat()))
    lines = [f"🗓 Calendar {start:%a %d %b} – {end:%a %d %b}"]
    if not rows:
        return lines[0] + "\nNothing planned yet. Diablo plans the month on the 25th and re-plans every Sunday."
    for i in range(7):
        d = (start + timedelta(days=i)).isoformat()
        day = [r for r in rows if r["date"] == d]
        lines.append(f"\n{date.fromisoformat(d):%a %d %b}" + ("" if day else ": nothing planned"))
        for r in day:
            theme = {"light": " ☀️", "dark": " 🌙"}.get(r["theme"] or "", "") if r["format"] == "reel" else ""
            plats = "+".join("IG" if x == "instagram" else "YT" if x == "youtube" else x for x in (r["platforms"] or "").split(",") if x)
            topic = r["topic"] or "topic picked on the day"
            lines.append(f"  {r['slot_time']} {FORMAT_ICON[r['format']]} {r['format'].title()}{theme} {plats} · "
                         f"{topic[:60]} · {STATUS_ICON.get(r['status'], '')} {r['status'].replace('_', ' ')}")
    return "\n".join(lines)


def _font(name: str, size: int, weight: str | None = None):
    from PIL import ImageFont

    try:
        f = ImageFont.truetype(str(FONTS / name), size)
        if weight:
            try:
                f.set_variation_by_name(weight)
            except Exception:
                pass
        return f
    except OSError:
        return ImageFont.load_default()


def month_image(year: int, month: int, out: Path | None = None) -> Path:
    """1080x1350 PNG month grid in the brand style: chips R (reel), C (carousel), S (story), ✓ when posted."""
    from PIL import Image, ImageDraw

    CREAM, INK, PINK, MINT, MUTED = "#F6F4EE", "#0A0A0A", "#FF3D7F", "#3DFFB3", "#8A877F"
    W, H, M = 1080, 1350, 56
    img = Image.new("RGB", (W, H), CREAM)
    d = ImageDraw.Draw(img)
    title, mono, small = _font("SpaceGrotesk.ttf", 92, "Bold"), _font("JetBrainsMono.ttf", 22), _font("JetBrainsMono.ttf", 18)
    num, chip_f, topic_f = _font("SpaceGrotesk.ttf", 30, "Bold"), _font("JetBrainsMono.ttf", 17), _font("SpaceGrotesk.ttf", 15, "Medium")
    slots = month_slots(year, month)
    by_day: dict[int, list[dict]] = {}
    for s in slots:
        by_day.setdefault(date.fromisoformat(s["date"]).day, []).append(s)

    d.text((M, 48), "@" + settings()["brand"].get("instagram", "letagentswork") + " · CONTENT CALENDAR", font=mono, fill=INK)
    d.text((M, 84), _cal.month_name[month].upper(), font=title, fill=INK)
    tw = d.textlength(_cal.month_name[month].upper(), font=title)
    d.text((M + tw + 18, 84 + 92 - 58), str(year), font=_font("SpaceGrotesk.ttf", 44, "Bold"), fill=PINK)
    counts = {f: sum(1 for s in slots if s["format"] == f) for f in FORMATS}
    posted = sum(1 for s in slots if s["status"] == "posted")
    d.text((M, 200), f"{counts['reel']} reels · {counts['carousel']} carousels · {counts['story']} stories · {posted} posted",
           font=mono, fill=INK)

    top, gap, cols = 262, 8, 7
    cw = (W - 2 * M - gap * (cols - 1)) / cols
    for i, wd in enumerate(["MON", "TUE", "WED", "THU", "FRI", "SAT", "SUN"]):
        d.text((M + i * (cw + gap) + 8, top), wd, font=small, fill=MUTED if i < 5 else PINK)
    weeks = _cal.Calendar(firstweekday=0).monthdayscalendar(year, month)
    grid_top, grid_bottom = top + 34, H - 128
    ch = (grid_bottom - grid_top - gap * (len(weeks) - 1)) / len(weeks)
    today_d = _today()
    colors = {"reel": (PINK, INK), "carousel": (MINT, INK), "story": (INK, CREAM)}
    for wi, week in enumerate(weeks):
        for di, day in enumerate(week):
            x0, y0 = M + di * (cw + gap), grid_top + wi * (ch + gap)
            x1, y1 = x0 + cw, y0 + ch
            if not day:
                continue
            is_today = date(year, month, day) == today_d
            d.rounded_rectangle((x0, y0, x1, y1), radius=14, fill="#FFFFFF" if not is_today else "#FFF0F5",
                                outline=INK, width=3 if is_today else 2)
            d.text((x0 + 10, y0 + 6), str(day), font=num, fill=INK)
            items = sorted(by_day.get(day, []), key=lambda s: (s["slot_time"], FORMATS.index(s["format"])))
            cx, cy, chip_h = x0 + 10, y0 + 48, 26
            for s in items:
                label = s["format"][0].upper()
                done = s["status"] == "posted"
                wchip = 26 + (20 if done else 0)
                if cx + wchip > x1 - 8:
                    cx, cy = x0 + 10, cy + chip_h + 5
                bg, fg = colors[s["format"]]
                if s["status"] in ("skipped", "failed"):
                    bg, fg = "#DDDAD2", MUTED
                d.rounded_rectangle((cx, cy, cx + wchip, cy + chip_h), radius=7, fill=bg, outline=INK, width=2)
                d.text((cx + 8, cy + 3), label, font=chip_f, fill=fg)
                if done:
                    _check(d, cx + 24, cy + 7, fg)
                cx += wchip + 5
            reel = next((s for s in items if s["format"] == "reel" and s["topic"]), None)
            if reel:
                _wrap(d, reel["topic"], topic_f, (x0 + 10, cy + chip_h + 8), cw - 18, y1 - 8, MUTED)

    ly = H - 96
    lx = M
    for f, text in (("reel", "Reel · IG + YT Shorts"), ("carousel", "Carousel · IG"), ("story", "Story · IG")):
        bg, fg = colors[f]
        d.rounded_rectangle((lx, ly, lx + 26, ly + 26), radius=7, fill=bg, outline=INK, width=2)
        d.text((lx + 8, ly + 3), f[0].upper(), font=chip_f, fill=fg)
        d.text((lx + 36, ly + 2), text, font=small, fill=INK)
        lx += 36 + d.textlength(text, font=small) + 34
    _check(d, lx, ly + 7, INK)
    d.text((lx + 20, ly + 2), "posted", font=small, fill=INK)
    try:
        line = goal.daily_line(goal.pace()).replace("🎯", "").strip().split(" · ")
        d.text((M, ly + 40), "GOAL " + " · ".join(line[:2]), font=small, fill=MUTED)
    except Exception:
        pass
    out = out or OUT_DIR / f"calendar-{year}-{month:02d}.png"
    out.parent.mkdir(parents=True, exist_ok=True)
    img.save(out, "PNG")
    return out


def _check(d, x: float, y: float, fill: str) -> None:
    """A drawn check mark (the brand fonts have no ✓ glyph)."""
    d.line([(x, y + 6), (x + 5, y + 11), (x + 13, y)], fill=fill, width=3, joint="curve")


def _wrap(d, text: str, font, xy: tuple[float, float], width: float, bottom: float, fill: str) -> None:
    """Word-wrap text into the cell; stop (with an ellipsis) before `bottom`."""
    x, y = xy
    lh = font.size + 4 if hasattr(font, "size") else 18
    line = ""
    for w in text.split():
        trial = f"{line} {w}".strip()
        if d.textlength(trial, font=font) <= width:
            line = trial
            continue
        if y + 2 * lh > bottom:
            last = line or w
            while last and d.textlength(last + "…", font=font) > width:
                last = last[:-1].rstrip()
            d.text((x, y), last + "…", font=font, fill=fill)
            return
        d.text((x, y), line or w, font=font, fill=fill)
        y += lh
        line = w if line else ""
    if line and y + lh <= bottom:
        d.text((x, y), line, font=font, fill=fill)
