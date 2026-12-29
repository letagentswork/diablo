"""Special offers with an end date (owner, 29 Dec: the Christmas offer was still going out after Christmas).
Only the owner sets one: /offer <company> until <YYYY-MM-DD> <the offer in his words>. It is added to follow-ups while
it runs and stops by itself the day after. Never in a first message."""
from __future__ import annotations

import json
import re
from datetime import date, datetime
from zoneinfo import ZoneInfo

from . import db

OLD = re.compile(r"christmas", re.I)  # the offer that was written into stored follow-ups in December
OLD_REST = re.compile(r"christmas|25\s?k\b|reply \*?yes\b|\bfree demo\b", re.I)


def _today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


def _get(co: str) -> dict:
    with db.connect() as c:
        return json.loads(db.kv_get(c, f"offer:{co}") or "{}")


def active(co: str, today: date | None = None) -> str:
    """The company's running offer in his words, '' when there is none or it has ended."""
    o = _get(co)
    return o["text"] if o.get("text") and o.get("until", "") >= (today or _today()).isoformat() else ""


def clean(text: str) -> str:
    """Take the ended Christmas offer out of a follow-up written while it ran."""
    if not OLD.search(text or ""):
        return text or ""
    out = []
    for line in text.split("\n"):
        out.append(" ".join(s for s in re.split(r"(?<=[.!?])\s+", line) if not OLD_REST.search(s)))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).replace("🎄", "").strip()


def command(arg: str) -> str:
    from . import companies

    names = {c["id"]: c["name"] for c in companies.all()}
    word, _, rest = arg.strip().partition(" ")
    use = "Use: /offer offdefault until 2027-01-31 <the offer in your words>, or /offer offdefault off"
    if not word:
        on = [f"• {names[co]}: {active(co)} (until {_get(co)['until']})" for co in names if active(co)]
        return ("🏷 Offers running now:\n" + "\n".join(on) if on else "🏷 No offer is running.") + "\n\n" + use
    c = companies.find(word)
    if not c:
        return "I don't know that company. " + use
    if rest.strip().lower() in ("off", "stop", "end"):
        with db.connect() as conn:
            db.kv_set(conn, f"offer:{c['id']}", "{}")
        return f"🏷 {c['name']}'s offer is off."
    m = re.match(r"until\s+(\d{4}-\d{2}-\d{2})\s+(\S.{4,300})$", rest.strip(), re.S | re.I)
    try:
        until = date.fromisoformat(m.group(1)) if m else None
    except ValueError:
        until = None
    if not until or until < _today():
        return "Every offer needs an end date that hasn't passed. " + use
    with db.connect() as conn:
        db.kv_set(conn, f"offer:{c['id']}", json.dumps({"text": m.group(2).strip(), "until": until.isoformat()},
                                                       ensure_ascii=False))
    return f"🏷 {c['name']}'s offer runs until {until:%d %b %Y}, in follow-ups only. It stops by itself after that."
