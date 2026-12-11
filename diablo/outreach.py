"""One lead at a time, for the owner to message himself.

Owner, 5 Dec: "no need of the demo, just give me the WhatsApp messages, one by one; after the message is sent I'll
click on Sent". Leads come from pools Diablo already has (no new scraping): /leads scans (kv `leadlist:<city>`) and the
website agency's Maps finds (kv `agency_lead:*`). Each lead served is one row in `leads` (agent 'outreach'), so the
funnel can finally be counted: new (shown) -> contacted (he tapped Sent) -> replied -> won, or no_wa / skipped / lost.
First contact is always his: we only open his own WhatsApp with the message ready. Logs never carry names or numbers
(public repo).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from . import db, fmt, telegram
from .money import ledger

log = logging.getLogger("diablo.outreach")
AGENT = "outreach"
DONE = ("contacted", "replied", "won", "lost", "no_wa", "skipped")


def _ref(x: dict) -> str:
    return (x.get("link") or f"{x.get('name', '')}|{x.get('city', '')}").strip()[:300]


def pool(city: str = "") -> list[dict]:
    """Every WhatsApp-able lead not handled yet, best first. city='' -> all cities."""
    from . import leadlist

    found: dict[str, dict] = {}
    with db.connect() as c:
        ledger.ensure_tables(c)
        handled = {r[0] for r in c.execute(f"SELECT ref FROM leads WHERE agent=? AND stage IN ({','.join('?' * len(DONE))})",
                                            (AGENT, *DONE))}  # a shown, untapped lead comes back first
        sent_names = set()
        for (v,) in c.execute("SELECT value FROM kv WHERE key LIKE 'client_room_sent:%'"):
            sent_names |= {str(n).lower() for n in json.loads(v or "[]")}
        for k, v in c.execute("SELECT key, value FROM kv WHERE key LIKE 'leadlist:%'"):
            where = k.split(":", 1)[1]
            if where.lower() in ("offdefault",):  # 5 Dec: a company name searched as a town (got Seattle)
                continue
            for x in (json.loads(v or "{}").get("leads") or {}).values():
                found.setdefault(_ref({**x, "city": where}), {**x, "city": x.get("city") or where.title()})
        for (v,) in c.execute("SELECT value FROM kv WHERE key LIKE 'agency_lead:%'"):
            x = json.loads(v or "{}")
            if x.get("status") == "new":
                found.setdefault(_ref(x), x)
    out = []
    for ref, x in found.items():
        if ref in handled or str(x.get("name", "")).lower() in sent_names:
            continue
        if city and city.lower() not in str(x.get("city") or "").lower():
            continue
        if not telegram.wa_link(x.get("phone") or "", "x"):  # he asked for WhatsApp messages: mobiles only
            continue
        if "score" not in x:
            x = {**x, **leadlist.score(x)}
        out.append({**x, "ref": ref})
    return sorted(out, key=lambda x: -(x.get("score") or 0))


def _shown(ref: str) -> bool:
    with db.connect() as c:
        return bool(c.execute("SELECT 1 FROM leads WHERE agent=? AND ref=? AND stage='new'", (AGENT, ref)).fetchone())


def message(x: dict) -> str:
    """Gain-first first message (his 5 Dec rule: never reviews, ratings or what's wrong with them)."""
    from .client_room import clean_message

    name = x.get("name") or "there"
    site = ("a *simple website* so people find you on Google" if not x.get("website")
            else "a *faster, mobile-ready website*")
    msg = (f"Hi {name} team! We're Offdefault, a small studio that helps local businesses get *more direct enquiries*: "
           f"{site}, a *WhatsApp button* so customers reach you in one tap, and *simple booking/enquiry automation* so "
           f"no call is missed. Happy to show you a *free 15-minute look* at what it could be for you. "
           f"Shall I send a quick sample?")
    return clean_message(msg, name, {})


def serve(city: str = "", note: str = "") -> str:
    """Send the next lead with its ready WhatsApp message and Sent / No WhatsApp / Skip buttons. Returns a status."""
    leads = sorted(pool(city), key=lambda x: not _shown(x["ref"]))  # the untapped one first
    if not leads:
        where = f" in {city}" if city else ""
        return (f"🎯 No unsent WhatsApp leads left{where}. Send /leads <city> (e.g. /leads Tirupati) and I'll search "
                f"Google Maps for more (10-20 min).")
    x = leads[0]
    msg = message(x)
    lid = ledger.upsert_lead(AGENT, "offdefault", x["ref"], name=x.get("name"), contact=x.get("phone"),
                             company=x.get("city"), detail=json.dumps({"why": x.get("why"), "msg": msg}),
                             score=int(x.get("score") or 0), stage="new")
    from .leadlist import site_line

    e = fmt.esc
    stars = f" · {x['rating']}★ · {x.get('reviews') or 0} reviews" if x.get("rating") else ""
    lines = ([e(note)] if note else []) + [
        f"<b>🎯 Lead · {e(x.get('city') or '')}</b> ({len(leads) - 1} more waiting)",
        f"<b>{e(x.get('name') or '')}</b> · {e(x.get('category') or '')}{stars}",
        f"🌐 {e(site_line(x))}",
        f"<i>For you only:</i> {e(x.get('why') or '')}",
        "", "<b>Message</b> (ready in WhatsApp when you tap):", e(msg),
    ]
    buttons = [[("💬 Open WhatsApp", telegram.wa_link(x["phone"], msg))],
               [("✅ Sent", f"lead:sent:{lid}"), ("🚫 No WhatsApp", f"lead:nowa:{lid}"), ("⏭ Skip", f"lead:skip:{lid}")]]
    if x.get("link"):
        buttons.insert(1, [("📍 Map", x["link"])])
    telegram.send(fmt.Html("\n".join(lines)), buttons=buttons)
    return ""  # sent above


def _get(lid: int) -> dict | None:
    with db.connect() as c:
        ledger.ensure_tables(c)
        r = c.execute("SELECT * FROM leads WHERE id=? AND agent=?", (lid, AGENT)).fetchone()
    return dict(r) if r else None


def _stage(lid: int, stage: str) -> None:
    with db.connect() as c:
        c.execute("UPDATE leads SET stage=?, updated_at=? WHERE id=?", (stage, db.now(), lid))


def command(arg: str) -> str:
    """/lead [city] -> next lead. /lead stats -> the funnel. Buttons: sent|nowa|skip|replied|won|lost:<id>, next:<city>."""
    verb, _, rest = (arg or "").strip().partition(":")
    if verb in ("sent", "nowa", "skip", "replied", "won", "lost") and rest.isdigit():
        x = _get(int(rest))
        if not x:
            return "🎯 I can't find that lead any more."
        name = fmt.esc(x.get("name") or "")
        if verb == "sent":
            _stage(x["id"], "contacted")
            telegram.send(fmt.Html(f"✅ Logged: you messaged <b>{name}</b>. Tap when they answer:"),
                          buttons=[[("💬 They replied", f"lead:replied:{x['id']}"), ("🤝 Won", f"lead:won:{x['id']}"),
                                    ("❌ Not interested", f"lead:lost:{x['id']}")]])
            return serve(x.get("company") or "")
        if verb in ("nowa", "skip"):
            _stage(x["id"], "no_wa" if verb == "nowa" else "skipped")
            return serve(x.get("company") or "")
        _stage(x["id"], verb)
        if verb == "replied":
            return f"💬 {x.get('name')} replied. Paste their reply here and I'll help with the answer."
        return {"won": f"🤝 Client won: {x.get('name')}! Logged.", "lost": "Logged. On to the next one."}[verb]
    if verb in ("stats", "funnel"):
        return funnel()
    if verb == "next":
        return serve(rest)
    return serve(arg.strip())


def funnel(days: int = 7) -> str:
    """The client-finding scorecard (for the morning report and /lead stats)."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat(timespec="seconds")
    with db.connect() as c:
        ledger.ensure_tables(c)
        rows = [dict(r) for r in c.execute("SELECT stage, updated_at FROM leads WHERE agent=? AND updated_at>=?",
                                           (AGENT, since))]
        last_sent = c.execute("SELECT MAX(updated_at) FROM leads WHERE agent=? AND stage IN ('contacted','replied',"
                              "'won','lost')", (AGENT,)).fetchone()[0]
    n = {s: sum(r["stage"] == s for r in rows) for s in ("contacted", "replied", "won")}
    sent = n["contacted"] + n["replied"] + n["won"]
    line = (f"🎯 Clients ({days} days): {len(rows)} leads shown · {sent} messaged by you · "
            f"{n['replied'] + n['won']} replied · {n['won']} won")
    stale = not last_sent or last_sent < (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    if stale:
        waiting = len(pool())
        if waiting:
            line += f"\n⚠️ Nothing messaged in 3 days; {waiting} WhatsApp leads are ready. Send /lead for the next one."
    return line
