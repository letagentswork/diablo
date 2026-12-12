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
DONE = ("contacted", "replied", "won", "lost", "no_wa", "skipped", "no_reply")
MESSAGED = ("contacted", "replied", "won", "lost", "no_reply")
FOLLOW_UPS = (3, 7)  # days after Sent: a ready follow-up message for him to send
CLOSE_DAYS = 14  # still no answer: closed as no_reply
MAX_REMINDERS = 5  # a day, so a busy week doesn't flood his Telegram


def add_room_lead(c: dict, t: dict) -> None:
    """A client-room pick (any company) joins the one-by-one queue (owner, 12 Dec: "make the client room leads like
    how we did for leads"). Kept in kv room_lead:<company>:<ref> (encrypted memory)."""
    x = {"name": t.get("name"), "co": c["id"], "co_name": c["name"], "city": t.get("where") or "",
         "category": t.get("category") or "", "rating": t.get("rating"), "reviews": t.get("reviews"),
         "website": t.get("website") or "", "phone": t.get("contact") or "", "link": t.get("link") or "",
         "proof": t.get("proof") or "", "why": t.get("need") or "", "msg": t.get("message") or "",
         "address": t.get("address") or "", "score": int(t.get("votes") or 0) * 10}
    x["ref"] = _ref(x)
    with db.connect() as conn:
        db.kv_set(conn, f"room_lead:{c['id']}:{x['ref'][:120]}", json.dumps(x, ensure_ascii=False))


def _ref(x: dict) -> str:
    return (x.get("link") or f"{x.get('name', '')}|{x.get('city', '')}").strip()[:300]


def pool(city: str = "") -> list[dict]:
    """Every lead not handled yet, best first. city = a town, a company id (its client-room leads) or '' (all).
    /leads and agency leads need a WhatsApp mobile; client-room leads may instead carry a proof link to reach them."""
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
        for (v,) in c.execute("SELECT value FROM kv WHERE key LIKE 'room_lead:%'"):
            x = json.loads(v or "{}")
            found.setdefault(x.get("ref") or _ref(x), x)
    out = []
    for ref, x in found.items():
        room = bool(x.get("co"))
        if ref in handled or (not room and str(x.get("name", "")).lower() in sent_names):
            continue
        if city and city.lower() not in str(x.get("city") or "").lower() and city.lower() != str(x.get("co") or ""):
            continue
        if not telegram.wa_link(x.get("phone") or "", "x") and not (room and (x.get("link") or x.get("proof"))):
            continue  # he asked for WhatsApp messages: mobiles only (a room lead may have a proof link instead)
        if "score" not in x:
            x = {**x, **leadlist.score(x)}
        out.append({**x, "ref": ref})
    return sorted(out, key=lambda x: -(x.get("score") or 0))


def _shown(ref: str) -> bool:
    with db.connect() as c:
        return bool(c.execute("SELECT 1 FROM leads WHERE agent=? AND ref=? AND stage='new'", (AGENT, ref)).fetchone())


