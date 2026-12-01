"""Carrera: grows income beyond products — affiliate links, a public media kit, sponsor prospects and
pitches, paid deals (reels and paid posts in our Agent Lab community / newsletter), and one small new-income
experiment a week.

Everything public or sent to a person goes through ledger.queue_approval. Diablo calls:
tick(), morning(), sheet_tab()/sheet_tabs(), health(), command(cmd, arg), links_for_reel(reel_id),
sponsored_topics(). See docs/integration/carrera.md.
"""
from __future__ import annotations

import csv
import html
import json
import logging
import re
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

from .. import db, llm
from ..config import settings
from . import ledger

log = logging.getLogger("diablo.carrera")

NAME = "Carrera"
ROLE = "Grows income from affiliate links, paid collabs with AI tools, a media kit and weekly income experiments."
AGENT = "carrera"
DATA = Path(__file__).with_name("carrera_data")
CONTACT_EMAIL = "letagentswork@gmail.com"
INSTAGRAM_URL = "https://www.instagram.com/letagentswork/"
DISCLOSURE = "Some links are affiliate links — I may earn a commission at no extra cost to you."
AD_LABEL = ("Use Instagram's 'Paid partnership' label (Add paid partnership label + tag the brand) and start the "
            "caption with 'Ad' — required by ASCI (India) and FTC rules.")
AMBIGUOUS = {"make", "bolt", "cursor", "gamma", "notion"}  # plain English words: match only mid-sentence, capitalised

DEFAULTS = {
    "min_followers_to_pitch": 3000,
    "pitches_per_week": 5,
    "followup_days": 6,
    "experiment_days": 7,
    "cpm_low": 10,
    "cpm_high": 25,
    "min_rate": 50,
    "affiliate_links": {},     # {tool: url} — same as "/aff <tool> <url>"
    "subid_param": {},         # {tool: query param} the program's dashboard documents for sub-ids
    "prospect_query": "AI tools sponsoring Instagram creators 2026",
    "community_cpm": 20,       # $ per 1,000 community members (Telegram + Discord) for one sponsored post
    "newsletter_cpm": 30,      # $ per 1,000 newsletter subscribers for one sponsor slot
    "community_min_rate": 10,  # floor for community/newsletter slots
    "bundle_discount": 0.15,   # bundle = reel integration + community post + newsletter slot, minus this
    "advertise_monthly": True,  # monthly "brands: advertise in our community" post (first one needs approval)
}
SPONSORED_LABEL = "📢 Sponsored"
COMMUNITY_WORDS = re.compile(r"(?i)community|newsletter|agent ?lab|telegram|discord")

SCHEMA = """
CREATE TABLE IF NOT EXISTS affiliates (
    tool          TEXT PRIMARY KEY,
    aliases       TEXT,
    program_url   TEXT,
    program_state TEXT,                 -- open | apply | paused | no_program | no_public_program
    signup_status TEXT NOT NULL DEFAULT 'not_joined',  -- not_joined | applied | joined
    link          TEXT,
    commission    TEXT,
    notes         TEXT,
    updated_at    TEXT
);
CREATE TABLE IF NOT EXISTS prospects (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    company       TEXT NOT NULL,
    key           TEXT NOT NULL UNIQUE, -- lower-cased company
    site          TEXT,
    contact_url   TEXT,                 -- published partnerships/contact page
    contact_email TEXT,                 -- published business email only
    evidence      TEXT,
    fit           INTEGER,
    status        TEXT NOT NULL DEFAULT 'new',  -- new | pitched | replied | deal | no
    queued_at     TEXT,                 -- a pitch/follow-up is waiting for approval
    followups     INTEGER DEFAULT 0,
    last_contact  TEXT,
    created_at    TEXT,
    updated_at    TEXT
);
CREATE TABLE IF NOT EXISTS deals (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    company       TEXT NOT NULL,
    amount        REAL NOT NULL,
    currency      TEXT NOT NULL DEFAULT 'USD',
    deliverable   TEXT,
    due           TEXT,
    status        TEXT NOT NULL DEFAULT 'won',  -- won | delivered | paid
    reel_id       INTEGER,
    lead_id       INTEGER,
    created_at    TEXT,
    paid_at       TEXT
);
CREATE TABLE IF NOT EXISTS experiments (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    idea          TEXT NOT NULL,
    plan          TEXT,
    metric        TEXT,
    target        TEXT,
    status        TEXT NOT NULL DEFAULT 'running',  -- running | review | done
    started_at    TEXT,
    result        TEXT,
    revenue       REAL,
    ended_at      TEXT
);
"""


# ----------------------------------------------------------------------------- setup

def _cfg() -> dict:
    return {**DEFAULTS, **((settings() or {}).get("carrera") or {})}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", (name or "").lower())


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    ledger.ensure_tables(conn)
    cols = {r[1] for r in conn.execute("PRAGMA table_info(deals)")}
    for col in ("kind", "post_status", "post_text"):  # kind: reel | community | bundle; post: drafted..posted
        if col not in cols:
            conn.execute(f"ALTER TABLE deals ADD COLUMN {col} TEXT")
    if db.kv_get(conn, "carrera.seeded") != _seed_version():
        _seed(conn)


def _seed_version() -> str:
    return str(int((DATA / "affiliates.csv").stat().st_mtime))


def _seed(conn) -> None:
    """Load carrera_data/affiliates.csv. Keeps the owner's signup status and links."""
    with open(DATA / "affiliates.csv", encoding="utf-8") as f:
        for r in csv.DictReader(f):
            conn.execute(
                """INSERT INTO affiliates (tool, aliases, program_url, program_state, commission, notes, updated_at)
                   VALUES (?,?,?,?,?,?,?) ON CONFLICT(tool) DO UPDATE SET aliases=excluded.aliases,
                   program_url=excluded.program_url, program_state=excluded.program_state,
                   commission=excluded.commission, notes=excluded.notes""",
                (r["tool"], r["aliases"], r["program_url"], r["status_note"], r["commission"], r["notes"], db.now()))
    db.kv_set(conn, "carrera.seeded", _seed_version())


def _send_email(to: str, subject: str, body: str) -> None:
    from .gmail import send_gmail  # Testarossa's module; imported lazily

    send_gmail(to, subject, body)


# ----------------------------------------------------------------------------- affiliates

def _find_tool(conn, name: str):
    k = _key(name)
    for r in conn.execute("SELECT * FROM affiliates"):
        names = [r["tool"], *(r["aliases"] or "").split("|")]
        if k in {_key(n) for n in names if n}:
            return r
    return None


def affiliate_link(tool: str) -> str | None:
    """The owner's link for a tool, only once joined (settings carrera.affiliate_links wins)."""
    links = {_key(k): v for k, v in (_cfg().get("affiliate_links") or {}).items()}
    with db.connect() as conn:
        ensure_tables(conn)
        r = _find_tool(conn, tool)
    if r is not None and _key(r["tool"]) in links:
        return links[_key(r["tool"])]
    if _key(tool) in links:
        return links[_key(tool)]
    return r["link"] if r is not None and r["signup_status"] == "joined" and r["link"] else None


