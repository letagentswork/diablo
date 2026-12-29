"""Sales lead lists for Offdefault (websites, CRMs, automations) from Google Maps, for the owner only.

/leads Tirupati            -> 10 sample leads on Telegram, each with why it was picked and what to sell
/leads Tirupati 100        -> the best 100 as a CSV file on Telegram (also the "Make the 100 CSV" button)
/leads Tirupati: dentist, gym, hotel   -> only those business types

Runs as the manual job `leads` (the Maps scraper needs Docker, a few minutes per batch). Polite volumes: small
batches by business type, never one big sweep. Lead data (names, phones) lives only in the encrypted memory and
the owner's Telegram: never in logs (the repo and its run logs are public). Diablo never contacts a lead: the
first message is always the owner's.
"""
from __future__ import annotations

import csv
import json
import logging
import re
import tempfile
import time
from pathlib import Path

from . import db, fmt, telegram

log = logging.getLogger("diablo.leadlist")

TYPES = ["dentist", "hospital", "diagnostic centre", "physiotherapy clinic", "beauty salon", "gym",
         "coaching centre", "hotel", "lodge", "travel agency", "real estate agent", "restaurant",
         "function hall", "photography studio", "interior designer", "boutique", "car rental", "sweet shop"]
BOOKING = ("dent", "clinic", "hospital", "diagnos", "physio", "salon", "spa", "gym", "fitness", "coaching",
           "academy", "hotel", "lodge", "resort", "travel", "tour", "photo", "studio", "function", "hall",
           "convention", "car rental", "taxi", "school")
COMPLAINTS = ("not answer", "no answer", "no response", "not respond", "didn't pick", "not picking", "never pick",
              "not reachable", "couldn't reach", "call", "booking", "appointment", "wait", "reply", "whatsapp",
              "online", "website")
CHAINS = ("apollo", "reliance", "domino", "kfc", "mcdonald", "pizza hut", "trends", "lenskart", "tanishq",
          "more supermarket", "dmart", "d-mart", "zudio", "max fashion", "cafe coffee day", "starbucks", "oyo",
          "treebo", "fabhotel", "kalyan", "lakme", "naturals", "green trends", "cult.fit", "fitness first")
SOCIAL = ("facebook.com", "instagram.com", "linktr.ee", "wa.me", "justdial.com", "sulekha.com", "business.site")
BATCH = 6          # Maps queries per scraper run
SAMPLE_BATCHES = 1
FULL_BUDGET_S = 25 * 60


def parse(arg: str) -> dict:
    """'Tirupati 100: dentist, gym' -> {"city": "Tirupati", "full": True, "types": ["dentist", "gym"]}."""
    head, _, types = (arg or "").partition(":")
    words = head.split()
    full = any(w.isdigit() for w in words) or any(w.lower() in ("full", "csv") for w in words)
    city = " ".join(w for w in words if not w.isdigit() and w.lower() not in ("full", "csv", "sample")) or "Tirupati"
    picked = [t.strip().lower() for t in types.split(",") if t.strip()]
    return {"city": city.title(), "full": full, "types": picked or None}


def _key(city: str) -> str:
    return "leadlist:" + re.sub(r"[^a-z0-9]+", "-", city.lower()).strip("-")


def _load(city: str) -> dict:
    with db.connect() as conn:
        raw = db.kv_get(conn, _key(city))
    return json.loads(raw) if raw else {"done_types": [], "leads": {}}


def _save(city: str, state: dict) -> None:
    with db.connect() as conn:
        db.kv_set(conn, _key(city), json.dumps(state, ensure_ascii=False))


BUILDERS = ("wix", "blogspot", "business.site", "weebly", "godaddysites", "wordpress.com", "webnode", "jimdo",
            "sites.google")
UA = {"User-Agent": "Mozilla/5.0 (compatible; site-check)"}