def message(x: dict, demo: str = "") -> str:
    """Gain-first first message (his 5 Dec rule: never reviews, ratings or what's wrong with them; 12 Dec: never a
    price). A lead with no website gets the link to the demo we made for them."""
    from .client_room import clean_message

    name = x.get("name") or "there"
    if demo:
        return clean_message(
            f"Hi {name} team! I'm Sanjay from Offdefault. I made a *free sample website* for {name} to show how you "
            f"could look on Google and get *enquiries straight to WhatsApp*: {demo} Have a look on your phone. "
            f"Shall I make it live for you?", name, {})
    if x.get("msg"):
        return clean_message(x["msg"], name, {})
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
    co = x.get("co") or "offdefault"
    old = _lead_detail(x["ref"])
    demo = old.get("demo") or (_make_demo(x) if co == "offdefault" and not x.get("website") else "")
    msg = message(x, demo)
    lid = ledger.upsert_lead(AGENT, co, x["ref"], name=x.get("name"), contact=x.get("phone"),
                             company=city or x.get("city"), detail=json.dumps({**old, "why": x.get("why"), "msg": msg,
                                                                               "demo": demo, "co": co}),
                             score=int(x.get("score") or 0), stage="new")
    from .leadlist import site_line

    wa = telegram.wa_link(x.get("phone") or "", msg)
    e = fmt.esc
    stars = f" · {x['rating']}★ · {x.get('reviews') or 0} reviews" if x.get("rating") else ""
    town = str(x.get("city") or "").split(",")[0].strip()  # a room's "where" can list five cities
    head = f"{x['co_name']} · {town}" if x.get("co_name") else town
    lines = ([e(note)] if note else []) + [
        f"<b>🎯 Lead · {e(head.strip(' ·'))}</b> ({len(leads) - 1} more waiting)",
        f"<b>{e(x.get('name') or '')}</b> · {e(x.get('category') or '')}{stars}",
        f"🌐 {e(site_line(x))}",
        f"<i>For you only:</i> {e(x.get('why') or '')}",
    ] + ([f"🎨 Demo site made for them: {e(demo)}"] if demo else []) + [
        "", "<b>Message</b> (ready in WhatsApp when you tap):" if wa else "<b>Message</b> (copy it):", e(msg),
    ] + ([f"\n🔗 Where I found them: {e(x['proof'][:300])}"] if x.get("proof") and not wa else [])
    buttons = ([[("💬 Open WhatsApp", wa)]] if wa else []) + [
        [("✅ Sent", f"lead:sent:{lid}"), ("🚫 No WhatsApp", f"lead:nowa:{lid}"), ("⏭ Skip", f"lead:skip:{lid}")]]
    if demo:
        buttons.insert(0 if not wa else 1, [("👀 See the demo", demo)])
    if x.get("link"):
        buttons.insert(1, [("📍 Map", x["link"])])
    telegram.send(fmt.Html("\n".join(lines)), buttons=buttons)
    return ""  # sent above


def _lead_detail(ref: str) -> dict:
    with db.connect() as c:
        ledger.ensure_tables(c)
        r = c.execute("SELECT detail FROM leads WHERE agent=? AND ref=?", (AGENT, ref)).fetchone()
    return json.loads((r[0] if r else None) or "{}")


def _make_demo(x: dict) -> str:
    """Offdefault lead with no website: a small personalised demo homepage (website agency's designer), put on our
    Pages site at an unguessable, no-index address. '' if it can't be made (the plain message goes instead)."""
    import secrets

    from . import website_agency
    from .publish import guides

    try:
        if guides.provider() != "pages":
            return ""
        html = website_agency.demo_html(x)
        if not html:
            return ""
        html = html.replace("<head>", '<head><meta name="robots" content="noindex,nofollow">', 1)
        slug = "".join(ch for ch in str(x.get("name") or "demo").lower() if ch.isalnum())[:24] or "demo"
        path = f"demo/{slug}-{secrets.token_hex(4)}.html"
        guides._gh_put(path, html, "demo site")
        return guides._site_root() + path
    except Exception as e:  # noqa: BLE001 - the lead still goes out with the plain message
        log.warning("Demo site failed: %s", type(e).__name__)
        return ""


def _get(lid: int) -> dict | None:
    with db.connect() as c:
        ledger.ensure_tables(c)
        r = c.execute("SELECT * FROM leads WHERE id=? AND agent=?", (lid, AGENT)).fetchone()
    return dict(r) if r else None


def _stage(lid: int, stage: str, **detail) -> None:
    with db.connect() as c:
        old = c.execute("SELECT detail FROM leads WHERE id=?", (lid,)).fetchone()
        d = {**json.loads((old[0] if old else None) or "{}"), **detail}
        c.execute("UPDATE leads SET stage=?, detail=?, updated_at=? WHERE id=?", (stage, json.dumps(d), db.now(), lid))


def follow_up_message(name: str, n: int) -> str:
    """n = 1 (day 3) or 2 (day 7, the last one). Short, gain-first, easy to say no to."""
    if n == 1:
        return (f"Hi {name} team, just following up on my message about getting *more direct enquiries* with a simple "
                f"website and a *WhatsApp button*. Happy to make a *free sample* for {name}, no obligation. "
                f"Would that help?")
    return (f"Hi {name} team, last note from me: if more enquiries on WhatsApp and Google would help this season, I can "
            f"show you a *free 15-minute look*. If not, no worries at all. All the best!")


