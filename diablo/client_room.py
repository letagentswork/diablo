"""The client room (alexyc9381/client-room-skill, MIT; installed at .claude/skills/client-room) for every company.

Weekly per company (Tuesdays from 11:00 IST, one company per 30-minute check) or /clients <company>:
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

from . import db, fmt, llm, telegram
from .config import ROOT

log = logging.getLogger("diablo.client_room")
DOOR = 7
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
Step 3: for the leads with {door}+ votes (max 3), a first message under 80 words that quotes the exact problem from
the proof, says in one line what we'd do at OUR price ({price}; never invent another; if 'not set', offer a free 15-minute look), and ends with one easy question.
No flattery.
JSON only: {{"leads": [{{"n": 1, "name": "...", "need": "...", "source": n, "contact": "public route or ''"}}],
"votes": {{"<lead n>": yes_count}}, "messages": {{"<lead n>": "first message"}}}}"""


PANEL = """You are the client room: 12 separate judges locked in a room until they find {name} a paying client.
WHAT WE SELL: {sells} · WHERE: {where} · PRICE: {price}

THE CANDIDATES (real Google Maps listings; facts and review quotes are exactly as found):
{cands}

The secret vote: 12 voters, each alone, each votes yes on at most 5 candidates: a real need we fix (from the facts or
the quote), able to pay our price, reachable. A business that sells what we sell is a competitor: 0 votes. Count
honestly. For every candidate with {door}+ votes (max 3): the need in one line citing the fact or quote, and a first
message under 80 words that quotes the review (or names the fact), says what we'd do at OUR price ({price}; never
invent another; if 'not set', offer a free 15-minute look), and ends with one easy question. No flattery. JSON only:
{{"votes": {{"<candidate n>": yes_count}}, "needs": {{"<n>": "..."}}, "messages": {{"<n>": "..."}}}}"""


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
    cands = candidates(found)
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
                                     price=case.get("price", ""), cands="\n".join(lines), door=DOOR), max_tokens=2500)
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
                    "phone_checked": True})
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
                    price=case.get("price", ""), research=research[:12000], door=DOOR), max_tokens=3000)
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
    body = "\n\n".join(f"{i}. {t['name']} ({t['votes']}/12): {t['need']}\nProof: {t['proof']}\nFirst message: {t['message']}"
                       for i, t in enumerate(top, 1)) or "The door stayed shut: no lead got 7 of 12 votes."
    officers._save_work(c["id"], "cro", f"Client room {_week()}: {len(top)} clients", body, "Client Room", [t["proof"] for t in top])
    with db.connect() as conn:
        db.kv_set(conn, f"client_room:{c['id']}", _week())
    e = fmt.esc
    lines = [f"<b>\U0001f6aa Client room · {e(c['name'])}</b>"]
    if top:
        for i, t in enumerate(top, 1):
            lines += [f"\n<b>{i}. {e(t['name'])}</b> ({t['votes']}/12 votes)", e(t["need"]), f"Proof: {e(t['proof'])}",
                      str(fmt.fold("First message", [t["message"]]))]
        lines.append("\n<i>Check each lead before you write: a review or post can be old. You send them; I never do.</i>")
    else:
        lines.append(f"The door stayed shut this week: no lead got {DOOR} of 12 votes. A wider area or a sharper offer helps.")
    digits_seen = re.sub(r"\D", "", research)

    def checked_phone(t):  # only a number that really is in the sources (a Maps listing), never one the model wrote
        if t.get("phone_checked"):
            return t.get("contact") or ""
        d = re.sub(r"\D", "", t.get("contact") or "").lstrip("0")
        return t.get("contact") if len(d) >= 10 and d[-10:] in digits_seen else ""

    buttons = [[(f"\U0001f4ac WhatsApp {t['name'][:20]}", wa)] for t in top
               if (wa := telegram.wa_link(checked_phone(t), t.get("message") or ""))]
    telegram.send(fmt.Html("\n".join(lines)), buttons=buttons or None)
    return {"top": top, "leads": len(room.get("leads") or [])}


def due(c: dict, now: datetime) -> bool:
    with db.connect() as conn:
        last = db.kv_get(conn, f"client_room:{c['id']}")
    return now.weekday() == 1 and now.hour >= 11 and last != _week()


def command(arg: str) -> str:
    from . import companies

    c = companies.find(arg.strip()) if arg.strip() else None
    if not c:
        names = ", ".join(x["name"] for x in companies.all() if x["id"] not in companies.NOT_RUN and not x.get("paused"))
        return f"Which company? /clients StayEdge\nCompanies: {names}"
    out = run(c)
    return f"Client room done for {c['name']}: {len(out['top'])} of {out['leads']} leads got out."