def audit(url: str, year: int | None = None) -> dict:
    """One look at a lead's own website: does it load, is it mobile-ready, secure, current, easy to contact and
    book from? Returns {"status", "issues": [...], "emails": [...]} (status: ok | weak | down)."""
    import requests
    from datetime import date

    year = year or date.today().year
    if not url.startswith("http"):
        url = "http://" + url
    t = time.time()
    try:
        r = requests.get(url, headers=UA, timeout=12, allow_redirects=True)
    except requests.RequestException:
        return {"status": "down", "issues": ["website doesn't open"], "emails": []}
    secs = time.time() - t
    if r.status_code >= 400:
        return {"status": "down", "issues": [f"website shows an error ({r.status_code})"], "emails": []}
    html = (r.text or "")[:400_000].lower()
    issues = []
    if not r.url.startswith("https://"):
        issues.append("no https (browsers say 'not secure')")
    if 'name="viewport"' not in html and "name='viewport'" not in html and "name=viewport" not in html:
        issues.append("not mobile-friendly")
    years = [int(y) for y in re.findall(r"(?:©|&copy;|copyright)[^<]{0,40}?((?:19|20)\d\d)", html)]
    if years and max(years) < year - 2:
        issues.append(f"looks outdated (© {max(years)})")
    if any(b in r.url.lower() or b in html[:5000] for b in BUILDERS):
        issues.append("free site-builder page")
    if "wa.me" not in html and "whatsapp" not in html:
        issues.append("no WhatsApp button")
    if not any(k in html for k in ("book", "appointment", "reserve", "enquir", "<form")):
        issues.append("no booking or enquiry form")
    if secs > 5:
        issues.append(f"slow ({secs:.0f}s to load)")
    if len(re.sub(r"<[^>]+>", " ", html).split()) < 120:
        issues.append("almost no content")
    emails = sorted({e for e in re.findall(r"mailto:([\w.+-]+@[\w-]+\.[\w.]+)", html)})[:2]
    return {"status": "weak" if len(issues) >= 2 else "ok", "issues": issues, "emails": emails}


def audit_all(leads: list[dict], limit: int) -> None:
    """Check the websites of the top `limit` leads once (cached on the lead), a few at a time."""
    from concurrent.futures import ThreadPoolExecutor

    todo = [x for x in leads[:limit] if "site" not in x]
    web = [x for x in todo if x.get("website") and not any(so in x["website"].lower() for so in SOCIAL)]
    with ThreadPoolExecutor(8) as pool:
        for x, a in zip(web, pool.map(lambda y: audit(y["website"]), web)):
            x["site"] = a
    for x in todo:
        x.setdefault("site", None)
        x.update(score(x))


def score(x: dict) -> dict:
    """Points and plain reasons, only from the listing's own facts."""
    web = (x.get("website") or "").lower()
    social = bool(web) and any(s in web for s in SOCIAL)
    reviews = int(x.get("reviews") or 0)
    rating = float(x.get("rating") or 0)
    cat = (x.get("category") or "").lower()
    texts = " ".join(str(r.get("text") or "") for r in x.get("review_texts") or []).lower()
    hits = [k for k in COMPLAINTS if k in texts] if texts else list(x.get("hits") or [])
    booking = any(b in cat for b in BOOKING)
    pts, why, sell = 0, [], []
    if not web:
        pts += 4
        why.append("no website")
    elif social:
        pts += 3
        why.append("only a social/listing page, no own website")
    if reviews >= 200:
        pts += 3
        why.append(f"very busy ({reviews} reviews)")
    elif reviews >= 50:
        pts += 2
        why.append(f"busy ({reviews} reviews)")
    elif reviews >= 15:
        pts += 1
    if booking:
        pts += 1
    if hits:
        pts += min(2, len(hits))
        why.append("reviews mention " + ", ".join(f'"{h}"' for h in hits[:3]))
    site = x.get("site") or None
    if web and not social and site:
        if site["status"] == "down":
            pts += 4
            why.append("their website doesn't open")
        elif site["status"] == "weak":
            pts += 2 + min(2, len(site["issues"]) - 2)
            why.append("old website: " + ", ".join(site["issues"][:3]))
    if rating and rating < 4.0 and reviews >= 50:
        pts += 1
        why.append(f"rating {rating:.1f}: service gaps a CRM can fix")
    if x.get("phone"):
        pts += 1
    else:
        pts -= 3
        why.append("no phone listed")
    if not web or social:
        sell.append("new website")
    elif site and site["status"] in ("down", "weak"):
        sell.append("website redesign")
    if booking or any(h in hits for h in ("booking", "appointment", "wait", "whatsapp")):
        sell.append("WhatsApp booking + reminders")
    if reviews >= 50 or any(h in hits for h in ("not answer", "no answer", "no response", "not respond",
                                                 "didn't pick", "not picking", "never pick", "call", "reply")):
        sell.append("CRM + auto-replies")
    if site and "no WhatsApp button" in site["issues"] and "WhatsApp booking + reminders" not in sell:
        sell.append("WhatsApp button + auto-replies")
    if not sell:
        sell.append("Google profile + website refresh")
    return {"score": pts, "why": "; ".join(why) or "steady local business", "sell": ", ".join(sell)}


