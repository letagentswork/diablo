"""Waiting reels that went out of date (owner, 29 Dec): once a week he gets ONE line with "Retire these N". Nothing is
retired without his tap, and Undo puts every one back exactly as it was.

A retired reel has status 'retired'; its unposted story and carousel are parked with it. One kv row per reel,
old_reel:<id> = {batch, reason, state: proposed|retired|keep, prev, extras}. "Keep" = never proposed again."""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import date, datetime, timedelta, timezone

from .. import digest, telegram
from ..db import connect, kv_get, kv_set, now
from . import patterns

WAITING = ("approved", "awaiting_approval", "needs_review")
OLD_DAYS, NEWS_DAYS, WEEK_DAYS = 30, 21, 7
# The day after which it is over. Festivals that move: the latest day they can fall on.
EVENTS = {"Christmas": (12, 25), "New Year": (1, 1), "Republic Day": (1, 26), "Valentine": (2, 14), "Holi": (3, 26),
          "Ugadi": (4, 14), "Independence Day": (8, 15), "Dussehra": (10, 26), "Halloween": (10, 31), "Diwali": (11, 15),
          "Black Friday": (11, 30), "Cyber Monday": (12, 3)}
MONTHS = ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"]
_MONTH = r"(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
NEWS = re.compile(r"\b(just (launched|released|dropped|announced)|breaking|new(ly)? released|launched (today|yesterday)|"
                  r"news|announced|this month)\b", re.I)


def _near(made: date, month: int, day: int) -> date | None:
    """That day of the year, the one closest to when the reel was made."""
    try:
        return min((date(made.year + k, month, day) for k in (-1, 0, 1)), key=lambda d: abs((d - made).days))
    except ValueError:  # 31 Feb
        return None


def text_of(row) -> str:
    r = dict(row)
    plan, s = patterns._json(r.get("plan_json")), patterns._json(r.get("script_json"))
    scenes = [f"{x.get('narration') or ''} {x.get('on_screen_text') or ''}" for x in s.get("scenes") or [] if isinstance(x, dict)]
    return " ".join(str(x or "") for x in (str(plan.get("topic") or "").split(". Angle:")[0], s.get("title"), s.get("hook"),
                                           s.get("caption"), *scenes))


def dated(row, today: date) -> str | None:
    """Why this reel is out of date, in a few plain words, or None."""
    text = text_of(row)
    try:
        made = datetime.fromisoformat(dict(row).get("created_at") or "").date()
    except ValueError:
        made = today
    age = (today - made).days
    for name, (m, d) in EVENTS.items():
        day = _near(made, m, d)
        if re.search(rf"\b{name}\b", text, re.I if " " in name or len(name) > 5 else 0) and today > day + timedelta(days=1):
            return f"about {name}, which is over"
    for a, b, c, d in re.findall(rf"\b{_DAY} {_MONTH}\b|\b{_MONTH} {_DAY}\b", text):
        day = _near(made, MONTHS.index((b or c).lower()) + 1, int(a or d))
        if day and today > day + timedelta(days=2) and age > 2:
            return f"names a date that has passed ({day:%d %b})"
    if any(made.year <= int(y) < today.year for y in re.findall(r"\b(20\d\d)\b", text)):
        return f"talks about {made.year}, last year"
    if age > WEEK_DAYS and re.search(r"\bthis week\b", text, re.I):
        return 'says "this week"'
    if age > NEWS_DAYS and NEWS.search(text):
        return f"news from {age} days ago"
    if age >= OLD_DAYS:
        return f"made {age} days ago"
    return None


def _state(db, rid) -> dict:
    return json.loads(kv_get(db, f"old_reel:{rid}") or "{}")


def _put(db, rid, st: dict) -> None:
    kv_set(db, f"old_reel:{rid}", json.dumps(st, ensure_ascii=False))


def _batch(db, batch: str, state: str) -> dict[int, dict]:
    out = {}
    for k, v in db.execute("SELECT key, value FROM kv WHERE key LIKE 'old_reel:%'"):
        st = json.loads(v)
        if st.get("batch") == batch and st.get("state") == state:
            out[int(k.split(":")[1])] = st
    return dict(sorted(out.items()))