def set_affiliate(tool: str, link: str | None, status: str = "joined") -> str:
    """Store the owner's affiliate link (marks the program joined). Returns the canonical tool name."""
    if link and not re.match(r"^https://\S+$", link):
        raise ValueError("link must start with https://")
    if status not in ("not_joined", "applied", "joined"):
        raise ValueError("status must be not_joined | applied | joined")
    with db.connect() as conn:
        ensure_tables(conn)
        r = _find_tool(conn, tool)
        name = r["tool"] if r is not None else tool.strip()
        conn.execute(
            """INSERT INTO affiliates (tool, signup_status, link, updated_at) VALUES (?,?,?,?)
               ON CONFLICT(tool) DO UPDATE SET signup_status=excluded.signup_status, link=excluded.link,
               updated_at=excluded.updated_at""", (name, status, link, db.now()))
    return name


def _tracked(tool: str, link: str, reel_id: int | None) -> str:
    """Add the program's sub-id parameter (only where settings say the program supports one)."""
    param = {_key(k): v for k, v in (_cfg().get("subid_param") or {}).items()}.get(_key(tool))
    if not param or reel_id is None:
        return link
    return f"{link}{'&' if '?' in link else '?'}{param}=reel_{reel_id}"


def _mentions(text: str, names: list[str]) -> bool:
    for n in names:
        if not n:
            continue
        if _key(n) in AMBIGUOUS and "." not in n:
            # case-sensitive, and not the first word of a sentence ("Make your agent..." is not the tool)
            for m in re.finditer(rf"\b{re.escape(n[:1].upper() + n[1:])}\b", text):
                before = text[:m.start()].rstrip()
                if before and before[-1] not in ".!?:\n\"'#-*>":
                    return True
        elif re.search(rf"(?<![\w.]){re.escape(n)}(?![\w])", text, re.I):
            return True
    return False


def _reel_text(conn, reel_id: int) -> str:
    row = conn.execute("SELECT script_json, guide_path FROM reels WHERE id=?", (reel_id,)).fetchone()
    if not row:
        return ""
    parts = []
    try:
        s = json.loads(row["script_json"] or "{}")
        parts += [s.get("title", ""), s.get("hook", ""), s.get("caption", "")]
        parts += [sc.get("narration", "") for sc in s.get("scenes", [])]
    except ValueError:
        pass
    if row["guide_path"]:
        from ..config import GUIDES_DIR, ROOT

        p = Path(row["guide_path"])
        for cand in (p, ROOT / p, GUIDES_DIR / p.name):
            if cand.is_file():
                parts.append(cand.read_text(encoding="utf-8"))
                break
    return "\n".join(x for x in parts if x)


def links_for_reel(reel_id: int) -> list[dict]:
    """Tools mentioned in the reel's script/guide that we hold a link for.

    Returns [{"tool", "url", "commission", "disclosure"}]; the lead puts these into the guide/DM
    together with `disclosure` (same text on every item).
    """
    with db.connect() as conn:
        ensure_tables(conn)
        text = _reel_text(conn, reel_id)
        tools = [dict(r) for r in conn.execute("SELECT * FROM affiliates ORDER BY tool")]
    out = []
    for t in tools:
        if not _mentions(text, [t["tool"], *(t["aliases"] or "").split("|")]):
            continue
        link = affiliate_link(t["tool"])
        if link:
            out.append({"tool": t["tool"], "url": _tracked(t["tool"], link, reel_id),
                        "commission": t["commission"], "disclosure": DISCLOSURE})
    return out


def record_commission(tool: str, amount: float, currency: str = "USD", note: str | None = None) -> bool:
    """Owner-reported affiliate commission ("/earn make 23.5 USD") -> ledger revenue row."""
    with db.connect() as conn:
        ensure_tables(conn)
        r = _find_tool(conn, tool)
    name = (r["tool"] if r is not None else tool).lower()
    return ledger.record_revenue(AGENT, f"affiliate:{name}", "commission", float(amount), currency.upper(),
                                 ref=f"earn-{uuid.uuid4().hex[:10]}", note=note or "reported by owner")


