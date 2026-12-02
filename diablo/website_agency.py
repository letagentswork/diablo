"""Offdefault's AI website agency: find local businesses without a website, build each one a free demo homepage,
and hand the owner a ready pitch; promotional and (with the client's OK) client-work content goes to Let Agents Work.

Weekly (Mondays after 10:00 IST) or /agency run:
  1. Maps prospecting (diablo/maps.py, google-maps-scraper): a few niche x city queries -> businesses with 5+ reviews
     and no website (or only a social page) -> kv agency_lead:<id> (encrypted memory).
  2. The best 2 new leads get a demo homepage: one self-contained HTML page built with the website skills
     (taste-skill, ui-ux-pro-max, design-motion-principles, design-md-library) -> sent to the owner as a file with a
     ready WhatsApp/email pitch. He sends it himself (first contact is always his).
  3. A reel idea for Let Agents Work ("we built a dentist's website in 60 seconds with AI", no client named)
     waits for his tap like every proposal. Client-work content only after that client says yes.
"""
from __future__ import annotations

import json
import logging
import re
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import db, fmt, knowledge, llm, telegram
from .config import settings

log = logging.getLogger("diablo.website_agency")
DEFAULTS = {"cities": ["Chennai", "Tirupati", "Bengaluru", "Hyderabad"],
            "niches": ["dentist", "beauty salon", "gym", "physiotherapy clinic", "restaurant", "real estate agent",
                       "coaching centre", "pet clinic"],
            "queries_per_run": 4, "demos_per_run": 2}

DEMO = """You are Offdefault's web designer. Build a beautiful, modern, mobile-first homepage for this local business,
as a free demo to show them what they could have. Follow these playbooks:
{skills}

THE BUSINESS (from its public Google Maps listing): {lead}

Rules: ONE self-contained HTML file (inline CSS, no external images: use gradients, shapes and inline SVG icons;
Google Fonts link allowed). Sections: hero with a clear promise and a call/WhatsApp button (use the listing's phone),
services for this kind of business, why choose them (from the rating/reviews count, no invented awards),
a short testimonial placeholder marked [sample], location + hours placeholder, footer "Demo by Offdefault".
Never invent prices, awards or reviews. Tasteful motion (CSS only, respects prefers-reduced-motion).
Return only the HTML, starting with <!doctype html>."""

PITCH = """Write a short, warm WhatsApp message (max 70 words) from Sanjay at Offdefault to {name} ({category} in
{city}), who has no website. Mention we made them a free demo homepage (attached), ask if they'd like to see it live.
No pressure, no fake urgency, plain English. Return only the message."""


def _cfg() -> dict:
    return {**DEFAULTS, **((settings().get("website_agency") or {}))}


def _now_ist() -> datetime:
    return datetime.now(ZoneInfo(settings().get("timezone", "Asia/Kolkata")))


def leads(status: str | None = None) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT value FROM kv WHERE key LIKE 'agency_lead:%' ORDER BY key").fetchall()
    out = [json.loads(v) for (v,) in rows]
    return [x for x in out if status is None or x.get("status") == status]


def _save(lead: dict) -> None:
    with db.connect() as conn:
        db.kv_set(conn, f"agency_lead:{lead['id']}", json.dumps(lead, ensure_ascii=False))


def _id(x: dict) -> str:
    return re.sub(r"[^a-z0-9]+", "-", f"{x['name']}-{x.get('address', '')[:30]}".lower()).strip("-")[:70]