def propose(at: datetime | None = None) -> str | None:
    """Once a week: a task for the morning message with every out-of-date waiting reel. Changes no reel."""
    from . import planner

    at = at or datetime.now(timezone.utc)
    today = at.astimezone(planner._tz()).date()
    batch = f"{today:%G%V}"
    with connect() as db:
        if kv_get(db, "old_reels_asked") == batch:
            return None
        kv_set(db, "old_reels_asked", batch)
        rows = db.execute(f"SELECT * FROM reels WHERE parent_id IS NULL AND status IN ({','.join('?' * len(WAITING))}) "
                          "ORDER BY id", WAITING).fetchall()
        found = {}
        for r in rows:
            why = None if _state(db, r["id"]).get("state") == "keep" else dated(r, today)
            if why:
                found[r["id"]] = why
                _put(db, r["id"], {"batch": batch, "reason": why, "state": "proposed", "at": now()})
    if not found:
        return None
    kinds = Counter("made over a month ago" if w.startswith("made") else "old news" if w.startswith("news") else
                    "about a day or week that has passed" for w in found.values())
    n = len(found)
    digest.task("oldreels", f"{n} waiting reel{'s are' if n > 1 else ' is'} out of date ("
                + ", ".join(f"{c} {k}" for k, c in kinds.most_common()) + "). Retire them so better ones go out? You can undo it.",
                60, [(f"Retire these {n}" if n > 1 else "Retire it", f"rl:retire:{batch}"), ("Show the list", f"rl:oldlist:{batch}")])
    return f"{n} out-of-date reels proposed"


def _title(db, rid) -> str:
    r = db.execute("SELECT plan_json, script_json FROM reels WHERE id=?", (rid,)).fetchone()
    s, p = patterns._json(r["script_json"]), patterns._json(r["plan_json"])
    return str(s.get("title") or p.get("topic") or "Untitled")[:60]


def show(batch: str) -> str | None:
    with connect() as db:
        items = _batch(db, batch, "proposed")
        lines = [f"#{rid} {_title(db, rid)}: {st['reason']}" for rid, st in items.items()]
    if not items:
        return "That list is done already."
    keep = [(f"Keep #{rid}", f"rl:keep:{rid}") for rid in items][:30]
    telegram.send("🗂 Out-of-date reels\n" + "\n".join(lines),
                  buttons=[[(f"Retire these {len(items)}", f"rl:retire:{batch}")]] + [keep[i:i + 3] for i in range(0, len(keep), 3)])
    return None


def keep(rid: str) -> str:
    if not rid.isdigit():
        return "I don't know that reel."
    with connect() as db:
        st = _state(db, rid)
        if st.get("state") != "proposed":
            return f"Reel #{rid} is not on the list any more."
        _put(db, rid, {**st, "state": "keep"})
    return f"👍 Reel #{rid} stays. I won't suggest retiring it again."


def retire(batch: str) -> str | None:
    """His tap: the reels that were on that list and are still waiting."""
    from ..production import carousel

    n = 0
    with connect() as db:
        carousel.ensure_tables(db)
        for rid, st in _batch(db, batch, "proposed").items():
            r = db.execute("SELECT status FROM reels WHERE id=?", (rid,)).fetchone()
            if not r or r["status"] not in WAITING:
                continue  # posted or rejected since the list was made
            extras = {str(x["id"]): x["status"] for x in db.execute(
                "SELECT id, status FROM extras WHERE reel_id=? AND status IN ('approved','awaiting_approval','rendered')", (rid,))}
            _put(db, rid, {**st, "state": "retired", "prev": r["status"], "extras": extras, "at": now()})
            db.execute("UPDATE reels SET status='retired', updated_at=? WHERE id=?", (now(), rid))
            for xid in extras:
                db.execute("UPDATE extras SET status='retired', updated_at=? WHERE id=?", (now(), xid))
            n += 1
    if not n:
        return "Nothing left to retire on that list."
    telegram.send(f"🗂 Retired {n} reel{'s' if n > 1 else ''}. They won't be posted. Nothing was deleted.",
                  buttons=[[(f"Undo: bring {'them' if n > 1 else 'it'} back", f"rl:restore:{batch}")]])
    return None


def restore(batch: str) -> str:
    from . import planner

    n = 0
    with connect() as db:
        planner.ensure_tables(db)
        for rid, st in _batch(db, batch, "retired").items():
            if db.execute("UPDATE reels SET status=?, updated_at=? WHERE id=? AND status='retired'",
                          (st["prev"], now(), rid)).rowcount:
                n += 1
            db.execute("UPDATE calendar SET status=?, updated_at=? WHERE reel_id=? AND format='reel' AND status='skipped'",
                       (planner.REEL_MAP[st["prev"]], now(), rid))
            for xid, prev in (st.get("extras") or {}).items():
                db.execute("UPDATE extras SET status=?, updated_at=? WHERE id=? AND status='retired'", (prev, now(), xid))
                db.execute("UPDATE calendar SET status=?, updated_at=? WHERE extra_id=? AND status='skipped'",
                           (planner.EXTRA_MAP[prev], now(), xid))
            _put(db, rid, {**st, "state": "keep"})  # he wants it: don't suggest it again
    return f"↩️ {n} reel{'s are' if n != 1 else ' is'} back, exactly as before." if n else "Nothing to bring back."