def tick(now: datetime | None = None) -> str:
    """Once a day (after 10:00 IST): follow-up reminders for leads he messaged with no answer yet."""
    now = now or datetime.now(timezone.utc)
    local = now + timedelta(hours=5, minutes=30)
    day = local.date().isoformat()
    with db.connect() as c:
        ledger.ensure_tables(c)
        if local.hour < 10 or db.kv_get(c, "lead_fu_day") == day:
            return ""
        db.kv_set(c, "lead_fu_day", day)
        rows = [dict(r) for r in c.execute("SELECT * FROM leads WHERE agent=? AND stage='contacted' ORDER BY id", (AGENT,))]
    sent = closed = 0
    for x in rows:
        d = json.loads(x.get("detail") or "{}")
        since = datetime.fromisoformat(d.get("sent_at") or x["updated_at"])
        days = (now - since).total_seconds() / 86400
        done = int(d.get("reminded") or 0)
        if days >= CLOSE_DAYS:
            _stage(x["id"], "no_reply")
            closed += 1
            continue
        if done >= len(FOLLOW_UPS) or days < FOLLOW_UPS[done] or sent >= MAX_REMINDERS:
            continue
        name, n = x.get("name") or "there", done + 1
        msg = follow_up_message(name, n)
        e = fmt.esc
        text = (f"<b>🔁 Follow-up {n}/{len(FOLLOW_UPS)} · {e(name)}</b> ({e(x.get('company') or '')})\n"
                f"You messaged them {int(days)} days ago, no answer logged.\n\n<b>Message</b> (ready in WhatsApp):\n{e(msg)}")
        wa = telegram.wa_link(x.get("contact") or "", msg)
        buttons = ([[("💬 Open WhatsApp", wa)]] if wa else []) + [
            [("✅ Followed up", f"lead:fu:{x['id']}"), ("💬 They replied", f"lead:replied:{x['id']}")],
            [("🤝 Won", f"lead:won:{x['id']}"), ("❌ Not interested", f"lead:lost:{x['id']}")]]
        telegram.send(fmt.Html(text), buttons=buttons)
        _stage(x["id"], "contacted", reminded=n)
        sent += 1
    if closed:
        telegram.send(f"🗂 Closed {closed} lead{'s' if closed != 1 else ''} with no answer after {CLOSE_DAYS} days. "
                      "Send /lead for fresh ones.")
    return f"Lead follow-ups: {sent} reminders, {closed} closed" if sent or closed else ""


def command(arg: str) -> str:
    """/lead [city] -> next lead. /lead stats -> the funnel. Buttons: sent|nowa|skip|replied|won|lost:<id>, next:<city>."""
    verb, _, rest = (arg or "").strip().partition(":")
    if verb in ("sent", "nowa", "skip", "replied", "won", "lost", "fu") and rest.isdigit():
        x = _get(int(rest))
        if not x:
            return "🎯 I can't find that lead any more."
        name = fmt.esc(x.get("name") or "")
        if verb == "fu":
            d = json.loads(x.get("detail") or "{}")
            _stage(x["id"], "contacted", followed=int(d.get("followed") or 0) + 1)
            return f"✅ Logged your follow-up to {x.get('name')}."
        if verb == "sent":
            _stage(x["id"], "contacted", sent_at=db.now(), reminded=0)
            telegram.send(fmt.Html(f"✅ Logged: you messaged <b>{name}</b>. No answer in 3 days and I send you a ready follow-up. Tap when they answer:"),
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
                              "'won','lost','no_reply')", (AGENT,)).fetchone()[0]
    n = {s: sum(r["stage"] == s for r in rows) for s in ("replied", "won")}
    sent = sum(r["stage"] in MESSAGED for r in rows)
    line = (f"🎯 Clients ({days} days): {len(rows)} leads shown · {sent} messaged by you · "
            f"{n['replied'] + n['won']} replied · {n['won']} won")
    stale = not last_sent or last_sent < (datetime.now(timezone.utc) - timedelta(days=3)).isoformat()
    if stale:
        waiting = len(pool())
        if waiting:
            line += f"\n⚠️ Nothing messaged in 3 days; {waiting} WhatsApp leads are ready. Send /lead for the next one."
    return line