# Google's categories are very fine ("Dental clinic", "Cosmetic dentist"): grouped, or no type ever has enough messages
GROUPS = [("Pet clinics and shops", (r"pets?\b", "veterin", "animal", "dog")), ("Dentists", ("dent", "orthodon")),
          ("Labs and scans", ("diagnos", "laborator", "scan", "imaging")),
          ("Clinics and hospitals", ("clinic", "hospital", "doctor", "physio", "medical", "health", "dermat", "ayurved")),
          ("Salons and spas", ("salon", r"spa\b", "beauty", "parlour", "hair", "makeup")),
          ("Gyms", ("gym", "fitness", "yoga", "crossfit")),
          ("Coaching and schools", ("coach", "tutor", "school", "academy", "institute", "training", "college", "education")),
          ("Restaurants and cafes", ("restaurant", "cafe", "coffee", "bakery", "sweet", "food", "catering", "biryani")),
          ("Hotels and stays", ("hotel", "lodge", "resort", "stay", "homestay", "guest", "hostel", "villa",
                               "apartment", "airbnb", r"inn\b")),
          ("Travel and car rental", ("travel", "tour", "taxi", r"cabs?\b", "car rental", "vehicle")),
          ("Real estate", ("real estate", "property", "builder", "construction")),
          ("Event halls", ("function", "hall", "convention", "banquet", "wedding", "event")),
          ("Photo studios", ("photo", "video", "studio")), ("Interiors", ("interior", "furniture", "architect")),
          ("Shops", ("boutique", "shop", "store", "cloth", "jewel", "fashion", "saree"))]


def btype(x: dict) -> str:
    """The business type in one of a few plain groups, from Google's category, else from what we searched for."""
    for text in (str(x.get("category") or ""), str(x.get("query") or "").split(" in ")[0]):
        hit = next((g for g, words in GROUPS if any(re.search(rf"\b{w}", text.lower()) for w in words)), "")
        if hit:
            return hit
    return "Other" if x.get("category") else ""


def _ok(x: dict) -> bool:
    name = (x.get("name") or "").lower()
    return bool(name) and int(x.get("reviews") or 0) >= 5 and not any(c in name for c in CHAINS)


def gather(city: str, types: list[str] | None, batches: int, budget_s: int = FULL_BUDGET_S) -> dict:
    """Run Maps for business types not searched yet (a few at a time); keep every usable listing."""
    from . import maps

    state = _load(city)
    todo = [t for t in (types or TYPES) if t not in state["done_types"]]
    start = time.time()
    for i in range(batches):
        batch = todo[i * BATCH:(i + 1) * BATCH]
        if not batch or time.time() - start > budget_s:
            break
        found = maps.search([f"{t} in {city}" for t in batch], timeout=900)
        for x in found:
            if re.search(r"\.(jpe?g|png|gif|webp|svg)(\?|$)", x.get("website") or "", re.I):
                x = {**x, "website": ""}  # Maps sometimes gives a photo URL as the "website"
            if _ok(x):
                k = x.get("link") or f"{x['name']}|{x.get('address', '')}"
                state["leads"][k] = {**{f: x.get(f) for f in ("name", "category", "address", "phone", "website",
                                                              "rating", "reviews", "link")},
                                     "query": x.get("query") or "", **score(x),
                                     "hits": [k for k in COMPLAINTS if k in " ".join(str(r.get("text") or "") for r in x.get("review_texts") or []).lower()]}
        state["done_types"] += batch
        _save(city, state)
        log.info("Lead search: batch %d done, %d usable listings so far", i + 1, len(state["leads"]))
    return state


