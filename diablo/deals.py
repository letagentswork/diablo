"""The road from "they replied" to "they paid" (owner's list, 29 Dec): replied -> call -> proposal -> paid.

A lead keeps its stage (replied = open, won = paid, lost = closed), so nothing that counts leads changes. The step and its
dates live in one row per deal, kv `deal:<lead ref>`: a new email from the lead rewrites the lead's own details, never this.
An amount is only ever what he typed."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import db, fmt, telegram

STEPS = {"replied": "Replied", "call": "Call booked", "proposal": "Proposal sent", "paid": "Paid"}
STUCK_DAYS = 3
SHOW = 8


def get(x: dict) -> dict:
    """{"step", "at": {step: when}, "amount"} for a lead row."""
    with db.connect() as c:
        d = json.loads(db.kv_get(c, f"deal:{x['ref']}") or "{}")
    return {"step": d.get("step") or "replied", "at": d.get("at") or {}, "amount": d.get("amount") or ""}


def _put(x: dict, d: dict) -> None:
    with db.connect() as c:
        db.kv_set(c, f"deal:{x['ref']}", json.dumps(d, ensure_ascii=False))


def move(x: dict, step: str) -> None:
    d = get(x)
    _put(x, {**d, "step": step, "at": {**d["at"], step: db.now()}})


def days(x: dict, d: dict, now: datetime) -> int:
    since = d["at"].get(d["step"]) or json.loads(x.get("detail") or "{}").get("replied_at") or x["updated_at"]
    return max(0, (now - datetime.fromisoformat(since)).days)


def open_deals(now: datetime) -> list[tuple[dict, dict, int]]:
    """(lead, deal, days in this step), the longest wait first."""
    from . import outreach

    return sorted(((x, d, days(x, d, now)) for x in outreach.waiting() for d in [get(x)]), key=lambda t: -t[2])


def next_step(x: dict, d: dict) -> tuple[str, list]:
    """(what to do next, its buttons)."""
    from . import outreach

    i, name = x["id"], (x.get("name") or "lead")[:18]
    if d["step"] == "proposal":
        return "ask if they have questions, then get paid", [(f"💰 {name} paid", f"lead:won:{i}")]
    if d["step"] == "call":
        return "hold the call, then send the proposal", [(f"📄 Proposal: {name}", f"lead:proposal:{i}"), ("✅ Sent it", f"lead:propsent:{i}")]
    if outreach.unanswered(x):
        return "answer them", [(f"💬 Answer {name}", f"lead:details:{i}")]
    return "book a call", [(f"📞 Call booked: {name}", f"lead:call:{i}")]


def screen(now: datetime | None = None) -> str:
    """/deals: every open deal, its step, the days in it and the one next thing to do."""
    from . import outreach

    now, e = now or datetime.now(timezone.utc), fmt.esc
    deals = open_deals(now)
    with db.connect() as c:
        won = c.execute("SELECT COUNT(*) FROM leads WHERE agent=? AND stage='won'", (outreach.AGENT,)).fetchone()[0]
    count = {s: sum(d["step"] == s for _, d, _ in deals) for s in STEPS}
    lines = ["<b>💼 Your deals</b>", " → ".join(f"{label} {won if s == 'paid' else count[s]}" for s, label in STEPS.items()), ""]
    buttons = []
    for x, d, n in deals[:SHOW]:
        what, row = next_step(x, d)
        co = json.loads(x.get("detail") or "{}").get("co") or "offdefault"
        lines += [f"<b>{e(x.get('name') or '')}</b> · {e(outreach._co_name(co))}" + (f" · {e(d['amount'])}" if d["amount"] else ""),
                  f"{'⚠️ ' if n >= STUCK_DAYS else ''}{STEPS[d['step']]}, {n} day{'s' if n != 1 else ''}. Next: {what}", ""]
        buttons.append(row + [("❌ Close", f"lead:lost:{x['id']}")])
    if len(deals) > SHOW:
        lines.append(f"and {len(deals) - SHOW} more, newest last")
    if not deals:
        lines.append("No open deals. A lead lands here when you tap \"They replied\".")
    lines.append("<i>Add an amount in your words: /deals name: amount</i>")
    telegram.send(fmt.Html("\n".join(lines)), buttons=buttons + [[("📋 My leads", "lead:board")]])
    return ""


def named(text: str) -> list[dict]:
    """Leads whose name matches these words exactly or in part, open deals first. Never a guess: [] when none does."""
    from . import outreach
    from .money import ledger

    want = " ".join(text.lower().split())
    if len(want) < 3:
        return []
    with db.connect() as c:
        ledger.ensure_tables(c)
        rows = [dict(r) for r in c.execute(
            f"SELECT * FROM leads WHERE agent=? AND stage IN ({','.join('?' * len(outreach.MESSAGED))}) ORDER BY updated_at DESC",
            (outreach.AGENT, *outreach.MESSAGED))]
    hits = [x for x in rows if want in " ".join(str(x.get("name") or "").lower().split())]
    same = [x for x in hits if " ".join(str(x["name"]).lower().split()) == want]
    return same or sorted(hits, key=lambda x: x["stage"] != "replied")


def command(arg: str) -> str:
    """/deals -> the screen. /deals <lead name>: <amount in his words> -> that deal's amount."""
    name, sep, amount = (p.strip() for p in arg.partition(":"))
    if not name:
        return screen()
    hits = [x for x in named(name) if x["stage"] == "replied"]
    if not hits:
        return f"💼 No open deal called \"{name}\". Send /deals to see them all."
    if len(hits) > 1:
        return "💼 Which one? " + ", ".join(x["name"] for x in hits[:5]) + ". Send /deals with the full name."
    if not sep or not amount:
        return f"💼 To set the amount: /deals {hits[0]['name']}: your amount"
    _put(hits[0], {**get(hits[0]), "amount": " ".join(amount.split())[:60]})
    return f"💼 {hits[0]['name']}: {amount[:60]}. Saved."


def tap(verb: str, x: dict) -> str:
    """The step buttons: call | propsent."""
    from . import outreach

    step = {"call": "call", "propsent": "proposal"}[verb]
    name, order = x.get("name"), list(STEPS)
    if x["stage"] in ("won", "lost"):
        return f"💼 {name} is already closed ({'paid' if x['stage'] == 'won' else 'not interested'})."
    if x["stage"] == "replied" and order.index(get(x)["step"]) >= order.index(step):
        return f"👍 Already logged for {name}."
    move(x, step)
    outreach._stage(x["id"], "replied", answered_at=db.now())  # he spoke to them: no "answer them" reminders
    telegram.send(f"💼 {name}: {STEPS[step].lower()}. " + (
        "Read the brief before you call; after it, send them a proposal." if step == "call" else "I remind you if nothing happens in 3 days."),
        buttons=([[("📋 Call brief", f"lead:brief:{x['id']}")]] if step == "call" else [])
        + [next_step(x, get(x))[1], [("💼 All deals", "lead:deals")]])
    return ""


def task(now: datetime) -> int:
    """Deals that stand still: at most 3 of the morning's task candidates."""
    from . import digest, outreach

    # a lead he still has to answer is already the day's first task
    stuck = [t for t in open_deals(now) if t[2] >= STUCK_DAYS and not (t[1]["step"] == "replied" and outreach.unanswered(t[0]))][:3]
    for x, d, n in stuck:
        what, row = next_step(x, d)
        digest.task(f"deal:{x['id']}", f"{x['name']} has been at \"{STEPS[d['step']].lower()}\" for {n} days: {what}",
                    {"replied": 80, "call": 85, "proposal": 90}[d["step"]], row)
    return len(stuck)