def affiliates() -> list[dict]:
    with db.connect() as conn:
        ensure_tables(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM affiliates ORDER BY signup_status DESC, tool")]


# ----------------------------------------------------------------------------- media kit

def _followers() -> int | None:
    """Latest Instagram follower count: follower_history (Goal agent) first, else a live Graph read."""
    with db.connect() as conn:
        has = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='follower_history'").fetchone()
        if has:
            row = conn.execute("SELECT instagram FROM follower_history WHERE instagram IS NOT NULL "
                               "ORDER BY date DESC LIMIT 1").fetchone()
            if row:
                return int(row[0])
    try:
        from .. import meta

        n = (meta.diagnose().get("account") or {}).get("followers_count")
        return int(n) if n is not None else None
    except Exception as e:  # noqa: BLE001 - missing token etc.
        log.info("followers unavailable: %s", e)
        return None


def _num(v) -> float:
    try:
        return float(v or 0)
    except (TypeError, ValueError):
        return 0.0


def stats() -> dict:
    """Numbers for the media kit and pitches, from stored reel insights."""
    with db.connect() as conn:
        rows = conn.execute("SELECT id, keyword, script_json, insights_json FROM reels "
                            "WHERE status='posted' AND insights_json IS NOT NULL").fetchall()
    reels = []
    for r in rows:
        try:
            ins = json.loads(r["insights_json"] or "{}")
            title = json.loads(r["script_json"] or "{}").get("title") or r["keyword"] or f"Reel {r['id']}"
        except ValueError:
            continue
        reels.append({"id": r["id"], "title": title, "keyword": r["keyword"], "views": _num(ins.get("views")),
                      "reach": _num(ins.get("reach")), "saves": _num(ins.get("saved")),
                      "shares": _num(ins.get("shares")), "url": ins.get("permalink") or INSTAGRAM_URL})
    avg = (lambda k: round(mean(x[k] for x in reels)) if reels else 0)
    best = sorted(reels, key=lambda x: x["views"], reverse=True)[:3]
    return {"followers": _followers(), "reels": len(reels), "avg_views": avg("views"), "avg_reach": avg("reach"),
            "avg_saves": avg("saves"), "avg_shares": avg("shares"), "best": best}


def rates(avg_views: float) -> dict[str, tuple[int, int]]:
    """'from $X' prices: CPM $cpm_low-$cpm_high per 1k average views, floored at min_rate."""
    c = _cfg()
    formats = {"Dedicated reel": 1.0, "Integration (30-45s inside a reel)": 0.6,
               "Story set (3 frames + link)": 0.4, "Guide placement (link + section)": 0.3}
    out = {}
    for name, mult in formats.items():
        lo = max(c["min_rate"], round(avg_views / 1000 * c["cpm_low"] * mult))
        hi = max(lo, round(avg_views / 1000 * c["cpm_high"] * mult))
        out[name] = (int(lo), int(hi))
    return out


def _audience() -> dict:
    """Community + newsletter sizes from Miura ({newsletter, telegram, discord, total}; zeros when unknown)."""
    try:
        from ..growth import miura  # noqa: PLC0415

        return miura.audience()
    except Exception as e:  # noqa: BLE001
        log.info("audience unavailable: %s", e)
        return {"newsletter": 0, "telegram": 0, "discord": 0, "total": 0}


def community_rates(aud: dict | None = None, avg_views: float | None = None) -> dict[str, int]:
    """'from $X' prices for paid community slots: members/1000 * CPM, floored at community_min_rate ($10)."""
    c = _cfg()
    aud = aud or _audience()
    floor = int(c["community_min_rate"])
    members = (aud.get("telegram") or 0) + (aud.get("discord") or 0)
    post = max(floor, round(members / 1000 * float(c["community_cpm"])))
    news = max(floor, round((aud.get("newsletter") or 0) / 1000 * float(c["newsletter_cpm"])))
    views = stats()["avg_views"] if avg_views is None else avg_views
    reel = rates(views)["Integration (30-45s inside a reel)"][0]
    bundle = max(floor, round((reel + post + news) * (1 - float(c["bundle_discount"]))))
    return {"Sponsored post in Agent Lab": int(post), "Newsletter sponsor slot": int(news),
            "Bundle (reel + community + newsletter)": int(bundle)}


def _community_offer(aud: dict | None = None) -> str:
    """One line about paid community slots for pitches ('' until the community has members)."""
    aud = aud or _audience()
    if not aud.get("total"):
        return ""
    r = community_rates(aud)
    return (f"Agent Lab community ({aud['telegram'] + aud['discord']} members on Telegram/Discord) and the Friday "
            f"newsletter ({aud['newsletter']} subscribers): sponsored post from ${r['Sponsored post in Agent Lab']}, "
            f"newsletter slot from ${r['Newsletter sponsor slot']}, bundle from ${r['Bundle (reel + community + newsletter)']}")


def _topics() -> list[str]:
    with db.connect() as conn:
        kws = [r[0] for r in conn.execute("SELECT topic FROM content_map WHERE status IN ('made','posted') "
                                          "ORDER BY score DESC LIMIT 6")]
    niche = ((settings() or {}).get("brand") or {}).get("niche") or "AI agents, automation workflows and AI tools"
    return kws or [t.strip() for t in re.split(r",| and ", niche) if t.strip()]


def media_kit_html() -> str:
    from ..publish import guides

    s = stats()
    e = html.escape
    fmt = lambda n: f"{int(n):,}" if n is not None else "—"  # noqa: E731
    best = "".join(f'<li><a class="card" href="{e(b["url"])}"><b>{e(b["title"])}</b>'
                   f'<span>{fmt(b["views"])} views · {fmt(b["saves"])} saves</span></a></li>' for b in s["best"]) \
        or "<li>First reels are live; numbers fill in as insights arrive.</li>"
    price = "".join(f"<li><b>{e(k)}</b> — from ${lo:,}</li>" for k, (lo, _hi) in rates(s["avg_views"]).items())
    aud = _audience()
    if aud["total"]:
        price += "".join(f"<li><b>{e(k)}</b> — from ${v:,}</li>" for k, v in community_rates(aud, s["avg_views"]).items())
    body = (
        '<p class="kicker">Media kit</p><h1>Work with <em>Let Agents Work</em></h1>'
        '<p class="lede">Faceless reels and free step-by-step guides on AI agents and automation workflows — '
        'tools shown doing real work, not hype.</p>'
        f'<h2>Audience</h2><ul><li><b>{fmt(s["followers"])}</b> Instagram followers (@letagentswork)</li>'
        f'<li><b>{fmt(s["avg_views"])}</b> average views · <b>{fmt(s["avg_reach"])}</b> average reach · '
        f'<b>{fmt(s["avg_saves"])}</b> average saves per reel (last {s["reels"]} reels)</li>'
        f'<li>Topics: {e(", ".join(_topics()))}</li>'
        + (f'<li><b>{fmt(aud["telegram"] + aud["discord"])}</b> members in Agent Lab, our community on Telegram and '
           f'Discord · <b>{fmt(aud["newsletter"])}</b> newsletter subscribers (every Friday)</li>' if aud["total"] else "")
        + '</ul>'
        f'<h2>Best reels</h2><ul class="cards">{best}</ul>'
        f'<h2>Formats &amp; rates</h2><ul>{price}</ul>'
        '<p>Every sponsored reel carries Instagram\'s Paid partnership label and an "Ad" disclosure; community and '
        'newsletter posts are clearly labelled "Sponsored". '
        'We only feature tools we have tested.</p>'
        f'<h2>Contact</h2><p><a href="mailto:{CONTACT_EMAIL}">{CONTACT_EMAIL}</a></p>'
        f'<p class="made">Numbers updated {e(_now().date().isoformat())} from Instagram Insights.</p>')
    return guides._render("Media kit", "Partner with Let Agents Work: audience, numbers, formats and rates.",
                          media_kit_url(), body)


def media_kit_url() -> str:
    from ..publish import guides

    try:
        return f"{guides._site_root()}media-kit/"
    except Exception:  # noqa: BLE001 - pages repo not configured yet
        return INSTAGRAM_URL


def publish_media_kit(force: bool = False) -> str | None:
    """Write /media-kit/ on the guides site. The first publish waits for the owner's approval.

    Returns the URL when published, None when queued for approval or already waiting.
    """
    with db.connect() as conn:
        ensure_tables(conn)
        approved = db.kv_get(conn, "carrera.media_kit_approved") == "1"
        queued = db.kv_get(conn, "carrera.media_kit_queued") == "1"
    if not approved and not force:
        if not queued:
            s = stats()
            ledger.queue_approval(AGENT, "carrera.publish_media_kit", "Publish media kit page",
                                  f"Public page {media_kit_url()} with {s['followers']} followers, "
                                  f"{s['avg_views']} avg views, rates from formula. Refreshes weekly after this.", {})
            with db.connect() as conn:
                db.kv_set(conn, "carrera.media_kit_queued", "1")
        return None
    from ..publish import guides

    guides._gh_put("media-kit/index.html", media_kit_html(), "carrera: refresh media kit")
    with db.connect() as conn:
        db.kv_set(conn, "carrera.media_kit_approved", "1")
        db.kv_set(conn, "carrera.media_kit_at", db.now())
    return media_kit_url()


@ledger.register_action("carrera.publish_media_kit")
def _act_media_kit(payload: dict) -> None:
    publish_media_kit(force=True)


def go_page_html(tool: str, link: str) -> str:
    """Tiny redirect page for /go/<tool>/ (no counter: GitHub Pages is static)."""
    e = html.escape(link)
    return (f'<!DOCTYPE html><html><head><meta charset="utf-8"><meta name="robots" content="noindex">'
            f'<meta http-equiv="refresh" content="0; url={e}"><link rel="canonical" href="{e}">'
            f'<title>{html.escape(tool)}</title></head><body><p>Taking you to <a rel="sponsored nofollow" '
            f'href="{e}">{html.escape(tool)}</a>…</p><p><small>{html.escape(DISCLOSURE)}</small></p></body></html>')


def publish_go_pages() -> list[str]:
    """Write /go/<tool>/ redirect pages for every joined program. Returns the go URLs."""
    from ..publish import guides

    urls = []
    for a in affiliates():
        link = affiliate_link(a["tool"])
        if not link:
            continue
        slug = re.sub(r"[^a-z0-9]+", "-", a["tool"].lower()).strip("-")
        guides._gh_put(f"go/{slug}/index.html", go_page_html(a["tool"], link), f"carrera: go/{slug}")
        urls.append(f"{guides._site_root()}go/{slug}/")
    return urls


# ----------------------------------------------------------------------------- prospects

def _candidates() -> tuple[list[str], list[str]]:
    """Tool names/handles seen in competitor captions and our scripts (no LLM)."""
    with db.connect() as conn:
        ensure_tables(conn)
        caps = [r[0] for r in conn.execute("SELECT caption FROM competitor_posts WHERE caption IS NOT NULL "
                                           "ORDER BY views DESC LIMIT 200")]
        scripts = [r[0] for r in conn.execute("SELECT script_json FROM reels WHERE script_json IS NOT NULL "
                                              "ORDER BY id DESC LIMIT 50")]
        tools = [r[0] for r in conn.execute("SELECT tool FROM affiliates")]
    text = "\n".join(caps + scripts)
    handles = sorted({h for h in re.findall(r"@([A-Za-z0-9_.]{3,30})", text)})
    seen = [t for t in tools if _mentions(text, [t])]
    snippets = [c[:300] for c in caps if re.search(r"(?i)\b(ad|sponsored|partner|paid partnership|#ad)\b", c)][:20]
    return handles[:80] + seen, snippets


def build_prospects() -> int:
    """Weekly: grow the sponsor prospect list. One grounded search + one ask_json. Returns rows added."""
    cand, sponsored = _candidates()
    try:
        web = llm.grounded(f"{_cfg()['prospect_query']}. List AI/automation software companies that pay "
                           "Instagram/YouTube creators for sponsored posts, with their official partnerships page.")
    except Exception as e:  # noqa: BLE001
        log.warning("grounded search failed: %s", e)
        web = ""
    prompt = (
        "You find AI-tool companies likely to sponsor a small faceless Instagram account about AI agents and "
        "automation workflows.\n"
        f"Handles/tools seen in competitor captions and our scripts: {', '.join(cand) or 'none'}\n"
        f"Sponsored-looking competitor captions:\n{chr(10).join(sponsored) or 'none'}\n"
        f"Web research notes:\n{web[:4000]}\n\n"
        "Return a JSON array (max 15) of objects: company, site (homepage URL), contact_url (their PUBLISHED "
        "partnerships/creator/affiliate/contact page, or empty), contact_email (ONLY a business email the company "
        "itself publishes for partnerships/marketing, e.g. partners@...; empty if unsure — never guess or "
        "construct one, never a personal address), evidence (one line: why they sponsor/fit), fit (1-10 for an "
        "AI-agents audience). Software companies only, no agencies.")
    try:
        items = llm.ask_json(prompt, tier="fast", max_tokens=3000)
    except Exception as e:  # noqa: BLE001
        log.warning("prospect extraction failed: %s", e)
        return 0
    added = 0
    with db.connect() as conn:
        ensure_tables(conn)
        for p in items if isinstance(items, list) else []:
            company = str(p.get("company") or "").strip()
            if not company or not _key(company):
                continue
            email = str(p.get("contact_email") or "").strip()
            if email and not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", email, re.I):
                email = ""
            fit = max(1, min(10, int(_num(p.get("fit")) or 5)))
            conn.execute(
                """INSERT INTO prospects (company, key, site, contact_url, contact_email, evidence, fit, created_at,
                   updated_at) VALUES (?,?,?,?,?,?,?,?,?) ON CONFLICT(key) DO UPDATE SET
                   site=COALESCE(NULLIF(excluded.site,''), site),
                   contact_url=COALESCE(NULLIF(excluded.contact_url,''), contact_url),
                   contact_email=COALESCE(NULLIF(excluded.contact_email,''), contact_email),
                   updated_at=excluded.updated_at""",
                (company, _key(company), p.get("site") or "", p.get("contact_url") or "", email,
                 str(p.get("evidence") or "")[:300], fit, db.now(), db.now()))
            added += 1
    return added


def set_prospect_status(company: str, status: str) -> bool:
    """Owner updates a prospect after a reply: replied | deal | no | new."""
    if status not in ("new", "pitched", "replied", "deal", "no"):
        raise ValueError("bad status")
    with db.connect() as conn:
        ensure_tables(conn)
        cur = conn.execute("UPDATE prospects SET status=?, updated_at=? WHERE key=?", (status, db.now(), _key(company)))
        return cur.rowcount > 0


# ----------------------------------------------------------------------------- pitches

def pitching_allowed(followers: int | None = None) -> bool:
    followers = _followers() if followers is None else followers
    return followers is not None and followers >= int(_cfg()["min_followers_to_pitch"])


def queue_pitches(followers: int | None = None) -> int:
    """Draft up to pitches_per_week personalised pitches (one ask_json each) and queue them for approval."""
    if not pitching_allowed(followers):
        return 0
    s = stats()
    if followers is not None:
        s["followers"] = followers
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM prospects WHERE status='new' AND queued_at IS NULL AND contact_email<>'' "
            "AND contact_email IS NOT NULL ORDER BY fit DESC, id LIMIT ?", (int(_cfg()["pitches_per_week"]),))]
    kit = media_kit_url()
    offer = _community_offer()
    n = 0
    for p in rows:
        prompt = (
            "Write a short, honest sponsorship pitch email (max 120 words) from Let Agents Work (@letagentswork), a "
            "faceless Instagram/YouTube account making reels and free guides about AI agents and automation.\n"
            f"Company: {p['company']} ({p['site']}). Why they fit: {p['evidence']}\n"
            f"Real numbers (use exactly, do not inflate): {s['followers']} followers, {s['avg_views']} average views,"
            f" {s['avg_saves']} average saves per reel.\nMedia kit: {kit}\n"
            + (f"Also offer, in one line, our paid community slots: {offer}\n" if offer else "") +
            "Propose one concrete reel idea showing their tool doing real work. No flattery, no fake urgency. "
            f"Sign off as 'Let Agents Work team, {CONTACT_EMAIL}'. "
            'Return JSON {"subject": "...", "body": "..."}.')
        try:
            mail = llm.ask_json(prompt, tier="smart", max_tokens=800)
            subject, body = str(mail["subject"]).strip(), str(mail["body"]).strip()
        except Exception as e:  # noqa: BLE001
            log.warning("pitch for %s failed: %s", p["company"], e)
            continue
        payload = {"prospect_id": p["id"], "to": p["contact_email"], "subject": subject, "body": body,
                   "followup": False}
        ledger.queue_approval(AGENT, "carrera.send_pitch", f"Pitch {p['company']} (fit {p['fit']}/10)",
                              f"To: {p['contact_email']}\nSubject: {subject}\n\n{body}", payload)
        with db.connect() as conn:
            conn.execute("UPDATE prospects SET queued_at=? WHERE id=?", (db.now(), p["id"]))
        n += 1
    return n