def ranked(state: dict, types: list[str] | None = None, check: int = 0) -> list[dict]:
    """Best first. check=N: open the websites of the top N first (their score changes with what we find)."""
    key = lambda x: (-x["score"], -(x.get("reviews") or 0))  # noqa: E731
    out = sorted(state["leads"].values(), key=key)
    if check:
        audit_all(out, check)
        out.sort(key=key)
    if types:
        out = [x for x in out if any(t.split()[0] in f"{x.get('category', '')} {x.get('query', '')}".lower() for t in types)]
    return out


def diverse(leads: list[dict], k: int, per_type: int = 2) -> list[dict]:
    seen: dict[str, int] = {}
    out = []
    for x in leads:
        t = (x.get("category") or "other").lower()
        if seen.get(t, 0) < per_type:
            out.append(x)
            seen[t] = seen.get(t, 0) + 1
        if len(out) == k:
            break
    return out


def wa(phone: str) -> str:
    """WhatsApp link for an Indian mobile only (a landline or a foreign number has no WhatsApp chat to open)."""
    link = telegram.wa_link(phone or "", "")
    return link.split("?")[0] if link else ""


def site_line(x: dict) -> str:
    web, site = x.get("website") or "", x.get("site")
    if not web:
        return "none"
    if any(so in web.lower() for so in SOCIAL):
        return f"{web} (social/listing page only)"
    if not site:
        return web
    verdict = {"down": "doesn't open", "weak": "needs a redesign", "ok": "decent"}[site["status"]]
    return f"{web} ({verdict}{': ' + ', '.join(site['issues'][:3]) if site['issues'] else ''})"


def contact(x: dict) -> str:
    parts = [x.get("phone") or "no phone"]
    if wa(x.get("phone") or ""):
        parts.append(wa(x["phone"]))
    parts += (x.get("site") or {}).get("emails") or []
    return " · ".join(parts)


def send_sample(city: str, leads: list[dict], total: int) -> None:
    lines = [f"<b>🎯 10 sample leads · {fmt.esc(city)}</b> (from {total} businesses checked on Google Maps)\n"]
    for i, x in enumerate(leads, 1):
        stars = f"{x['rating']}★ · {x.get('reviews') or 0} reviews" if x.get("rating") else f"{x.get('reviews') or 0} reviews"
        link = f' · <a href="{fmt.esc(x["link"])}">map</a>' if x.get("link") else ""
        lines.append(f"<b>{i}. {fmt.esc(x['name'])}</b> · {fmt.esc(x.get('category') or '')} · {stars}{link}\n"
                     f"🌐 {fmt.esc(site_line(x))}\n"
                     f"📞 {fmt.esc(contact(x))}\n"
                     f"Why: {fmt.esc(x['why'])}\nSell: {fmt.esc(x['sell'])}\n")
    lines.append(f"<i>Picked by: no website, only a social page, or an old website (I opened each one: mobile, "
                 f"https, year, WhatsApp, booking form, speed), how busy they are (reviews), and reviews that complain "
                 f"about calls or bookings. Max 2 per business type. To change types send "
                 f"/leads {fmt.esc(city)}: dentist, gym, hotel</i>")
    telegram.send(fmt.Html("\n".join(lines)), buttons=[[("📲 One by one, message ready", f"lead:next:{city}"[:64])],
                                                    [("✅ Make the 100 CSV", f"leads:full:{city}"[:64])]])


