"""Today's 10 best leads across every company (owner's list, 29 Dec), by points anyone can check:
WhatsApp mobile 20 · no own website 30 (only a social page 20, a broken or old site 15) · size from the number of Google
reviews up to 25 · how often their business type replies to us up to 25 (0 until that type has enough messages).
The day's list is fixed in the morning, so he can finish it; the numbers are for him only, never in a message."""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone

from . import db, fmt, telegram

N = 10
PER_COMPANY = 4  # so one company with a big pool doesn't take the whole list (the rest is filled by points)


def tag(ref: str) -> str:
    """A lead's short name for a button (refs are long links; Telegram allows 64 bytes)."""
    return hashlib.sha1(ref.encode()).hexdigest()[:12]


def points(x: dict, rates: dict[str, tuple[int, int]]) -> tuple[int, str]:
    """(points, why in plain words). rates = {business type: (replies, messaged)} for this lead's company."""
    from . import leadlist, leadstats

    web, reviews = (x.get("website") or "").lower(), int(x.get("reviews") or 0)
    pts, why = 0, []
    if telegram.wa_link(x.get("phone") or "", "x"):
        pts, why = 20, ["WhatsApp"]
    if not web:
        pts += 30
        why.append("no website")
    elif any(s in web for s in leadlist.SOCIAL):
        pts += 20
        why.append("only a social page")
    elif (x.get("site") or {}).get("status") in ("down", "weak"):
        pts += 15
        why.append("old website")
    size = 25 if reviews >= 200 else 18 if reviews >= 50 else 10 if reviews >= 15 else 0
    pts += size
    if size:
        why.append(f"{reviews} reviews")
    k, n = rates.get(leadlist.btype(x), (0, 0))
    if n >= leadstats.FOCUS_MIN and k:
        pts += round(25 * (k / n) / max(a / b for a, b in rates.values() if b >= leadstats.FOCUS_MIN))
        why.append(f"their type replies ({k} of {n})")
    return pts, " · ".join(why)


def _ranked() -> list[dict]:
    from . import outreach
    from .leadstats import sent_rows

    rates: dict[str, dict[str, tuple[int, int]]] = {}
    for r in sent_rows():
        co = rates.setdefault(r["co"], {})
        k, n = co.get(r["type"], (0, 0))
        co[r["type"]] = (k + r["replied"], n + 1)
    out = []
    for x in outreach.pool():
        pts, why = points(x, rates.get(x.get("co") or "offdefault", {}))
        out.append({**x, "points": pts, "points_why": why})
    return sorted(out, key=lambda x: (-x["points"], -int(x.get("reviews") or 0)))


def today(now: datetime | None = None) -> list[dict]:
    """The day's list, made once: [{"ref", "tag", "name", "co", "type", "points", "why"}]."""
    from . import leadlist

    day = ((now or datetime.now(timezone.utc)) + timedelta(hours=5, minutes=30)).date().isoformat()
    with db.connect() as c:
        kept = json.loads(db.kv_get(c, "lead_best") or "{}")
    if kept.get("day") == day and kept.get("leads"):
        return kept["leads"]
    ranked, picked, per = _ranked(), [], {}
    for x in ranked:
        co = x.get("co") or "offdefault"
        if per.get(co, 0) < PER_COMPANY and len(picked) < N:
            per[co] = per.get(co, 0) + 1
            picked.append(x)
    refs = {x["ref"] for x in picked}
    picked += [x for x in ranked if x["ref"] not in refs][:N - len(picked)]
    leads = [{"ref": x["ref"], "tag": tag(x["ref"]), "name": x.get("name") or "", "co": x.get("co") or "offdefault",
              "type": leadlist.btype(x), "points": x["points"], "why": x["points_why"]}
             for x in sorted(picked, key=lambda x: -x["points"])]
    with db.connect() as c:
        db.kv_set(c, "lead_best", json.dumps({"day": day, "leads": leads}, ensure_ascii=False))
    return leads


def left(now: datetime | None = None) -> list[dict]:
    """The leads of today's list he hasn't handled yet, as full pool leads in the list's order."""
    from . import outreach

    pool = {x["ref"]: x for x in outreach.pool()}
    return [pool[x["ref"]] for x in today(now) if x["ref"] in pool]


def screen(now: datetime | None = None) -> str:
    """/lead best: the 10 on one screen, a numbered button opens each."""
    from . import outreach

    best = today(now)
    if not best:
        return "⭐ No unsent WhatsApp leads left. Send /leads <city> and I'll search Google Maps for more."
    e, open_ = fmt.esc, {x["ref"] for x in left(now)}
    lines = [f"<b>⭐ Today's best {len(best)}</b> ({len(best) - len(open_)} done)", ""]
    for i, x in enumerate(best, 1):
        lines.append(f"{i}. {'' if x['ref'] in open_ else '✅ '}<b>{e(x['name'][:40])}</b> · {e(outreach._co_name(x['co']))}\n"
                     f"   {x['points']} points: {e(x['why'])}")
    lines += ["", "<i>Points, for you only: WhatsApp 20, no website 30, size up to 25, how often their type replies up to "
                  "25.</i>" if open_ else "All done. Send /lead for more."]
    nums = [(str(i), f"lead:open:{x['tag']}") for i, x in enumerate(best, 1) if x["ref"] in open_]
    telegram.send(fmt.Html("\n".join(lines)), buttons=[nums[i:i + 5] for i in range(0, len(nums), 5)]
                  or [[("📋 My leads", "lead:board")]])
    return ""


def open_(t: str) -> str:
    """His tap on a number: that lead's card. After Sent or Skip the next one of the list follows."""
    from . import outreach

    x = next((x for x in today() if x["tag"] == t), None)
    if not x:
        return "⭐ That list is from another day. Send /lead best for today's."
    if not any(y["ref"] == x["ref"] for y in left()):
        return f"👍 Already done: {x['name']}."
    return outreach.serve("best", ref=x["ref"])


def task(now: datetime) -> int:
    from . import digest

    n = len(left(now))
    if n:
        digest.task("best10", f"Message today's {n} best lead{'s' if n != 1 else ''}, messages ready", 60, [("⭐ Show them", "lead:best")])
    return bool(n)