def queue_followups() -> int:
    """One follow-up, followup_days after the first pitch, if no reply was logged. Template, no LLM."""
    cutoff = (_now() - timedelta(days=int(_cfg()["followup_days"]))).isoformat(timespec="seconds")
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM prospects WHERE status='pitched' AND followups=0 AND queued_at IS NULL "
            "AND last_contact<=?", (cutoff,))]
    slot = (f" (or a sponsored post in our Agent Lab community and newsletter, from "
            f"${community_rates()['Sponsored post in Agent Lab']})") if rows and _audience().get("total") else ""
    for p in rows:
        subject = f"Re: quick idea for {p['company']}"
        body = (f"Hi {p['company']} team,\n\nJust bumping my note from last week in case it got buried. Happy to "
                f"share a draft concept for a reel featuring {p['company']}{slot} — numbers and formats are here: "
                f"{media_kit_url()}\n\nIf it's not a fit right now, no worries at all.\n\n"
                f"Let Agents Work team\n{CONTACT_EMAIL}")
        ledger.queue_approval(AGENT, "carrera.send_pitch", f"Follow up {p['company']}",
                              f"To: {p['contact_email']}\nSubject: {subject}\n\n{body}",
                              {"prospect_id": p["id"], "to": p["contact_email"], "subject": subject, "body": body,
                               "followup": True})
        with db.connect() as conn:
            conn.execute("UPDATE prospects SET queued_at=? WHERE id=?", (db.now(), p["id"]))
    return len(rows)


