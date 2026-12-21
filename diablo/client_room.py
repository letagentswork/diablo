"""The client room (alexyc9381/client-room-skill, MIT; installed at .claude/skills/client-room) for every company.

Daily for the companies in DAILY (owner, 4 Dec: clients only for StayEdge and Offdefault, "24/7"), from 11:00 IST,
one company per 30-minute check, or /clients <company> for any company:
  1. The hunt: the skill's four methods (bad reviews / old websites, freelance job posts, new businesses, hiring
     posts), each as real web searches from the company's offer, city and price. Every lead needs a source link.
  2. The secret vote: 12 voters (the skill's 12 Claudes, run as one free call that keeps them separate), each at
     most 5 yes votes; a lead needs 7 of 12 to get out of the room.
  3. The top 3 with their proof and a first message that quotes the exact problem. The owner sends them himself.
Results are the company CRO's work (co_work) and reach the owner on Telegram.
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db, fmt, llm, telegram
from .config import ROOT

log = logging.getLogger("diablo.client_room")
IST = ZoneInfo("Asia/Kolkata")
DOOR = 7
DAILY = ("stay", "offdefault", "socialhouse", "snout")  # owner 12 Dec: every company with clients, daily (SOL is
# the holding company: no clients of its own; /clients still works for any)
SENT_KEEP = 300  # businesses already sent to the owner are never sent again (kv client_room_sent:<company>)
# The owner's rule (said 3 times): a first message never mentions reviews, ratings or anything wrong with them.
FIRST_MESSAGE = ("a first WhatsApp message under 80 words about what THEY GAIN with us (e.g. direct bookings with no "
                 "commission, enquiries straight to WhatsApp, being found on Google), with the 2-3 main points in "
                 "WhatsApp bold (*like this*), NO price or cost of any kind (owner, 12 Dec: offer a free 15-minute look instead), "
                 "ending with one easy question. NEVER mention reviews, ratings, stars, complaints or "
                 "anything wrong with them: the need is for us, the message is about their gain")
PRICE = re.compile(r"₹|\brs\.?\s*\d|\binr\b|\$\s*\d|\d\s*(?:k|lakh|lakhs)\b|\bper (?:month|year|night)\b|/\s*(?:mo|month)\b|"
                   r"\bpric(?:e|es|ing)\b|\bcosts? (?:just|only)\b|\bfee\b|\bdiscount\b", re.I)
NEGATIVE = re.compile(r"review|rating|rated|\bstars?\b|complain|feedback|\d\s*-?\s*star|bad experience|disappoint", re.I)
GENERIC = {"hotel", "hotels", "stay", "stays", "home", "homes", "tirupati", "chennai", "services", "solutions", "india",
           "private", "limited", "clinic", "studio", "the", "and"}
METHODS = {
    "reviews": "bad Google reviews complaining about something we fix, or an old website (no mobile site, broken booking)",
    "jobs": "job board and freelance posts asking for exactly what we sell",
    "new": "businesses that opened this month (grand openings, new listings, permits): they need everything",
    "hiring": "companies hiring for a role we could fill as a contractor instead",
}

CASE = """From this company's knowledge (and its CFO/CRO's latest work), write the client-room case. JSON only:
{{"sells": "what it sells, one line", "where": "city/area or 'remote'", "price": "its price tiers copied word for word from the CFO work or knowledge (e.g. 'Rs 4,999 audit / Rs 14,999 growth'), else 'not set'; never round, average or invent",
"maps_queries": ["2 Google Maps searches for its likely CLIENTS (not competitors), e.g. 'homestay in Tirupati',
                 'guest house near Tirumala' or 'dentist in Chennai'"],
"searches": {{"reviews": ["2 web searches"], "jobs": ["2"], "new": ["2"], "hiring": ["2"]}}}}
COMPANY: {name}. KNOWLEDGE: {kb}"""

ROOM = """You are the client room: 12 separate judges locked in a room until they find {name} a paying client.
WHAT WE SELL: {sells} · WHERE: {where} · PRICE: {price}

THE HUNT (web results by method; numbered sources):
{research}

Step 1, the hunters: from the results ONLY, list real businesses or people who plausibly need this and could pay.
Every lead must have its OWN source number proving the need (the review, the post, the announcement) and the page
must be about that lead. Never invent one. A business that sells the same thing we sell is a competitor, not a client.
Step 2, the secret vote: 12 voters, each alone, each votes yes on at most 5 leads (a real need we fix, able to pay,
reachable). Count the yes votes per lead honestly.
Step 3: for the leads with {door}+ votes (max 3): {first}.
No flattery.
{notes}
JSON only: {{"leads": [{{"n": 1, "name": "...", "need": "...", "source": n, "contact": "public route or ''"}}],
"votes": {{"<lead n>": yes_count}}, "messages": {{"<lead n>": "first message"}}}}"""


PANEL = """You are the client room: 12 separate judges locked in a room until they find {name} a paying client.
WHAT WE SELL: {sells} · WHERE: {where} · PRICE: {price}

THE CANDIDATES (real Google Maps listings; facts and review quotes are exactly as found):
{cands}

The secret vote: 12 voters, each alone, each votes yes on at most 5 candidates: a real need we fix (from the facts or
the quote), able to pay our price, reachable. A business that sells what we sell is a competitor: 0 votes. Count
honestly. For every candidate with {door}+ votes (max 3): the need in one line citing the fact or quote (for the
owner only), and {first}. No flattery.
{notes}
JSON only:
{{"votes": {{"<candidate n>": yes_count}}, "needs": {{"<n>": "..."}}, "messages": {{"<n>": "..."}}}}"""


def _notes() -> str:
    try:
        from . import pa

        return pa.notes_text()
    except Exception:  # noqa: BLE001
        return ""


def clean_message(msg: str, name: str, case: dict) -> str:
    """Last guard on the owner's rule: drop any sentence about reviews/ratings/complaints; too little left -> a
    plain gain-first message."""
    keep = [x for x in re.split(r"(?<=[.!?])\s+", msg.strip())
            if x and not NEGATIVE.search(x) and not PRICE.search(x)  # owner 12 Dec: no pricing in first messages
            and "not set" not in x.lower()]  # our internal words never go out
    if len(" ".join(keep).split()) >= 15:
        return " ".join(keep)
    offer = "Happy to show you a free 15-minute look first."
    return (f"Hi {name}, I help businesses like yours get *more direct enquiries* with a *fast, mobile-ready website* "
            f"and a *WhatsApp button* so customers reach you in one tap. {offer} Can I send you a quick sample?")


def sent_before(c: dict) -> set[str]:
    with db.connect() as conn:
        return set(json.loads(db.kv_get(conn, f"client_room_sent:{c['id']}") or "[]"))


def remember_sent(c: dict, names: list[str]) -> None:
    with db.connect() as conn:
        old = json.loads(db.kv_get(conn, f"client_room_sent:{c['id']}") or "[]")
        db.kv_set(conn, f"client_room_sent:{c['id']}", json.dumps((old + [n.lower() for n in names])[-SENT_KEEP:]))


def candidates(found: list[dict], limit: int = 14) -> list[dict]:
    """Maps listings with a visible need: no website, a rating under 4.3, or a 1-3 star review with words in it."""
    out = []
    for x in found:
        bad = [r for r in x.get("review_texts") or [] if (r.get("stars") or 5) <= 3 and len(r.get("text") or "") > 20]
        why = (["no website"] if not x.get("website") else []) + (
            [f"rated {x['rating']}"] if x.get("rating") and x["rating"] < 4.3 else []) + (
            [f"a {bad[0]['stars']}-star review"] if bad else [])
        if why:
            out.append({**x, "why": why, "quote": bad[0] if bad else None})
    return sorted(out, key=lambda x: (-len(x["why"]), -(x.get("reviews") or 0)))[:limit]


def _maps_room(c: dict, case: dict) -> list[dict] | None:
    """The main hunt: real Maps listings + their review quotes, voted on by number (proof can't be mismatched)."""
    from . import maps

    queries = [str(q) for q in (case.get("maps_queries") or [case.get("maps_query")]) if q][:2]
    found = maps.search(queries, timeout=480) if queries else []
    seen = sent_before(c)
    # only businesses he can really message (owner, 13 Dec: "give me the whatsapp button to this"): most Airbnb-style
    # listings have no number, so their cards were dead ends
    cands = candidates([x for x in found if str(x.get("name", "")).lower() not in seen
                        and telegram.wa_link(x.get("phone") or "", "x")])
    log.info("Client room Maps hunt: %d listings, %d with a visible need", len(found), len(cands))
    if not cands:
        return None
    lines = []
    for i, x in enumerate(cands, 1):
        q = x["quote"]
        lines.append(f"{i}. {x['name']} ({x.get('category', '')}; {x.get('address', '')[:60]}) rated {x.get('rating') or '?'} "
                     f"from {x.get('reviews') or 0} reviews; website: {x.get('website') or 'none'}; need signs: "
                     f"{', '.join(x['why'])}" + (f'; review ({q["stars"]}*, {q["when"]}): "{q["text"][:240]}"' if q else ""))
    room = llm.ask_json(PANEL.format(name=c["name"], sells=case.get("sells", ""), where=case.get("where", ""),
                                     price=case.get("price", ""), cands="\n".join(lines), door=DOOR,
                                     first=FIRST_MESSAGE, notes=_notes()),
                         max_tokens=2500)
    votes = {str(k): int(v) for k, v in (room.get("votes") or {}).items() if str(v).isdigit()}
    top = []
    for n, v in sorted(votes.items(), key=lambda kv: -kv[1]):
        if v < DOOR or not n.isdigit() or not 0 < int(n) <= len(cands):
            continue
        x = cands[int(n) - 1]
        q = x["quote"]
        top.append({"name": x["name"], "need": str((room.get("needs") or {}).get(n) or ", ".join(x["why"])),
                    "proof": x["link"] + (f' (review: "{q["text"][:160]}")' if q else ""), "votes": v,
                    "message": str((room.get("messages") or {}).get(n) or ""), "contact": x.get("phone") or "",
                    "phone_checked": True, "link": x.get("link"), "website": x.get("website") or "",
                    "category": x.get("category") or "", "rating": x.get("rating"), "reviews": x.get("reviews"),
                    "address": x.get("address") or ""})
    case["_found"] = len(cands)
    return top[:3]


def checked_price(price: str, source: str) -> str:
    """The price only if every amount in it really is in the company's notes/CFO work; else 'not set'."""
    amounts = [a.replace(",", "") for a in re.findall(r"\d[\d,]*\d|\d", price)]
    plain = re.sub(r"(?<=\d),(?=\d)", "", source)
    if not amounts or any(not re.search(rf"(?<!\d){a}(?!\d)", plain) for a in amounts):
        return "not set"
    return price


def _week() -> str:
    return datetime.now(timezone.utc).strftime("%G-W%V")


@telegram.via("sales")
def run(c: dict) -> dict:
    """One client room for a company. Returns {"top": [...], "leads": n} and tells the owner."""
    from . import companies, officers, webtools

    work = "; ".join(f"{w['role'].upper()}: {w['title']}: {w['output'][:600]}"  # the CFO's pricing first
                     for w in sorted(officers.work_log(c["id"], 12), key=lambda w: w["role"] != "cfo")
                     if w["role"] in ("cfo", "cro", "cpo"))[:2500]
    source = companies._kb(c)[:2500] + "\nLATEST WORK: " + work
    case = llm.ask_json(CASE.format(name=c["name"], kb=source), max_tokens=900)
    case["price"] = c.get("price") or checked_price(str(case.get("price") or ""), source)
    try:
        maps_top = _maps_room(c, case)
    except Exception as e:  # noqa: BLE001
        log.warning("Maps hunt failed: %s", e)
        maps_top = None
    blocks, research = [], ""
    for method, searches in ([] if maps_top is not None else (case.get("searches") or {}).items()):
        if method in METHODS and searches:
            blocks.append(f"METHOD {method.upper()} ({METHODS[method]}):\n" + webtools.research([str(q) for q in searches][:2], read_top=1, page_chars=1500))
    maps_q = ""  # (the Maps hunt above replaced the old Maps block)
    if maps_q:
        from . import maps

        found = maps.search([maps_q], timeout=420)  # inside the 30-minute check (40-min limit)
        rows = [x for x in found if (x.get("rating") or 5) < 4.0 or not x.get("website")][:8]
        log.info("Client room Maps hunt: %d listings, %d low-rated or without a website", len(found), len(rows))
        if rows:
            blocks.append("METHOD REVIEWS ON GOOGLE MAPS (low rating or no website):\n" + "\n".join(
                f"[{90 + i}] {x['name']} ({x.get('category', '')}, rated {x.get('rating') or '?'} from {x.get('reviews') or 0} reviews, "
                f"website: {x.get('website') or 'none'}, phone: {x.get('phone') or 'none'}) - {x['link']}" for i, x in enumerate(rows)))
    research = "\n\n".join(blocks)
    urls = dict(re.findall(r"^\[(\d+)\] .*? - (https?://\S+)", research, re.M))
    seen_text = {n: research[m.start():m.start() + 600].lower()  # the source's title + snippet (+ page text)
                 for m in re.finditer(r"^\[(\d+)\] ", research, re.M) for n in [m.group(1)]}
    room = {} if maps_top is not None else llm.ask_json(
        ROOM.format(name=c["name"], sells=case.get("sells", ""), where=case.get("where", ""),
                    price=case.get("price", ""), research=research[:12000], door=DOOR,
                    first=FIRST_MESSAGE, notes=_notes()), max_tokens=3000)
    votes = {str(k): int(v) for k, v in (room.get("votes") or {}).items() if str(v).isdigit()}
    msgs = {str(k): v for k, v in (room.get("messages") or {}).items()}
    top, used = [], set()
    for lead in sorted(room.get("leads") or [], key=lambda x: -votes.get(str(x.get("n")), 0)):
        n, src = str(lead.get("n")), str(lead.get("source"))
        if src not in urls or src in used or votes.get(n, 0) < DOOR:  # no proof of its own, or not enough votes
            continue
        words = [w for w in re.findall(r"[a-z0-9]{4,}", str(lead.get("name", "")).lower()) if w not in GENERIC]
        if words and not any(w in seen_text.get(src, "") for w in words):  # the proof page isn't about this lead
            continue
        used.add(src)
        top.append({**lead, "proof": urls[src], "votes": votes[n], "message": msgs.get(n, "")})
    top = maps_top if maps_top is not None else sorted(top, key=lambda x: -x["votes"])[:3]
    for t in top:
        t["message"] = clean_message(str(t.get("message") or ""), t["name"], case)
    body = "\n\n".join(f"{i}. {t['name']} ({t['votes']}/12): {t['need']}\nProof: {t['proof']}\nFirst message: {t['message']}"
                       for i, t in enumerate(top, 1)) or "The door stayed shut: no lead got 7 of 12 votes."
    officers._save_work(c["id"], "cro", f"Client room {_week()}: {len(top)} clients", body, "Client Room", [t["proof"] for t in top])
    mark(c)
    remember_sent(c, [t["name"] for t in top])
    digits_seen = re.sub(r"\D", "", research)

    def checked_phone(t):  # only a number that really is in the sources (a Maps listing), never one the model wrote
        if t.get("phone_checked"):
            return t.get("contact") or ""
        d = re.sub(r"\D", "", t.get("contact") or "").lstrip("0")
        return t.get("contact") if len(d) >= 10 and d[-10:] in digits_seen else ""

    # owner 12 Dec: the same one-by-one cards as /lead (Sent / Skip, follow-ups), for every company
    from . import outreach

    for t in top:
        outreach.add_room_lead(c, {**t, "contact": checked_phone(t), "where": case.get("where") or ""})
    reach = [t for t in top if telegram.wa_link(checked_phone(t), "x")]
    if reach and (waiting := [x for x in outreach.pool(c["id"]) if outreach._shown(x["ref"])]):
        # yesterday's card is still untapped: don't send it again under "3 new leads"
        telegram.send(f"🚪 Client room · {c['name']}: {len(reach)} new lead{'s' if len(reach) != 1 else ''} added. "
                      f"{waiting[0]['name']} is still waiting for your tap, then these come next.",
                      buttons=[[("🎯 Show it again", f"lead:next:{c['id']}")], [("📋 My leads", "lead:board")]])
    elif reach:
        outreach.serve(c["id"], note=f"🚪 Client room · {c['name']}: {len(reach)} new lead{'s' if len(reach) != 1 else ''}, "
                                       "one at a time. Check each before you write: a review or post can be old.")
    else:
        telegram.send(f"🚪 Client room · {c['name']}: no lead today (none had a WhatsApp number and {DOOR} of 12 votes).")
    return {"top": top, "leads": case.get("_found", len(room.get("leads") or []))}


def _stamp(c: dict, now: datetime | None = None) -> str:
    return (now or datetime.now(timezone.utc)).astimezone(IST).date().isoformat() if c["id"] in DAILY else _week()


def mark(c: dict, now: datetime | None = None) -> None:
    """Ran (or failed) for this period: not again until the next day (DAILY) or week."""
    with db.connect() as conn:
        db.kv_set(conn, f"client_room:{c['id']}", _stamp(c, now))


def due(c: dict, now: datetime) -> bool:
    if c["id"] not in DAILY:  # owner: client hunting only for StayEdge and Offdefault (/clients still works for any)
        return False
    with db.connect() as conn:
        last = db.kv_get(conn, f"client_room:{c['id']}")
    return now.hour >= 11 and last != now.astimezone(IST).date().isoformat()


def command(arg: str) -> str:
    from . import companies

    c = companies.find(arg.strip()) if arg.strip() else None
    if not c:
        names = ", ".join(x["name"] for x in companies.all() if x["id"] not in companies.NOT_RUN and not x.get("paused"))
        return f"Which company? /clients StayEdge\nCompanies: {names}"
    out = run(c)
    return f"Client room done for {c['name']}: {len(out['top'])} of {out['leads']} candidates got out."
