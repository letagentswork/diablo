"""One morning message with the 3 things worth his time, one evening message with what came of the day (owner's list,
29 Dec). Tasks are counted live from every queue; other agents add theirs with digest.task / digest.note."""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import db, digest, fmt, telegram

log = logging.getLogger("diablo.today")
IST = ZoneInfo("Asia/Kolkata")
EVENING_H = 20
MORE = 5


def _n(n: int, one: str, many: str = "") -> str:
    return f"{n} {one if n == 1 else many or one + 's'}"


def _live() -> list[dict]:
    """What waits for him right now. value = worth of doing it today (100 = a client is waiting)."""
    from . import asks, coldmail as cm, outreach
    from .money import ledger

    def leads():
        hot = [x for x in outreach.waiting() if not outreach._answered(x)]
        return hot and (f"Answer {_n(len(hot), 'lead')} who replied", 100, ("💬 Answer", "lead:board"))

    def hello():
        with db.connect() as c:
            ledger.ensure_tables(c)
            n = c.execute("SELECT COUNT(*) FROM leads WHERE agent=? AND stage='new' AND company='LinkedIn'", (outreach.AGENT,)).fetchone()[0]
        return n and (f"Say hello to {_n(n, 'person', 'people')} who accepted on LinkedIn", 80, ("🤝 Open", "lead:board"))

    def ask():
        n = len(asks.queue()) + bool(asks.current())
        return n and (f"Send your points for a LinkedIn post ({n} waiting)", 70, ("🔥 Open the post", "cm:asknow:x"))

    def mails():
        w = {co: len(cm.waiting(co)) for co in cm.COMPANIES}
        co = max(w, key=w.get)
        return w[co] and (f"Approve {_n(sum(w.values()), 'cold email')}", 65, ("📧 Review", f"cm:next:{co}"))

    def follow():
        n = len([t for t in outreach._due(datetime.now(timezone.utc)) if t[2] < outreach.CLOSE_DAYS])
        return n and (f"Send {_n(min(n, outreach.MAX_REMINDERS), 'follow-up')}", 60, ("🔁 Next follow-up", "lead:fudue"))

    def fresh():
        return outreach.pool() and ("Message 5 new leads", 50, ("🎯 First lead", "lead:next:offdefault"))

    def reels():
        with db.connect() as c:
            n = c.execute("SELECT COUNT(*) FROM reels WHERE status='awaiting_approval' AND parent_id IS NULL").fetchone()[0]
        return n and (f"Look at {_n(n, 'reel')} waiting for your OK", 35, None)

    def oks():
        n = len(ledger.pending_approvals())
        return n and (f"Decide {_n(n, 'approval')}", 40, ("🔎 Review", "dg:review"))

    out = []
    for f in (leads, hello, ask, mails, follow, fresh, reels, oks):
        try:
            got = f()
        except Exception as e:  # noqa: BLE001 - one broken queue never hides the others
            log.warning("Task check %s failed: %s", f.__name__, type(e).__name__)
            continue
        if got:
            out.append({"key": f.__name__, "text": got[0], "value": got[1], "buttons": [got[2]] if got[2] else []})
    return out


def top() -> list[dict]:
    """What to do today, the most useful first. The morning message leads with 3; what other agents asked for never gets
    lost: it follows under "Also today" (their task is handed over once)."""
    live, asked = _live(), digest.take("task")
    first = sorted(live + asked, key=lambda t: -t["value"])[:3]
    return first + [t for t in asked if t not in first][:MORE]