@ledger.register_action("carrera.send_pitch")
def _act_send_pitch(payload: dict) -> None:
    """Approved pitch/follow-up: send via Gmail, update the prospect, upsert the collab lead."""
    try:
        _send_email(payload["to"], payload["subject"], payload["body"])
    except Exception:
        with db.connect() as conn:
            conn.execute("UPDATE prospects SET queued_at=NULL WHERE id=?", (payload["prospect_id"],))
        raise
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute(
            "UPDATE prospects SET status=CASE WHEN status='new' THEN 'pitched' ELSE status END, queued_at=NULL, "
            "followups=followups+?, last_contact=?, updated_at=? WHERE id=?",
            (1 if payload.get("followup") else 0, db.now(), db.now(), payload["prospect_id"]))
        p = conn.execute("SELECT * FROM prospects WHERE id=?", (payload["prospect_id"],)).fetchone()
    if p:
        ledger.upsert_lead(AGENT, "collab", f"prospect:{p['id']}", name=p["company"], company=p["company"],
                           contact=p["contact_email"], detail=p["evidence"], score=p["fit"], stage="contacted")


# ----------------------------------------------------------------------------- deals

def record_deal(company: str, amount: float, currency: str = "USD", deliverable: str = "", due: str | None = None) -> int:
    """A sponsor said yes ("/deal ..."). Creates a won lead; the deal shows in sponsored_topics()."""
    if due:
        datetime.strptime(due, "%Y-%m-%d")
    with db.connect() as conn:
        ensure_tables(conn)
        kind = deal_kind(deliverable)
        cur = conn.execute("INSERT INTO deals (company, amount, currency, deliverable, due, created_at, kind) "
                           "VALUES (?,?,?,?,?,?,?)",
                           (company, float(amount), currency.upper(), deliverable, due, db.now(), kind))
        deal_id = cur.lastrowid
        conn.execute("UPDATE prospects SET status='deal', updated_at=? WHERE key=?", (db.now(), _key(company)))
        pr = conn.execute("SELECT id, contact_email FROM prospects WHERE key=?", (_key(company),)).fetchone()
    lead = ledger.upsert_lead(AGENT, "collab", f"prospect:{pr['id']}" if pr else f"deal:{deal_id}",
                              name=company, company=company, contact=pr["contact_email"] if pr else None,
                              detail=deliverable, stage="won", value=float(amount), currency=currency.upper())
    with db.connect() as conn:
        conn.execute("UPDATE deals SET lead_id=? WHERE id=?", (lead, deal_id))
    if kind != "reel":
        try:
            queue_sponsored_post(deal_id)
        except Exception as e:  # noqa: BLE001 - the daily tick retries the draft
            log.warning("sponsored post draft for deal %s failed: %s", deal_id, e)
    return deal_id


def deal_kind(deliverable: str) -> str:
    """reel (default) | community (community/newsletter post only) | bundle (a reel plus community/newsletter)."""
    d = deliverable or ""
    if "bundle" in d.lower() or (COMMUNITY_WORDS.search(d) and re.search(r"(?i)reel|video|story", d)):
        return "bundle"
    return "community" if COMMUNITY_WORDS.search(d) else "reel"


def _deal_targets(d: dict) -> tuple[tuple[str, ...], bool]:
    """(community chat channels, newsletter slot?) a deal pays for."""
    text = (d.get("deliverable") or "").lower()
    if d.get("kind") == "bundle":
        return ("telegram", "discord"), True
    chats = ("telegram", "discord") if re.search(r"community|agent ?lab|telegram|discord", text) or \
        ("post" in text and "newsletter" not in text) else ()
    return chats, "newsletter" in text


def _money(amount: float, currency: str) -> str:
    return f"${amount:g}" if currency.upper() == "USD" else f"{amount:g} {currency.upper()}"


def queue_sponsored_post(deal_id: int) -> int | None:
    """Draft the sponsored community/newsletter post (one ask_json) and queue 'Sponsored post for <Brand> — $50'."""
    with db.connect() as conn:
        ensure_tables(conn)
        d = conn.execute("SELECT * FROM deals WHERE id=?", (deal_id,)).fetchone()
        if not d or d["post_status"]:
            return None
        d = dict(d)
        pr = conn.execute("SELECT site, evidence FROM prospects WHERE key=?", (_key(d["company"]),)).fetchone()
    site = (pr["site"] if pr else "") or ""
    chats, news = _deal_targets(d)
    got = llm.ask_json(
        f"Write a sponsored post for Agent Lab, the community of Let Agents Work (AI agents and automation "
        f"workflows for creators and small businesses). Sponsor: {d['company']} {site}. "
        f"{'What they do: ' + pr['evidence'] if pr and pr['evidence'] else ''}\nDeliverable: {d['deliverable']}.\n"
        "Max 600 characters, plain text, practical: what the tool does and one concrete way our audience can use it. "
        "Only facts you are sure of; no invented features, prices, numbers or discounts; no hype. "
        'Return JSON {"text": "...", "cta_label": "<max 4 words>"}', tier="fast", max_tokens=700)
    body = str((got or {}).get("text") or "").strip() if isinstance(got, dict) else ""
    if not body:
        raise RuntimeError("empty sponsored draft")
    text = (f"{SPONSORED_LABEL} · {d['company']}\n\n{body}\n\n"
            f"(Sponsored post: {d['company']} paid to appear here. We only feature tools that fit this community.)")
    where = [n.title() for n in chats] + (["newsletter"] if news else [])
    payload = {"deal_id": deal_id, "text": text, "names": list(chats), "newsletter": news, "brand": d["company"],
               "url": site if site.startswith("https://") else "", "cta": str(got.get("cta_label") or "")[:30]}
    aid = ledger.queue_approval(
        AGENT, "carrera.post_sponsored", f"Sponsored post for {d['company']} — {_money(d['amount'], d['currency'])}",
        f"Goes to: {', '.join(where) or 'Agent Lab'}{' on ' + d['due'] if d['due'] else ' right after approval'}\n\n{text}",
        payload)
    with db.connect() as conn:
        conn.execute("UPDATE deals SET post_status='queued', post_text=? WHERE id=?", (text, deal_id))
    return aid


def _today_ist() -> str:
    from zoneinfo import ZoneInfo  # noqa: PLC0415

    return _now().astimezone(ZoneInfo("Asia/Kolkata")).date().isoformat()


@ledger.register_action("carrera.post_sponsored")
def _act_post_sponsored(payload: dict) -> None:
    """Approved: post now (or on the due date) with the Sponsored label; the deal becomes 'delivered'."""
    with db.connect() as conn:
        ensure_tables(conn)
        d = conn.execute("SELECT due FROM deals WHERE id=?", (payload["deal_id"],)).fetchone()
        conn.execute("UPDATE deals SET post_status='scheduled', post_text=? WHERE id=?",
                     (json.dumps(payload), payload["deal_id"]))
    if d and d["due"] and d["due"] > _today_ist():
        return  # tick posts it on the due date
    _post_sponsored(payload)