def send_csv(city: str, leads: list[dict]) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / f"{city.lower().replace(' ', '-')}-leads.csv"
        with open(f, "w", newline="", encoding="utf-8-sig") as h:  # -sig: Excel opens Telugu/₹ correctly
            w = csv.writer(h)
            w.writerow(["rank", "name", "type", "phone", "whatsapp", "email", "website", "website_check", "sell",
                        "why", "rating", "reviews", "score", "address", "maps_link"])
            for i, x in enumerate(leads, 1):
                site = x.get("site") or {}
                check = site_line(x).partition(" (")[2].rstrip(")") or ("no website" if not x.get("website") else "")
                w.writerow([i, x["name"], x.get("category") or "", x.get("phone") or "", wa(x.get("phone") or ""),
                            ", ".join(site.get("emails") or []), x.get("website") or "none", check, x["sell"], x["why"],
                            x.get("rating") or "", x.get("reviews") or 0, x["score"], x.get("address") or "",
                            x.get("link") or ""])
        telegram.send_document(str(f), f"📋 {len(leads)} leads in {city}, best first (websites, CRMs, automations). "
                                       f"First contact is yours; tell me who replies and I'll help with the pitch.")


def run(arg: str = "") -> str:
    p = parse(arg)
    city, types = p["city"], p["types"]
    if p["full"]:
        state = _load(city)
        if len(ranked(state, types)) < 130:  # not enough yet: search the remaining business types
            state = gather(city, types, batches=3)
        leads = ranked(state, types, check=160)[:100]
        _save(city, state)
        if not leads:
            telegram.send(f"🎯 I couldn't find usable businesses in {city} on Google Maps right now. I'll try again "
                          f"if you send /leads {city} 100 later.")
            return "no leads"
        send_csv(city, leads)
        return f"csv sent ({len(leads)} leads)"
    state = gather(city, types, batches=SAMPLE_BATCHES)
    if len(ranked(state, types)) < 10:  # too few from the first batch: one more
        state = gather(city, types, batches=1)
    pool = ranked(state, types, check=60)
    _save(city, state)
    picks = diverse(pool, 10)
    if not picks:
        telegram.send(f"🎯 Google Maps gave me nothing usable for {city} right now (the scraper may be blocked). "
                      f"Send /leads {city} again in an hour.")
        return "no leads"
    send_sample(city, picks, len(state["leads"]))
    return f"sample sent ({len(picks)} of {len(pool)})"


def start(arg: str) -> str:
    """From Telegram (a command or the CSV button): start the manual `leads` job; the scraper needs a few minutes."""
    import os

    import requests

    p = parse(arg)
    from . import companies

    co = companies.find(p["city"])
    if co:  # "/leads Offdefault" once searched Maps for a town called Offdefault (and found Seattle)
        return (f"🎯 /leads needs a city, e.g. /leads Tirupati. For {co['name']}'s clients I run the client room "
                f"instead: /clients {co['name']}")
    if not p["full"] and not p["types"]:  # leads already found here: the next one now, with its message (no waiting)
        from . import outreach

        if outreach.pool(p["city"]):
            return outreach.serve(p["city"])
    topic = f"{p['city']}{' 100' if p['full'] else ''}{': ' + ', '.join(p['types']) if p['types'] else ''}"
    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    ok = False
    if tok and repo:
        try:
            r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/manual.yml/dispatches", timeout=30,
                              headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                              json={"ref": "main", "inputs": {"job": "leads", "topic": topic[:200]}})
            ok = r.status_code == 204
        except Exception as e:  # noqa: BLE001
            log.warning("Couldn't start the leads job: %s", e)
    if not ok:
        return "⚠️ I couldn't start the lead search just now. Try /leads again in a few minutes."
    what = f"the best 100 in {p['city']} as a CSV" if p["full"] else f"10 sample leads in {p['city']} with reasons"
    return f"🎯 Searching Google Maps for {what}. It takes about 10 to 20 minutes; I'll send it here."