def morning_block(tasks: list[dict]) -> tuple[list[str], list]:
    """(lines, buttons) for the top of the morning message."""
    e = fmt.esc
    lines = ["<b>👉 Your top 3 today</b>" if len(tasks) > 2 else "<b>👉 For you today</b>"]
    each = [f"{k}. {e(t['text'])}" for k, t in enumerate(tasks, 1)]
    lines += each[:3] or ["Nothing needs you. Enjoy the day."]
    if each[3:]:
        lines += ["", "<b>Also today</b>", *each[3:]]
    rows = [[(f"{k}. {b[0]}"[:40] if not i else b[0], b[1]) for i, b in enumerate(t["buttons"][:3])]
            for k, t in enumerate(tasks, 1) if t["buttons"]]
    news = [r["text"] for r in digest.take("morning")]
    if news:
        lines += [str(fmt.fold(f"News ({len(news)})", [e(x) for x in news]))]
    return lines, rows


def results(now: datetime) -> list[str]:
    """What happened today (IST day), counted from the records."""
    from . import linkedin, outreach
    from .money import ledger

    start = now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).isoformat(timespec="seconds")
    day = now.date().isoformat()
    with db.connect() as c:
        ledger.ensure_tables(c)
        rows = [dict(r) for r in c.execute("SELECT stage, detail, updated_at FROM leads WHERE agent=?", (outreach.AGENT,))]
        posted = c.execute("SELECT COUNT(*) FROM reels WHERE posted_at>=? AND parent_id IS NULL", (start,)).fetchone()[0]
        mails = sum(json.loads(v or "0") for (v,) in c.execute("SELECT value FROM kv WHERE key LIKE ?", (f"cm:sent:%:{day}",)))
        try:
            fol = c.execute("SELECT instagram FROM follower_history ORDER BY date DESC LIMIT 2").fetchall()
        except Exception:  # noqa: BLE001 - no history yet
            fol = []
    details = [(r, json.loads(r["detail"] or "{}")) for r in rows]
    sent = sum(str(d.get("sent_at") or "") >= start for _, d in details)
    moved = {s: sum(r["stage"] == s and r["updated_at"] >= start for r in rows) for s in ("replied", "won")}
    try:
        invites = linkedin._invites(now)["days"].get(day, 0)
    except Exception:  # noqa: BLE001
        invites = 0
    out = [x for n, x in ((sent, f"💬 {_n(sent, 'lead')} messaged"), (moved["replied"], f"🔥 {_n(moved['replied'], 'reply', 'replies')}"),
                          (moved["won"], f"🤝 {_n(moved['won'], 'client')} won"), (mails, f"📧 {_n(mails, 'cold email')} sent"),
                          (invites, f"🔗 {_n(invites, 'LinkedIn request')} sent"), (posted, f"🎬 {_n(posted, 'reel')} posted")) if n]
    if len(fol) == 2 and fol[0][0] is not None and fol[1][0] is not None and fol[0][0] != fol[1][0]:
        out.append(f"👥 {fol[0][0] - fol[1][0]:+d} followers ({fol[0][0]})")
    return out


def evening_tick(now: datetime | None = None) -> str:
    """Once a day from 20:00 IST: the day's results and what the agents left for him."""
    now = now or datetime.now(IST)
    day = now.date().isoformat()
    with db.connect() as c:
        if now.hour < EVENING_H or db.kv_get(c, "evening_day") == day:
            return ""
        db.kv_set(c, "evening_day", day)
    got, news = results(now), [r["text"] for r in digest.take("evening")]
    lines = [f"<b>🌙 Today · {now:%a %d %b}</b>", *(got or ["A quiet day: nothing sent, nothing posted."])]
    if news:
        lines += ["", *(f"• {fmt.esc(x)}" for x in news[:4])]
        if len(news) > 4:
            lines.append(str(fmt.fold(f"More ({len(news) - 4})", [fmt.esc(x) for x in news[4:]])))
    first = sorted(_live(), key=lambda t: -t["value"])[:1]
    if first:
        lines += ["", f"👉 Still open: {fmt.esc(first[0]['text'])}"]
    telegram.send(fmt.Html("\n".join(lines)), buttons=[first[0]["buttons"]] if first and first[0]["buttons"] else telegram.MENU)
    return "evening message"