def _post_sponsored(payload: dict) -> dict:
    from ..growth import community, miura  # noqa: PLC0415

    names = tuple(payload.get("names") or ())
    if payload.get("newsletter"):
        miura.add_newsletter_sponsor(payload["brand"], payload["text"], payload.get("url") or None)
    chans: dict = {}
    if names:
        if not community.connected(names) and not payload.get("newsletter"):
            raise RuntimeError("no community channel connected (COMMUNITY_CHAT_ID / DISCORD_WEBHOOK_URL)")
        buttons = [(payload.get("cta") or f"Visit {payload['brand']}", payload["url"])] if payload.get("url") else None
        chans = community.broadcast(payload["text"], buttons=buttons, names=names)
        if chans and all(str(v).startswith("error") for v in chans.values()):
            raise RuntimeError(f"sponsored post failed: {chans}")
        community._record("sponsored", f"deal-{payload['deal_id']}", payload["text"], "posted", chans)
    with db.connect() as conn:
        conn.execute("UPDATE deals SET post_status='posted', status=CASE WHEN status='won' AND kind='community' "
                     "THEN 'delivered' ELSE status END WHERE id=?", (payload["deal_id"],))
    return chans


def post_due_sponsored() -> int:
    """Daily: post approved sponsored posts whose due date has come; retry drafts that failed."""
    n = 0
    with db.connect() as conn:
        ensure_tables(conn)
        due = conn.execute("SELECT id, post_text FROM deals WHERE post_status='scheduled' AND COALESCE(due,'') <= ?",
                           (_today_ist(),)).fetchall()
        redo = [r[0] for r in conn.execute("SELECT id FROM deals WHERE kind IN ('community','bundle') "
                                           "AND post_status IS NULL AND status='won'")]
    for r in due:
        try:
            _post_sponsored(json.loads(r["post_text"]))
            n += 1
        except Exception as e:  # noqa: BLE001
            log.warning("sponsored post for deal %s failed: %s", r["id"], e)
    for did in redo:
        try:
            queue_sponsored_post(did)
        except Exception as e:  # noqa: BLE001
            log.warning("sponsored draft retry %s failed: %s", did, e)
    return n


def advertise_post() -> str:
    """Monthly 'brands: advertise in our community' post (template, no LLM). Returns the publish status."""
    from ..growth import community  # noqa: PLC0415

    aud = _audience()
    r = community_rates(aud)
    text = ("📣 Brands and AI tools: advertise in Agent Lab\n\n"
            f"Reach {aud['total']:,} people building with AI agents: our community on Telegram/Discord and the Friday "
            "newsletter.\n"
            f"• Sponsored post in Agent Lab: from ${r['Sponsored post in Agent Lab']}\n"
            f"• Newsletter sponsor slot: from ${r['Newsletter sponsor slot']}\n"
            f"• Bundle (reel + community + newsletter): from ${r['Bundle (reel + community + newsletter)']}\n\n"
            f"Every paid post is labelled Sponsored. Email {CONTACT_EMAIL} or see the media kit.")
    kit = media_kit_url()
    return community.publish("advertise", text, ref=_now().strftime("%Y-%m"),
                             buttons=[("Media kit & rates", kit)] if kit.startswith("https://") else None)


