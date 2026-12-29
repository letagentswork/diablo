"""Two first messages per company, tested on real leads (owner's list, 29 Dec).

A = the message we always sent (for the client-room companies: the one written for that business). B = a genuinely
different opening: it starts with a question about what they'd gain. Leads get A and B in turn (evenly, also between leads
with and without a sample site), kept on the lead as `ab`. A winner needs MIN_EACH messaged on both sides, MIN_REPLIES
replies and under a 5% chance of being luck. It is then proposed; only the owner's tap makes it the one we use."""
from __future__ import annotations

import json
from datetime import datetime, timedelta
from math import comb

from . import db

MIN_EACH = 40
MIN_REPLIES = 5
LUCK = 0.05
NAMES = {"A": "how we help", "B": "a question first"}
ASK_AGAIN_DAYS = 14
SECOND = {
    "offdefault": "Hi {name} team! Quick question: when a customer writes to you after closing time, would you like them to "
                  "get *an answer right away*? I'm Sanjay from Offdefault. I set up a *WhatsApp helper* for local businesses "
                  "that replies, shares your details and *takes the booking or enquiry*. Want to see how it would look for "
                  "{name}? It's a free look, 10 minutes.",
    "stay": "Hi {name} team! Quick question: would you like *more guests to pick your place* when they compare stays online? "
            "I'm Sanjay from StayEdge. We work on the *title, photo order and description* of a listing, so guests see your "
            "best side first. I can send you *one free idea* for your own listing. Shall I share it here?",
    "socialhouse": "Hi {name} team! Quick question: would you like *more people nearby to discover {name} on Instagram*? I'm "
                   "Sanjay from Social House, a small creative studio. We plan and make the *reels, posts and brand look* "
                   "for you. I can send *one free content idea* made for {name}. Shall I share it here?",
    "snout": "Hi {name} team! Quick question: would you like *more pet parents near you to find {name}*? I'm Sanjay from "
             "SnoutSync. We're building a *verified pet network for South India*, so pet parents can find places they can "
             "trust. Shall I tell you how to join the first list?",
}
SECOND_SAMPLE = ("Hi {name} team! Would you like *more people nearby to find you and message you on WhatsApp*? I'm Sanjay "
                 "from Offdefault. Here is a *free sample page* with your name on it: {demo} What would you change first?")


def second(co: str, name: str, demo: str = "") -> str:
    return (SECOND_SAMPLE if demo else SECOND[co]).format(name=name, demo=demo)


def pick(co: str) -> str:
    """The opening he chose for everyone, '' while both are tested."""
    with db.connect() as c:
        return db.kv_get(c, f"ab_pick:{co}") or ""


def assign(co: str, x: dict, demo: str, old: dict) -> str:
    """'A' or 'B' for this lead ('' = not in the test). A card shown again keeps its message."""
    from . import outreach
    from .money import ledger

    if co not in SECOND or co == "offdefault" and x.get("msg"):  # a client-room text would blur Offdefault's A
        return ""
    if old.get("ab") or pick(co):
        return old.get("ab") or pick(co)
    n = {"A": 0, "B": 0}
    with db.connect() as c:
        ledger.ensure_tables(c)
        for (v,) in c.execute(f"SELECT detail FROM leads WHERE agent=? AND kind=? AND stage IN "
                              f"('new',{','.join('?' * len(outreach.MESSAGED))})", (outreach.AGENT, co, *outreach.MESSAGED)):
            d = json.loads(v or "{}")
            if d.get("ab") in n and bool(d.get("demo")) == bool(demo):
                n[d["ab"]] += 1
    return "B" if n["B"] < n["A"] else "A"


def luck(k1: int, n1: int, k2: int, n2: int) -> float:
    """Chance of a gap at least this big if both messages were equally good (Fisher's exact test, two-sided)."""
    k, total = k1 + k2, comb(n1 + n2, k1 + k2)
    p = [comb(n1, i) * comb(n2, k - i) / total for i in range(max(0, k - n2), min(k, n1) + 1)]
    seen = p[k1 - max(0, k - n2)]
    return sum(q for q in p if q <= seen * (1 + 1e-9))


def result(co: str, rows: list[dict]) -> dict:
    """{"A": [replies, messaged], "B": [...], "winner": "" | "A" | "B"} for one company."""
    got = {s: [sum(r["replied"] for r in g), len(g)] for s in "AB"
           for g in [[r for r in rows if r["co"] == co and r["ab"] == s]]}
    (a, na), (b, nb) = got["A"], got["B"]
    win = ""
    if min(na, nb) >= MIN_EACH:
        best = "A" if a * nb > b * na else "B"
        win = best if got[best][0] >= MIN_REPLIES and luck(a, na, b, nb) < LUCK else ""
    return {**got, "winner": win}


def lines(rows: list[dict]) -> tuple[list[str], list]:
    """The test in /lead stats, and the buttons to use a winner (or go back to testing)."""
    from . import outreach

    out, buttons = [], []
    for co in SECOND:
        r, name, now = result(co, rows), outreach._co_name(co), pick(co)
        (a, na), (b, nb) = r["A"], r["B"]
        if not na + nb:
            continue
        out.append(f"• {name}: A {a} of {na}, B {b} of {nb}. " + (
            f"Using {now} for everyone (your choice)" if now else
            f"{r['winner']} gets clearly more replies" if r["winner"] else
            f"Not enough data yet ({min(na, MIN_EACH)} and {min(nb, MIN_EACH)} of {MIN_EACH} each)" if min(na, nb) < MIN_EACH
            else "No clear winner yet, still testing"))
        if now:
            buttons.append([(f"↩️ {name}: test both again", f"lead:ab:{co}-both")])
        elif r["winner"]:
            buttons.append([(f"✅ {name}: use {r['winner']} for everyone", f"lead:ab:{co}-{r['winner']}")])
    return out, buttons


def choose(arg: str) -> str:
    """His tap: lead:ab:<company>-A|B|both."""
    from . import outreach

    co, _, side = arg.partition("-")
    if co not in SECOND or side not in ("A", "B", "both"):
        return "I don't know that message test."
    with db.connect() as c:
        if (db.kv_get(c, f"ab_pick:{co}") or "both") == side:
            return "👍 Already set."
        db.kv_set(c, f"ab_pick:{co}", "" if side == "both" else side)
    name = outreach._co_name(co)
    return (f"🔁 {name}: testing both first messages again." if side == "both" else
            f"✅ {name}: every new lead now gets message {side} ({NAMES[side]}). Change it any time in /lead stats.")


def task(now: datetime) -> int:
    """A winner he hasn't decided on: one of the morning's task candidates, at most every ASK_AGAIN_DAYS."""
    from . import digest, leadstats, outreach

    rows, n = leadstats.sent_rows(), 0
    for co in SECOND:
        r = result(co, rows)
        with db.connect() as c:
            asked = db.kv_get(c, f"ab_asked:{co}") or ""
            if not r["winner"] or pick(co) or asked > (now - timedelta(days=ASK_AGAIN_DAYS)).isoformat():
                continue
            db.kv_set(c, f"ab_asked:{co}", now.isoformat())
        w, (k, m), (k2, m2) = r["winner"], r[r["winner"]], r["B" if r["winner"] == "A" else "A"]
        digest.task(f"ab:{co}", f"{outreach._co_name(co)}: first message {w} ({NAMES[w]}) got {k} replies of {m}, the other "
                                f"{k2} of {m2}. Use {w} for everyone?", 50, [(f"✅ Use {w}", f"lead:ab:{co}-{w}")])
        n += 1
    return n