def prospect() -> int:
    """Run the Maps queries for this week; store new no-website businesses. Returns how many were new."""
    from . import maps

    c = _cfg()
    with db.connect() as conn:
        n = int(db.kv_get(conn, "agency_query_idx") or 0)
        db.kv_set(conn, "agency_query_idx", str(n + c["queries_per_run"]))
    pairs = [(niche, city) for city in c["cities"] for niche in c["niches"]]
    batch = [pairs[(n + i) % len(pairs)] for i in range(c["queries_per_run"])]
    found = maps.without_website(maps.search([f"{niche} in {city}" for niche, city in batch]))
    known = {x["id"] for x in leads()}
    new = 0
    for x in found:
        x["id"] = _id(x)
        if x["id"] in known:
            continue
        x.update(status="new", city=next((city for _, city in batch if city.lower() in x.get("address", "").lower()), ""),
                 at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        _save(x)
        new += 1
    return new


def demo_html(lead: dict) -> str:
    skills = "\n".join("- " + knowledge.excerpt(s, 600) for s in ("taste-skill", "ui-ux-pro-max", "design-motion-principles"))
    info = {k: lead.get(k) for k in ("name", "category", "address", "phone", "rating", "reviews")}
    html = llm.ask(DEMO.format(skills=skills, lead=json.dumps(info, ensure_ascii=False)), max_tokens=8000)
    m = re.search(r"<!doctype html.*</html>", html or "", re.S | re.I)
    return m.group(0) if m else ""


def make_demos(k: int | None = None) -> list[str]:
    """Demo homepages for the best new leads, sent to the owner with a ready pitch. Returns their names."""
    from . import strategist

    todo = sorted(leads("new"), key=lambda x: -(x.get("reviews") or 0))[:k or _cfg()["demos_per_run"]]
    done = []
    for lead in todo:
        html = demo_html(lead)
        if not html:
            continue
        pitch = (llm.ask(PITCH.format(name=lead["name"], category=lead.get("category") or "business",
                                      city=lead.get("city") or "your city"), max_tokens=300) or "").strip()
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / f"{lead['id'][:40]}-demo.html"
            f.write_text(html, encoding="utf-8")
            telegram.send_document(str(f), f"\U0001f310 Free demo site for {lead['name']} ({lead.get('category', '')}, "
                                           f"{lead.get('rating') or '?'}★ from {lead.get('reviews') or 0} reviews, no website)")
        wa = telegram.wa_link(lead.get("phone") or "", pitch)
        telegram.send(fmt.Html(f"<b>Pitch for {fmt.esc(lead['name'])}</b> · {fmt.esc(lead.get('phone') or 'no phone listed')}\n"
                               f"{fmt.esc(pitch)}\n\n<i>Tap to open WhatsApp with this ready, attach the demo, and send it "
                               f"yourself: first contact is yours. Tell me \"{fmt.esc(lead['name'][:30])} replied\" and I'll take it from there.</i>"),
                      buttons=[[("\U0001f4ac Send on WhatsApp", wa)]] if wa else None)
        lead.update(status="demo_sent_to_owner", demo_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        _save(lead)
        done.append(lead["name"])
    if done:  # promotional content for Let Agents Work (no client named), for his tap
        strategist.offer({"kind": "reel", "title": f"Reel: we built a {todo[0].get('category') or 'local business'}'s website in 60 seconds with AI",
                          "why": "Offdefault's website agency in action; drives website enquiries to Offdefault",
                          "payload": {"topic": f"We built a {todo[0].get('category') or 'local business'} a full website in 60 seconds with AI (Offdefault)"}},
                         company="offdefault")
    return done


def due(now: datetime | None = None) -> bool:
    now = now or _now_ist()
    with db.connect() as conn:
        week = db.kv_get(conn, "agency_week")
    return now.weekday() == 0 and now.hour >= 10 and week != now.strftime("%G-W%V")


def tick(force: bool = False) -> str | None:
    if not force and not due():
        return None
    with db.connect() as conn:
        db.kv_set(conn, "agency_week", _now_ist().strftime("%G-W%V"))
    new = prospect()
    demos = make_demos()
    return f"Website agency: {new} new leads, demos for {', '.join(demos) or 'none'}"


def command(arg: str = "") -> str:
    """/agency · /agency run"""
    if arg.strip().lower().startswith("run"):
        return tick(force=True) or "Nothing to do."
    all_ = leads()
    by = {}
    for x in all_:
        by[x.get("status")] = by.get(x.get("status"), 0) + 1
    return (f"\U0001f310 Offdefault AI website agency\nLeads found: {len(all_)} ({', '.join(f'{v} {k}' for k, v in by.items()) or 'none yet'})\n"
            f"Every Monday I find local businesses with no website on Google Maps, build the best two a free demo "
            f"homepage and send you a ready pitch. /agency run does it now.")