def sponsored_topics() -> list[dict]:
    """Open deals the lead must schedule: [{deal_id, company, deliverable, due, label, rules}]."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute("SELECT * FROM deals WHERE status='won' AND COALESCE(kind,'reel')<>'community' "
                            "ORDER BY COALESCE(due, '9999'), id").fetchall()
    return [{"deal_id": r["id"], "company": r["company"], "deliverable": r["deliverable"], "due": r["due"],
             "label": "Paid partnership", "caption_prefix": "Ad", "rules": AD_LABEL} for r in rows]


def mark_delivered(deal_id: int, reel_id: int | None = None) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("UPDATE deals SET status='delivered', reel_id=? WHERE id=? AND status='won'", (reel_id, deal_id))


def _find_deal(conn, ref: str):
    ref = ref.strip().lstrip("#")
    if ref.isdigit():
        return conn.execute("SELECT * FROM deals WHERE id=?", (int(ref),)).fetchone()
    for r in conn.execute("SELECT * FROM deals WHERE status<>'paid' ORDER BY id"):
        if _key(r["company"]) == _key(ref):
            return r
    return None


def mark_paid(ref: str) -> dict | None:
    """Sponsor paid ("/paid <id or company>") -> ledger revenue (kind=sponsorship). Returns the deal."""
    with db.connect() as conn:
        ensure_tables(conn)
        d = _find_deal(conn, ref)
        if not d:
            return None
        d = dict(d)
        if d["status"] != "paid":
            conn.execute("UPDATE deals SET status='paid', paid_at=? WHERE id=?", (db.now(), d["id"]))
    ledger.record_revenue(AGENT, f"sponsor:{_key(d['company'])}", "sponsorship", d["amount"], d["currency"],
                          ref=f"deal-{d['id']}", reel_id=d["reel_id"], note=d["deliverable"])
    return d


# ----------------------------------------------------------------------------- experiments

def propose_experiment() -> int | None:
    """Weekly: one small, legit, $0-cost income experiment, queued as 'Try: <idea>'."""
    with db.connect() as conn:
        ensure_tables(conn)
        past = [r[0] for r in conn.execute("SELECT idea FROM experiments ORDER BY id DESC LIMIT 10")]
    s = stats()
    prompt = (
        "Propose ONE small, legitimate, $0-cost experiment to earn new income for Let Agents Work, a faceless "
        f"Instagram account about AI agents/automation ({s['followers']} followers, {s['avg_views']} avg views). "
        "Examples: a paid Notion/n8n template, a micro-consult slot on Topmate, a workshop waitlist. Must be doable "
        "in one week by the owner with free tools, honest, no spam, no fake scarcity. "
        f"Avoid repeats of: {past or 'none'}.\n"
        'Return JSON {"idea": "<max 8 words>", "plan": "<3 short steps>", "metric": "<what to count>", '
        '"target": "<success threshold after 7 days>"}')
    try:
        x = llm.ask_json(prompt, tier="smart", max_tokens=600)
        idea = str(x["idea"]).strip()
    except Exception as e:  # noqa: BLE001
        log.warning("experiment proposal failed: %s", e)
        return None
    payload = {"idea": idea, "plan": str(x.get("plan", "")), "metric": str(x.get("metric", "")),
               "target": str(x.get("target", ""))}
    return ledger.queue_approval(AGENT, "carrera.start_experiment", f"Try: {idea}",
                                 f"{payload['plan']}\nMetric: {payload['metric']} · target: {payload['target']}",
                                 payload)


@ledger.register_action("carrera.start_experiment")
def _act_start_experiment(payload: dict) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("INSERT INTO experiments (idea, plan, metric, target, started_at) VALUES (?,?,?,?,?)",
                     (payload["idea"], payload.get("plan"), payload.get("metric"), payload.get("target"), db.now()))


def check_experiments() -> list[str]:
    """Experiments older than experiment_days: compute ledger revenue since start, ask the owner for the result."""
    cutoff = (_now() - timedelta(days=int(_cfg()["experiment_days"]))).isoformat(timespec="seconds")
    lines = []
    with db.connect() as conn:
        ensure_tables(conn)
        for e in conn.execute("SELECT * FROM experiments WHERE status='running' AND started_at<=?", (cutoff,)).fetchall():
            rev = conn.execute("SELECT COALESCE(SUM(amount),0) FROM revenue WHERE at>=? AND kind IN "
                               "('sale','commission','sponsorship','service')", (e["started_at"],)).fetchone()[0]
            conn.execute("UPDATE experiments SET status='review', revenue=? WHERE id=?", (rev, e["id"]))
            lines.append(f"Carrera: experiment #{e['id']} '{e['idea']}' is done — all revenue since start "
                         f"{rev:.2f}. Target was {e['target']}. Reply /exp {e['id']} <result>")
    return lines


def record_result(exp_id: int, result: str) -> bool:
    with db.connect() as conn:
        ensure_tables(conn)
        cur = conn.execute("UPDATE experiments SET status='done', result=?, ended_at=? WHERE id=?",
                           (result, db.now(), exp_id))
        return cur.rowcount > 0


# ----------------------------------------------------------------------------- contract

def _once(conn, key: str, value: str) -> bool:
    if db.kv_get(conn, key) == value:
        return False
    db.kv_set(conn, key, value)
    return True


def tick() -> list[str]:
    """Every 2 h: cheap daily checks; the weekly batch (≈1 grounded + ≤7 ask_json) runs once per ISO week."""
    lines: list[str] = []
    today = _now().date()
    week = "%d-W%02d" % today.isocalendar()[:2]
    with db.connect() as conn:
        ensure_tables(conn)
        daily = _once(conn, "carrera.daily", today.isoformat())
        weekly = _once(conn, "carrera.weekly", week)
    try:
        from . import affdesk  # one affiliate form a day + inbox watch for replies and payouts
        lines += affdesk.tick()
    except Exception as e:  # noqa: BLE001
        log.warning("affiliate desk failed: %s", e)
    if daily:
        try:
            n = queue_followups()
            if n:
                lines.append(f"Carrera: {n} follow-up(s) queued for approval")
            lines += check_experiments()
            posted = post_due_sponsored()
            if posted:
                lines.append(f"Carrera: {posted} sponsored community post(s) published")
            lines += _monthly_advertise()
        except Exception as e:  # noqa: BLE001
            lines.append(f"Carrera: daily check failed ({type(e).__name__})")
    if not weekly:
        return lines
    for label, fn in (("prospects", build_prospects), ("media kit", _weekly_media_kit),
                      ("pitches", _weekly_pitches), ("experiment", propose_experiment)):
        try:
            out = fn()
            if label == "prospects":
                lines.append(f"Carrera: {out} prospect(s) added/updated")
            elif label == "pitches" and isinstance(out, str):
                lines.append(out)
            elif label == "experiment" and out:
                lines.append("Carrera: new income experiment queued for approval")
            elif label == "media kit" and out:
                lines.append(out)
        except Exception as e:  # noqa: BLE001 - one step must not stop the rest
            log.warning("carrera %s failed: %s", label, e)
            lines.append(f"Carrera: {label} failed ({type(e).__name__}: {str(e)[:80]})")
    return lines


def _monthly_advertise() -> list[str]:
    from ..growth import community  # noqa: PLC0415

    if not _cfg().get("advertise_monthly", True) or not community.connected():
        return []
    with db.connect() as conn:
        if not _once(conn, "carrera.advertise", _now().strftime("%Y-%m")):
            return []
    st = advertise_post()
    return [f"Carrera: 'advertise in our community' post {st}"]


def _weekly_media_kit() -> str:
    from ..publish import guides

    if guides.provider() != "pages":
        return "Carrera: media kit waiting for the guides Pages site (GH_GUIDES_TOKEN + guides.pages_repo)"
    url = publish_media_kit()
    if url:
        try:
            publish_go_pages()
        except Exception as e:  # noqa: BLE001
            log.warning("go pages failed: %s", e)
    return f"Carrera: media kit refreshed {url}" if url else "Carrera: media kit queued for first approval"


def _weekly_pitches() -> str:
    f = _followers()
    need = int(_cfg()["min_followers_to_pitch"])
    if f is None or f < need:
        return f"Carrera: pitching starts at {need} followers (now {f if f is not None else '?'}) — list only"
    return f"Carrera: {queue_pitches(f)} pitch(es) queued for approval"


def morning() -> str:
    with db.connect() as conn:
        ensure_tables(conn)
        joined = conn.execute("SELECT COUNT(*) FROM affiliates WHERE signup_status='joined'").fetchone()[0]
        joinable = conn.execute("SELECT COUNT(*) FROM affiliates WHERE program_state IN ('open','apply')").fetchone()[0]
        pros = conn.execute("SELECT COUNT(*) FROM prospects").fetchone()[0]
        pitched = conn.execute("SELECT COUNT(*) FROM prospects WHERE status IN ('pitched','replied')").fetchone()[0]
        open_deals = conn.execute("SELECT COUNT(*), COALESCE(SUM(amount),0) FROM deals WHERE status<>'paid'").fetchone()
        exp = conn.execute("SELECT idea FROM experiments WHERE status='running' ORDER BY id DESC LIMIT 1").fetchone()
        month = _now().strftime("%Y-%m")
        earned = conn.execute("SELECT COALESCE(SUM(amount),0) FROM revenue WHERE agent='carrera' AND at LIKE ?",
                              (f"{month}%",)).fetchone()[0]
        sched = conn.execute("SELECT COUNT(*) FROM deals WHERE post_status IN ('queued','scheduled')").fetchone()[0]
    parts = [f"{joined}/{joinable} affiliates joined", f"{pros} prospects ({pitched} pitched)",
             f"{open_deals[0]} open deal(s)", f"{earned:.0f} earned this month"]
    if sched:
        parts.append(f"{sched} sponsored community post(s) waiting")
    if exp:
        parts.append(f"trying: {exp[0]}")
    return "Carrera: " + " · ".join(parts)


def sheet_tabs() -> list[tuple[str, list[str], list[list]]]:
    with db.connect() as conn:
        ensure_tables(conn)
        pros = conn.execute("SELECT * FROM prospects ORDER BY fit DESC, id").fetchall()
        deals = conn.execute("SELECT * FROM deals ORDER BY id DESC").fetchall()
        affs = conn.execute("SELECT * FROM affiliates ORDER BY signup_status DESC, tool").fetchall()
    collabs = [["deal" if (d["kind"] or "reel") == "reel" else f"deal ({d['kind']})", d["company"], d["status"], f"{d['amount']:g} {d['currency']}", d["deliverable"] or "",
                d["due"] or "", "", "", (d["paid_at"] or d["created_at"] or "")[:10]] for d in deals]
    collabs += [["prospect", p["company"], p["status"], "", p["evidence"] or "", "", p["fit"],
                 p["contact_email"] or p["contact_url"] or p["site"] or "", (p["last_contact"] or "")[:10]]
                for p in pros]
    collab_tab = ("Collabs", ["Type", "Company", "Status", "Amount", "Deliverable / evidence", "Due", "Fit",
                              "Contact", "Last contact"], collabs)
    aff_tab = ("Affiliates", ["Tool", "Program", "Signup", "Commission", "Link", "Program page", "Notes"],
               [[a["tool"], a["program_state"] or "", a["signup_status"], a["commission"] or "", a["link"] or "",
                 a["program_url"] or "", a["notes"] or ""] for a in affs])
    return [collab_tab, aff_tab]


def sheet_tab() -> tuple[str, list[str], list[list]]:
    return sheet_tabs()[0]


def health() -> list[dict]:
    out = []
    try:
        from . import gmail  # noqa: F401

        out.append({"check": "Carrera Gmail sender", "status": "green", "detail": "diablo.money.gmail importable", "fix": ""})
    except Exception:  # noqa: BLE001
        out.append({"check": "Carrera Gmail sender", "status": "amber", "detail": "diablo.money.gmail missing",
                    "fix": "Testarossa's gmail.py + gmail.send scope (see docs/integration/carrera.md)"})
    try:
        from ..publish import guides

        ok = guides.provider() == "pages"
    except Exception:  # noqa: BLE001
        ok = False
    out.append({"check": "Carrera media kit site", "status": "green" if ok else "amber",
                "detail": "guides Pages site on" if ok else "media kit needs the GitHub Pages guides site",
                "fix": "" if ok else "Add GH_GUIDES_TOKEN secret and guides.pages_repo (see guides.md)"})
    with db.connect() as conn:
        ensure_tables(conn)
        joined = conn.execute("SELECT COUNT(*) FROM affiliates WHERE signup_status='joined'").fetchone()[0]
        stuck = conn.execute("SELECT COUNT(*) FROM experiments WHERE status='review'").fetchone()[0]
    out.append({"check": "Carrera affiliates", "status": "green" if joined else "amber",
                "detail": f"{joined} program(s) joined",
                "fix": "" if joined else "Join Make / n8n / ElevenLabs, then send /aff <tool> <link>"})
    if stuck:
        out.append({"check": "Carrera experiments", "status": "amber", "detail": f"{stuck} waiting for a result",
                    "fix": "Reply /exp <id> <result>"})
    try:
        from . import affdesk
        out.append(affdesk.health())
    except Exception as e:  # noqa: BLE001
        log.warning("affdesk health failed: %s", e)
    return out


# ----------------------------------------------------------------------------- telegram commands

def _aff_list() -> str:
    lines = ["Affiliate programs (/aff <tool> <https link> to set; /aff <tool> applied):"]
    for a in affiliates():
        if a["program_state"] in ("no_program", "no_public_program"):
            continue
        if a["signup_status"] == "not_interested":
            continue
        mark = {"joined": "✅", "applied": "⏳", "rejected": "❌"}.get(a["signup_status"], "·")
        if a["signup_status"] == "joined" and not a["link"]:
            mark = "✅ (link missing)"
        extra = " (paused)" if a["program_state"] == "paused" else ""
        lines.append(f"{mark} {a['tool']}{extra} — {a['commission']} — {a['program_url']}")
    return "\n".join(lines)


def command(cmd: str, arg: str) -> str:
    """Owner Telegram commands routed by Diablo: aff, earn, deal, paid, exp."""
    cmd, arg = cmd.lower().lstrip("/"), (arg or "").strip()
    parts = arg.split()
    try:
        if cmd == "aff":
            if not parts:
                return _aff_list()
            if len(parts) >= 2 and parts[1].lower() in ("applied", "not_joined"):
                return f"{set_affiliate(parts[0], None, parts[1].lower())}: marked {parts[1].lower()}"
            if len(parts) < 2:
                link = affiliate_link(parts[0])
                return f"{parts[0]}: {link or 'no link yet'}"
            name = set_affiliate(parts[0], parts[1])
            return f"{name}: affiliate link saved (joined). It will be added to guides that mention {name}."
        if cmd == "earn":
            if len(parts) < 2:
                return "Usage: /earn <tool> <amount> [currency]"
            amount = float(parts[1].replace(",", ""))
            cur = parts[2].upper() if len(parts) > 2 else "USD"
            record_commission(parts[0], amount, cur, " ".join(parts[3:]) or None)
            return f"Recorded {amount:g} {cur} commission from {parts[0]}."
        if cmd == "deal":
            m = re.match(r"^(.+?)\s+([\d.,]+)\s+([A-Za-z]{3})\s+(.+?)(?:\s+(?:due\s+)?(\d{4}-\d{2}-\d{2}))?$", arg)
            if not m:
                return "Usage: /deal <company> <amount> <currency> <deliverable> [due YYYY-MM-DD]"
            company, amount, cur, deliverable, due = m.groups()
            did = record_deal(company.strip(), float(amount.replace(",", "")), cur, deliverable.strip(), due)
            kind = deal_kind(deliverable)
            note = ("Carrera drafted the Sponsored post; approve it in the digest." if kind == "community" else
                    "Remember: Paid partnership label + 'Ad'." + (" The community/newsletter post is drafted for "
                                                                   "approval." if kind == "bundle" else ""))
            return (f"Deal #{did} with {company.strip()}: {amount} {cur.upper()} for {deliverable.strip()}"
                    f"{' due ' + due if due else ''}. {note} /paid {did} when paid.")
        if cmd == "paid":
            if not arg:
                return "Usage: /paid <deal id or company>"
            d = mark_paid(arg)
            return (f"Deal #{d['id']} {d['company']}: {d['amount']:g} {d['currency']} recorded as sponsorship revenue."
                    if d else f"No deal found for '{arg}'.")
        if cmd == "exp":
            if len(parts) < 2 or not parts[0].isdigit():
                return "Usage: /exp <id> <result>"
            ok = record_result(int(parts[0]), " ".join(parts[1:]))
            return f"Experiment #{parts[0]} closed." if ok else f"No experiment #{parts[0]}."
    except ValueError as e:
        return f"Carrera: {e}"
    return f"Carrera does not know /{cmd}."


# ----------------------------------------------------------------------------- team bus

def on_message(msg: dict) -> dict | None:
    """Team asks: 'affiliate links' {reel_id} -> our links for tools the reel mentions;
    'sponsor fit' {company} -> what we know about that prospect. Cheap, no LLM."""
    if msg.get("kind") not in ("request", "handoff"):
        return None
    subj, p = (msg.get("subject") or "").lower(), msg.get("payload") or {}
    if "affiliate" in subj:
        if not str(p.get("reel_id", "")).isdigit():
            return {"text": "Send payload {\"reel_id\": <id>}."}
        links = links_for_reel(int(p["reel_id"]))
        return {"text": ("; ".join(f"{x['tool']}: {x['url']}" for x in links) + f" — {DISCLOSURE}") if links
                else "No affiliate links for the tools in that reel yet.", "links": links}
    if "rate" in subj or "community slot" in subj:
        r = community_rates()
        return {"text": "; ".join(f"{k} from ${v}" for k, v in r.items()), "rates": r}
    if "sponsor" in subj or "prospect" in subj:
        company = str(p.get("company") or msg.get("body") or "").strip()
        with db.connect() as conn:
            ensure_tables(conn)
            row = conn.execute("SELECT company, site, contact_url, evidence, fit, status, last_contact FROM prospects "
                               "WHERE key=?", (_key(company),)).fetchone()
        if not row:
            return {"text": f"{company or 'That company'} is not on the sponsor list yet.", "prospect": None}
        r = dict(row)
        return {"text": f"{r['company']}: fit {r['fit']}/10, status {r['status']} — {r['evidence'] or 'no notes'}",
                "prospect": r}
    return {"text": "Carrera can answer: 'affiliate links' {reel_id}, 'sponsor fit' {company}, 'community rates'."}
