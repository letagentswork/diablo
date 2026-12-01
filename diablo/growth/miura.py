"""Miura, the audience agent: email list, SEO blog, AI news radar and the "Agent Lab" community.

- Newsletter (Kit free plan, swappable adapter): signup form for the guides site, a /newsletter/ page,
  a weekly "Best agents this week" draft every Friday (approval "miura.send_newsletter"), daily subscriber sync.
- SEO blog: diablo.growth.seo (an article per guide, sitemap, robots, Search Console).
- News radar: diablo.growth.radar (daily scan, breaking stories -> approval "radar.make_reel").
- Community: diablo.growth.community (Agent Lab on Telegram, Discord webhook, Kit). New reels go out at once; a weekly
  rhythm (Mon tool of the week, Wed build breakdown, Thu Offdefault "agent we'd build", Fri newsletter teaser) needs one
  approval per new kind, then runs on its own. Goal: a huge audience for Offdefault -> offdefault_audience().
"""
from __future__ import annotations

import html
import json
import logging
from pathlib import Path
from datetime import datetime, timedelta, timezone
from typing import Protocol
from zoneinfo import ZoneInfo

import requests

from .. import db, llm
from ..config import env, settings
from ..money import ledger
from ..publish import guides
from . import radar, seo

log = logging.getLogger("diablo.miura")

NAME = "Miura"
ROLE = ("Audience for Offdefault: email list (Kit), SEO blog, AI news radar and the Agent Lab community "
        "(Telegram, Discord, newsletter)")
IST = ZoneInfo("Asia/Kolkata")
TG_API = "https://api.telegram.org"


def _cfg() -> dict:
    return (settings() or {}).get("miura") or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> str:
    return _now().astimezone(IST).date().isoformat()


def ensure_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS audience_stats (
            date              TEXT PRIMARY KEY,   -- IST date
            subscribers       INTEGER,
            community_members INTEGER,
            blog_posts        INTEGER,
            at                TEXT
        )""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS newsletters (
            id           INTEGER PRIMARY KEY AUTOINCREMENT,
            week         TEXT,           -- ISO year-week, e.g. 2026-W49
            subject      TEXT,
            status       TEXT,           -- queued | sent | drafted | failed
            broadcast_id TEXT,
            subscribers  INTEGER,
            created_at   TEXT,
            sent_at      TEXT
        )""")
    seo.ensure_tables(conn)
    radar.ensure_tables(conn)


# ============================================================================ newsletter adapter

class Newsletter(Protocol):
    name: str

    def subscriber_count(self) -> int: ...

    def create_broadcast(self, subject: str, html_body: str, preview_text: str, send_at: str | None) -> dict: ...


class Kit:
    """Kit (ConvertKit) API v4. Free plan: 10k subscribers, unlimited broadcasts, API access."""

    name = "kit"
    BASE = "https://api.kit.com/v4"

    def __init__(self, api_key: str):
        self._h = {"X-Kit-Api-Key": api_key, "Accept": "application/json"}

    def _req(self, method: str, path: str, **kw) -> dict:
        r = requests.request(method, f"{self.BASE}{path}", headers=self._h, timeout=30, **kw)
        if r.status_code >= 400:
            raise RuntimeError(f"Kit {method} {path}: HTTP {r.status_code} {r.text[:200]}")
        return r.json() if r.content else {}

    def subscriber_count(self) -> int:
        data = self._req("GET", "/subscribers", params={"status": "active", "include_total_count": "true", "per_page": 1})
        return int((data.get("pagination") or {}).get("total_count") or 0)

    def create_broadcast(self, subject: str, html_body: str, preview_text: str, send_at: str | None) -> dict:
        body = {"subject": subject, "content": html_body, "preview_text": preview_text,
                "description": f"Diablo weekly: {subject}", "public": bool(_cfg().get("newsletter_public", False)),
                "send_at": send_at}
        if _cfg().get("kit_email_template_id"):
            body["email_template_id"] = int(_cfg()["kit_email_template_id"])
        return self._req("POST", "/broadcasts", json=body).get("broadcast") or {}


PROVIDERS: dict[str, tuple[type, str]] = {"kit": (Kit, "KIT_API_KEY")}


def newsletter() -> Newsletter | None:
    """The configured provider, or None while its API key secret is missing."""
    name = (_cfg().get("newsletter_provider") or "kit").lower()
    cls, secret = PROVIDERS[name]
    key = env(secret, required=False)
    return cls(key) if key else None


# ============================================================================ signup

def community_links_html() -> str:
    """'Join the community' line (Agent Lab on Telegram, Discord) for guide pages; empty when neither exists."""
    try:
        from . import community  # noqa: PLC0415

        got = {k: v for k, v in community.links().items() if k != "newsletter"}
    except Exception:  # noqa: BLE001
        got = {}
    if not got:
        return ""
    e = html.escape
    names = {"telegram": "Agent Lab on Telegram", "discord": "our Discord"}
    joined = " and ".join(f'<a href="{e(u)}" style="color:#0A0A0A;font-weight:700">{names[k]}</a>' for k, u in got.items())
    return (f'<p class="community-join" style="margin:16px 0;padding:14px 18px;border:2px solid #0A0A0A;border-radius:12px;'
            f'background:#FFFFFF">Building agents too? Ask questions and get new builds first in {joined} (free).</p>')


def signup_html(source: str = "guides", with_community: bool = True) -> str:
    """Embeddable signup box for guide pages (plain HTML form posting to Kit) plus the community join links.
    The form part is empty until kit_form_id is set."""
    form_id = str(_cfg().get("kit_form_id") or "").strip()
    extra = community_links_html() if with_community else ""
    if not form_id.isdigit():
        return extra
    e = html.escape
    return (
        f'<form class="nl-signup" action="https://app.kit.com/forms/{e(form_id)}/subscriptions" method="post" '
        'style="margin:32px 0;padding:20px;border:3px solid #0A0A0A;border-radius:16px;background:#F6F4EE;'
        'box-shadow:6px 6px 0 #0A0A0A">'
        '<p style="margin:0 0 6px;font-weight:700;font-size:1.2em">Best AI agents this week, every Friday</p>'
        '<p style="margin:0 0 12px">One short email: the agents and workflows we built, with the free guides. No spam.</p>'
        '<input type="email" name="email_address" required placeholder="you@email.com" aria-label="Email address" '
        'style="padding:12px;border:2px solid #0A0A0A;border-radius:10px;width:min(100%,320px);font:inherit">'
        f'<input type="hidden" name="fields[source]" value="{e(source)}">'
        '<button type="submit" style="margin-left:8px;padding:12px 18px;border:2px solid #0A0A0A;border-radius:10px;'
        'background:#3DFFB3;font-weight:700;font:inherit;cursor:pointer">Subscribe</button></form>' + extra)


def publish_subscribe_page() -> str | None:
    """Write /newsletter/ on the guides site. Returns its URL (None if the form or the Pages site isn't set up)."""
    form = signup_html("newsletter-page", with_community=False)
    if not form or not seo.enabled():
        return None
    url = f"{guides._site_root()}newsletter/"
    community = _cfg().get("community_url")
    body = ('<p class="kicker">Newsletter</p><h1>The best AI agents of the week, <em>every Friday</em></h1>'
            '<p class="lede">Each week we build and test AI agents and workflows that do real work for creators and small '
            'businesses. Get the best ones in one short email, with free step-by-step guides.</p>' + form
            + (f'<p>Prefer chat? Join <a href="{html.escape(community)}">Agent Lab on Telegram</a>.</p>' if community else "")
            + community_links_html()
            + f'<p><a href="{html.escape(guides._site_root())}">Browse all free guides</a> · '
              f'<a href="{html.escape(seo.blog_root())}">Blog</a></p>')
    page = guides._render("Newsletter: best AI agents this week", "A short Friday email with the best AI agents and "
                          "workflows of the week, plus free guides.", url, body)
    guides._gh_put("newsletter/index.html", seo.inject_head(page, seo.head_tags()), "newsletter: signup page")
    return url


# ============================================================================ weekly email

def _week() -> str:
    y, w, _ = _now().astimezone(IST).isocalendar()
    return f"{y}-W{w:02d}"


def week_items(days: int = 7) -> list[dict]:
    """Reels posted in the last `days` days with their guide/blog links."""
    since = (_now() - timedelta(days=days)).isoformat(timespec="seconds")
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute(
            """SELECT r.id, r.keyword, r.script_json, b.url AS blog_url FROM reels r
               LEFT JOIN blog_posts b ON b.reel_id=r.id AND b.status='live'
               WHERE r.status='posted' AND r.posted_at>=? AND r.parent_id IS NULL ORDER BY r.posted_at""",
            (since,)).fetchall()
    out = []
    for r in rows:
        script = json.loads(r["script_json"] or "{}")
        out.append({"reel_id": r["id"], "title": script.get("title") or r["keyword"], "hook": script.get("hook", ""),
                    "guide_url": guides.url_for(r["id"]), "blog_url": r["blog_url"]})
    return out


def _product() -> dict | None:
    """Ultima's featured listed product {name, url, price?}, if Ultima exists and has one."""
    try:
        from ..money import ultima  # noqa: PLC0415 - optional agent
    except Exception:  # noqa: BLE001
        return None
    for fn in ("featured_product", "listed_products"):
        f = getattr(ultima, fn, None)
        if callable(f):
            try:
                got = f()
            except Exception:  # noqa: BLE001
                continue
            got = got[0] if isinstance(got, list) and got else got
            if isinstance(got, dict) and got.get("url"):
                return got
    return None


def _affiliates() -> list[dict]:
    """Carrera's approved affiliate links [{tool, url}], if Carrera exists."""
    try:
        from ..money import carrera  # noqa: PLC0415 - optional agent
        got = carrera.affiliate_links() if callable(getattr(carrera, "affiliate_links", None)) else []
    except Exception:  # noqa: BLE001
        return []
    if isinstance(got, dict):
        got = [{"tool": k, "url": v} for k, v in got.items()]
    return [g for g in got or [] if isinstance(g, dict) and g.get("url")][:5]


EMAIL_PROMPT = """Write this week's newsletter for "Let Agents Work" (AI agents & workflows for creators, freelancers
and small-business owners; mostly non-coders). Voice: clear, confident, practical, short sentences, friendly,
never salesy, no hype or income claims. Only describe what the items say; do not invent features or numbers.

This week's reels + free guides:
{items}

{product}
{affiliates}
Return JSON:
{{"subject": "<= 60 chars, specific, curiosity without clickbait",
  "preview_text": "<= 90 chars",
  "intro": "2-3 sentences",
  "items": [{{"i": <index>, "headline": "...", "blurb": "2 sentences: what it does + who it's for"}}],
  "tool_mentions": [{{"tool": "name from the affiliate list", "line": "one honest sentence"}}],
  "outro": "1-2 sentences",
  "teaser": "1-2 sentence teaser for our Telegram community post"}}
Rank items best first. tool_mentions only for tools in the affiliate list that really fit this week's items (may be empty)."""


def render_email(data: dict, items: list[dict], product: dict | None, affiliates: list[dict],
                 sponsors: list[dict] | None = None) -> str:
    e = html.escape
    parts = [f"<p>{e(data.get('intro', ''))}</p>"]
    for sp in sponsors or []:  # paid slots (Carrera deals), always labelled
        body = "<br>".join(e(line) for line in str(sp.get("text") or "").splitlines()[1:] if line.strip()) \
            or e(str(sp.get("text") or ""))
        link = f'<br><a href="{e(sp["url"])}">Visit {e(sp["brand"])} →</a>' if sp.get("url") else ""
        parts.append('<div style="border:2px solid #0A0A0A;border-radius:12px;padding:12px 16px;margin:16px 0">'
                     f'<p style="margin:0 0 6px"><b>Sponsored</b> · {e(sp.get("brand", ""))}</p><p style="margin:0">'
                     f'{body}{link}</p></div>')
    for it in data.get("items") or []:
        try:
            src = items[int(it.get("i"))]
        except (TypeError, ValueError, IndexError):
            continue
        link = src.get("guide_url") or src.get("blog_url") or guides.INSTAGRAM_URL
        more = f' · <a href="{e(src["blog_url"])}">read the write-up</a>' if src.get("blog_url") and src.get("guide_url") else ""
        parts.append(f'<h2>{e(it.get("headline") or src["title"] or "")}</h2><p>{e(it.get("blurb", ""))}</p>'
                     f'<p><a href="{e(link)}">Get the free guide →</a>{more}</p>')
    aff_by_tool = {a.get("tool", "").lower(): a for a in affiliates}
    used = []
    for m in data.get("tool_mentions") or []:
        a = aff_by_tool.get(str(m.get("tool", "")).lower())
        if a:
            used.append(a)
            parts.append(f'<p>🔧 {e(m.get("line", ""))} <a href="{e(a["url"])}">Try {e(a["tool"])}</a></p>')
    if product:
        price = f" ({e(str(product['price']))})" if product.get("price") else ""
        parts.append(f'<hr><p><b>From our shop:</b> <a href="{e(product["url"])}">{e(product.get("name", "Our kit"))}</a>'
                     f'{price} — the templates behind our builds.</p>')
    parts.append(f"<p>{e(data.get('outro', ''))}</p>")
    community = _cfg().get("community_url")
    if community:
        parts.append(f'<p>Chat with other builders in <a href="{e(community)}">Agent Lab</a> (free Telegram group).</p>')
    if _cfg().get("discord_invite"):
        from .community import invite_code  # noqa: PLC0415

        parts.append(f'<p>On Discord? <a href="https://discord.gg/{e(invite_code())}">Join our server</a>.</p>')
    parts.append(f'<p>— {e(guides.BRAND)} · <a href="{guides.INSTAGRAM_URL}">@letagentswork</a></p>')
    if used:
        parts.append("<p><small>Disclosure: some links above are affiliate links. If you buy through them we may earn a "
                     "commission at no extra cost to you. We only list tools we use.</small></p>")
    return "\n".join(parts)


def subscribers_now() -> int:
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT subscribers FROM audience_stats ORDER BY date DESC LIMIT 1").fetchone()
    return int(row[0] or 0) if row else 0


def draft_weekly(force: bool = False) -> int | None:
    """Friday: draft "Best agents this week" (one ask_json) and queue it. Returns the approval id or None."""
    week = _week()
    with db.connect() as conn:
        ensure_tables(conn)
        if not force and db.kv_get(conn, "miura_newsletter_week") == week:
            return None
    items = week_items()
    if not items:
        with db.connect() as conn:
            db.kv_set(conn, "miura_newsletter_week", week)
        return None
    product, affiliates, sponsors = _product(), _affiliates(), newsletter_sponsors(week)
    listing = "\n".join(f"{i}. {it['title']} — hook: {it['hook']}" for i, it in enumerate(items))
    data = llm.ask_json(EMAIL_PROMPT.format(
        items=listing,
        product=f"Our product to mention once at the end: {product.get('name')}" if product else "",
        affiliates=("Affiliate tools we may mention: " + ", ".join(a.get("tool", "") for a in affiliates)) if affiliates else ""),
        tier="smart", max_tokens=2500)
    subject = str(data.get("subject") or "Best AI agents this week")[:80]
    body = render_email(data, items, product, affiliates, sponsors)
    n = subscribers_now()
    with db.connect() as conn:
        cur = conn.execute("INSERT INTO newsletters (week, subject, status, subscribers, created_at) VALUES (?,?,?,?,?)",
                           (week, subject, "queued", n, db.now()))
        nid = cur.lastrowid
        db.kv_set(conn, "miura_newsletter_week", week)
    plain = "\n".join(f"• {it['title']}" for it in items)
    return ledger.queue_approval(
        "miura", "miura.send_newsletter", f"Send newsletter: {subject} to {n} subscribers",
        f"Preview: {data.get('preview_text', '')}\n\nItems:\n{plain}\n\n"
        + ("Includes a product CTA. " if product else "")
        + (f"Includes {len(sponsors)} paid Sponsored slot(s): {', '.join(s['brand'] for s in sponsors)}. " if sponsors else "") + ("Includes affiliate links + disclosure." if "Disclosure" in body else ""),
        {"newsletter_id": nid, "subject": subject, "html": body, "preview_text": str(data.get("preview_text") or "")[:120],
         "teaser": str(data.get("teaser") or "")})


@ledger.register_action("miura.send_newsletter")
def send_newsletter(payload: dict) -> None:
    """Approved: create the broadcast in Kit and schedule it a few minutes out (or leave a draft if mode=draft)."""
    nl = newsletter()
    if nl is None:
        raise RuntimeError("KIT_API_KEY is not set")
    mode = (_cfg().get("newsletter_send") or "schedule").lower()
    send_at = (_now() + timedelta(minutes=10)).isoformat(timespec="seconds") if mode == "schedule" else None
    b = nl.create_broadcast(payload["subject"], payload["html"], payload.get("preview_text", ""), send_at)
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("UPDATE newsletters SET status=?, broadcast_id=?, sent_at=? WHERE id=?",
                     ("sent" if send_at else "drafted", str(b.get("id") or ""), db.now(), payload.get("newsletter_id")))
    teaser = payload.get("teaser")
    from . import community  # noqa: PLC0415

    if teaser and _cfg().get("community_post_newsletter", True) and community.connected() \
            and not community.already("teaser", _week()):
        page = publish_url()
        text = (f"📬 {teaser}\n\nThis week's newsletter: {payload['subject']}"
                + (f"\nGet it every Friday: {page}" if page else ""))
        try:  # rides on the newsletter's approval
            community._record("teaser", _week(), text, "posted", community.broadcast(text))
        except Exception as e:  # noqa: BLE001 - the email matters more than the teaser
            log.warning("community teaser failed: %s", e)


def publish_url() -> str | None:
    try:
        return f"{guides._site_root()}newsletter/" if seo.enabled() and str(_cfg().get("kit_form_id") or "").isdigit() \
            else None
    except guides.GuideError:
        return None


# ============================================================================ community (Telegram)

def _bot(method: str, data: dict, files: dict | None = None) -> dict:
    url = f"{TG_API}/bot{env('TELEGRAM_BOT_TOKEN')}/{method}"
    r = requests.post(url, data=data, files=files, timeout=60) if files else requests.post(url, data=data, timeout=30)
    out = r.json()
    if not out.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {out.get('description')}")
    return out["result"]


def post_to_community(text: str) -> int:
    """Raw post to the Agent Lab Telegram channel only (bot must be admin). Returns the message id.
    Prefer community.publish()/broadcast(), which also reach Discord."""
    msg = _bot("sendMessage", {"chat_id": env("COMMUNITY_CHAT_ID"), "text": text[:4000]})
    return int(msg.get("message_id") or 0)


def community_size() -> int:
    return int(_bot("getChatMemberCount", {"chat_id": env("COMMUNITY_CHAT_ID")}))


def _reel_links(reel_id: int) -> list[dict]:
    """Carrera's disclosed affiliate links for tools the reel uses ([] if none / Carrera missing)."""
    try:
        from ..money import carrera  # noqa: PLC0415
        return carrera.links_for_reel(reel_id)[:3]
    except Exception:  # noqa: BLE001
        return []


def announce_reel(reel_id: int) -> bool:
    """Post a newly posted reel + its guide link to every community channel (once). Rides on the reel's approval."""
    from . import community  # noqa: PLC0415

    if not _cfg().get("community_post_reels", True) or not community.connected():
        return False
    with db.connect() as conn:
        ensure_tables(conn)
        key = f"miura_announced_{reel_id}"
        if db.kv_get(conn, key):
            return False
        row = conn.execute("SELECT keyword, script_json FROM reels WHERE id=?", (reel_id,)).fetchone()
    if not row:
        return False
    script = json.loads(row["script_json"] or "{}")
    guide = guides.url_for(reel_id)
    aff = _reel_links(reel_id)
    text = (f"🤖 New build: {script.get('title') or row['keyword']}\n\n{script.get('hook', '')}".strip()
            + (f"\n\nFree step-by-step guide: {guide}" if guide else "")
            + f"\nWatch: {guides.INSTAGRAM_URL}"
            + ("\n\nTools used: " + " · ".join(f"{a['tool']}: {a['url']}" for a in aff)
               + f"\n({aff[0]['disclosure']})" if aff else ""))
    buttons = [("Free guide", guide)] if guide else None
    st = community.publish("reel", text, ref=str(reel_id), buttons=buttons)
    if st not in ("posted", "duplicate"):
        return False
    with db.connect() as conn:
        db.kv_set(conn, key, db.now())
    return True


# ============================================================================ community plan

RHYTHM = {"mon": "tool", "wed": "breakdown", "thu": "offdefault", "fri": "teaser"}
STYLE = ("Voice: clear, practical, friendly, short sentences, no hype, no income claims, max 2 emojis. "
         "Plain text for a Telegram/Discord post, max 700 characters. Do not invent features, clients, results or numbers.")


def _recent_reels(days: int = 14) -> list[dict]:
    since = (_now() - timedelta(days=days)).isoformat(timespec="seconds")
    with db.connect() as conn:
        rows = conn.execute("SELECT id, keyword, script_json, guide_path, insights_json FROM reels WHERE status='posted' "
                            "AND parent_id IS NULL AND posted_at>=? ORDER BY posted_at DESC", (since,)).fetchall()
    out = []
    for r in rows:
        try:
            views = float(json.loads(r["insights_json"] or "{}").get("views") or 0)
        except (ValueError, TypeError, AttributeError):
            views = 0.0
        out.append({**dict(r), "script": json.loads(r["script_json"] or "{}"), "views": views})
    return out


def _guide_text(path: str | None, limit: int = 1500) -> str:
    from ..config import GUIDES_DIR, ROOT  # noqa: PLC0415

    if not path:
        return ""
    p = Path(path)
    for cand in (p, ROOT / p, GUIDES_DIR / p.name):
        if cand.is_file():
            return cand.read_text(encoding="utf-8")[:limit]
    return ""


def _llm_post(prompt: str) -> str:
    return llm.ask(f"{prompt}\n\n{STYLE}", tier="fast", max_tokens=700).strip()[:1500]


def _tool_post() -> tuple[str, list] | None:
    """Mon: one tool from our recent reels (affiliate-linked tools first, link disclosed)."""
    try:
        from ..money import carrera  # noqa: PLC0415
    except Exception:  # noqa: BLE001
        return None
    reels = _recent_reels(21)
    tools = [a["tool"] for a in carrera.affiliates()]
    with db.connect() as conn:
        done = json.loads(db.kv_get(conn, "miura_tools_featured", "[]") or "[]")
    cands: list[tuple[str, dict]] = []  # (tool, reel)
    for r in reels:
        for a in carrera.links_for_reel(r["id"]):
            cands.append((a["tool"], r))
    with db.connect() as conn:
        texts = {r["id"]: carrera._reel_text(conn, r["id"]) for r in reels}
    for r in reels:
        cands += [(t, r) for t in tools if carrera._mentions(texts[r["id"]], [t])]
    pick = next(((t, r) for t, r in cands if t not in done), cands[0] if cands else None)
    if not pick:
        return None
    tool, reel = pick
    link = carrera.affiliate_link(tool)
    with db.connect() as conn:
        db.kv_set(conn, "miura_tools_featured", json.dumps(([tool] + [d for d in done if d != tool])[:4]))
    text = _llm_post(f"Write a 'Tool of the week' post for Agent Lab, our community about AI agents. Tool: {tool}. "
                     f"We used it in our build '{reel['script'].get('title') or reel['keyword']}' "
                     f"({reel['script'].get('hook', '')}). Say what the tool does, what we used it for and who it is "
                     "for. Start with '🔧 Tool of the week: " + tool + "'.")
    guide = guides.url_for(reel["id"])
    buttons = [(f"Try {tool}", link)] if link else []
    if link:
        text += f"\n\nTry {tool}: {link}\n({carrera.DISCLOSURE})"
    if guide:
        buttons.append(("See our build", guide))
    return text, buttons


def _breakdown_post() -> tuple[str, list] | None:
    """Wed: how our best reel/guide of the last 2 weeks works, step by step."""
    reels = sorted(_recent_reels(14), key=lambda r: -r["views"])
    if not reels:
        return None
    r = reels[0]
    sc = r["script"]
    material = "\n".join([sc.get("title", ""), sc.get("hook", "")] + [x.get("narration", "") for x in sc.get("scenes", [])])
    text = _llm_post("Write a 'Build breakdown' post for Agent Lab: explain how this agent/workflow works in 3-5 "
                     "numbered steps and which tools it uses, only from the material below. Start with "
                     f"'🛠 Build breakdown: {sc.get('title') or r['keyword']}'.\n\nReel:\n{material[:2000]}\n\n"
                     f"Guide:\n{_guide_text(r['guide_path'])}")
    guide = guides.url_for(r["id"])
    return text, ([("Full free guide", guide)] if guide else []) + [("Watch the reel", guides.INSTAGRAM_URL)]


def _offdefault_cfg() -> dict:
    return (settings() or {}).get("testarossa") or {}


def industry_noun(ind: str) -> str:
    """'Dentists' -> 'dentist', 'HVAC companies' -> 'HVAC', 'Med spas' -> 'med spa' (for 'Running a ... business?')."""
    words = ind.strip().split()
    last = words[-1]
    last = last[:-3] + "y" if last.lower().endswith("ies") else last[:-1] if last.lower().endswith("s") and \
        not last.lower().endswith("ss") else last
    words[-1] = last
    if len(words) > 1 and words[-1].lower() in ("company", "business", "firm", "agency"):
        words = words[:-1]
    return " ".join(w if w.isupper() else w.lower() for w in words)


def _offdefault_post() -> tuple[str, list] | None:
    """Weekly: 'Running a <industry> business? This is the agent we'd build' (Offdefault, industries in rotation)."""
    t = _offdefault_cfg()
    inds = [i for i in t.get("industries") or [] if isinstance(i, str) and i.strip()]
    site = t.get("website") or "https://www.offdefault.in"
    if not inds:
        return None
    with db.connect() as conn:
        k = int(db.kv_get(conn, "miura_offdefault_i", "0") or 0)
        db.kv_set(conn, "miura_offdefault_i", str(k + 1))
    ind = inds[k % len(inds)]
    head = f"Running a {industry_noun(ind)} business? This is the agent we'd build."
    try:
        text = _llm_post(f"Write a post for Agent Lab from Offdefault ({site}), the team behind Let Agents Work, that "
                         f"builds custom AI agents and apps. Start exactly with: '{head}' Then describe ONE agent we "
                         f"would build for {ind}: the daily manual task it removes, what it does step by step, which "
                         "tools it connects. Write it as a proposal ('we would build'), never as a past project. "
                         "No client names, no results, no percentages, no prices. End by inviting them to reply or "
                         "book a call.")
    except Exception as e:  # noqa: BLE001 - a template still makes the slot
        log.warning("offdefault post LLM failed: %s", e)
        text = (f"{head}\n\nOne agent that answers enquiries, books appointments and follows up, connected to the tools "
                "you already use. Tell us your most repetitive task and we'll sketch the agent for it.")
    utm = f"{site}{'&' if '?' in site else '?'}utm_source=community&utm_medium=post&utm_campaign=agent_we_would_build"
    buttons = [("Offdefault: custom AI agents", utm)]
    if t.get("booking_url"):
        buttons.append(("Book a free call", t["booking_url"]))
    return text, buttons


def _teaser_post() -> tuple[str, list] | None:
    """Fri: newsletter teaser from this week's titles (template, no LLM)."""
    page = publish_url()
    if not page:
        return None
    items = week_items()[:4]
    lines = "\n".join(f"• {i['title']}" for i in items)
    return (f"📬 Friday newsletter goes out today: the best AI agents of the week"
            + (f"\n\n{lines}" if lines else "") + f"\n\nGet it free every Friday: {page}"), [("Subscribe free", page)]


BUILDERS = {"tool": _tool_post, "breakdown": _breakdown_post, "offdefault": _offdefault_post, "teaser": _teaser_post}


def community_plan() -> list[str]:
    """The weekly community rhythm, at most one post (and one LLM call) a day, after community_post_hour IST."""
    from . import community  # noqa: PLC0415

    cfg = _cfg()
    if not cfg.get("community_plan", True) or not community.connected():
        return []
    now = _now().astimezone(IST)
    rhythm = {k.lower()[:3]: v for k, v in (cfg.get("community_rhythm") or RHYTHM).items()}
    kind = rhythm.get(now.strftime("%a").lower())
    if not kind or kind not in BUILDERS or now.hour < int(cfg.get("community_post_hour", 11)):
        return []
    if community.already(kind, _week()) or not _once("miura_rhythm", _today()):
        return []
    try:
        got = BUILDERS[kind]()
    except Exception as e:  # noqa: BLE001
        return [f"Miura: community {kind} post failed ({type(e).__name__})"]
    if not got or not got[0]:
        return []
    st = community.publish(kind, got[0], ref=_week(), buttons=[b for b in got[1] if b[1]] or None)
    return [f"Miura: community post '{community.LABELS.get(kind, kind)}' {st}"]


def reel_cta(consume: bool = True) -> str | None:
    """This week's 'join the community' line for ONE reel caption/CTA (None once used or with no community)."""
    with db.connect() as conn:
        raw = db.kv_get(conn, "miura_reel_cta")
        if not raw:
            return None
        d = json.loads(raw)
        if d.get("week") != _week() or d.get("used"):
            return None
        if consume:
            db.kv_set(conn, "miura_reel_cta", json.dumps({**d, "used": True}))
    return d.get("text")


def weekly_growth() -> list[str]:
    """Once per ISO week: ask Diablo for a community CTA in one reel, report the Offdefault audience to Testarossa,
    and update this week's audience goals."""
    from .. import bus  # noqa: PLC0415
    from . import community  # noqa: PLC0415

    lines = []
    links = community.links()
    chat = links.get("telegram") or links.get("discord")
    if chat:
        cta = f"Join Agent Lab, our free community for AI agent builders: {chat}"
        with db.connect() as conn:
            db.kv_set(conn, "miura_reel_cta", json.dumps({"week": _week(), "text": cta}))
        bus.post("miura", "diablo", "reel CTA: mention the Agent Lab community this week",
                 "Please add this line to the CTA/caption of one reel this week (miura.reel_cta() returns it once).",
                 {"cta": cta, "links": links, "week": _week()}, kind="fyi")
    aud = audience()
    bus.post("miura", "testarossa", f"Offdefault audience: {aud['total']}",
             f"Newsletter {aud['newsletter']} · Telegram {aud['telegram']} · Discord {aud['discord']}",
             {**aud, "week": _week(), "website": _offdefault_cfg().get("website")}, kind="fyi")
    for g in bus.goals_for("miura", _week()):
        metric = (g.get("metric") or "").lower()
        val = {"offdefault_audience": aud["total"], "audience": aud["total"], "subscribers": aud["newsletter"],
               "community_members": aud["telegram"] + aud["discord"]}.get(metric)
        if val is not None:
            bus.update_goal(g["id"], current=val, status="hit" if g.get("target") and val >= g["target"] else None)
    lines.append(f"Miura: Offdefault audience {aud['total']} (reported to Testarossa)")
    return lines


# ============================================================================ stats

def sync_subscribers() -> dict:
    """Daily: subscriber + community counts -> audience_stats. Missing accounts are recorded as None."""
    from . import community  # noqa: PLC0415

    sz = community.sizes()
    chats = [sz[c] for c in community.CHATS if sz.get(c) is not None]
    row = {"date": _today(), "subscribers": sz.get("newsletter"), "community_members": sum(chats) if chats else None,
           "telegram_members": sz.get("telegram"), "discord_members": sz.get("discord"), "blog_posts": seo.live_count()}
    with db.connect() as conn:
        community.ensure_tables(conn)
        conn.execute("""INSERT INTO audience_stats (date, subscribers, community_members, telegram_members,
                        discord_members, blog_posts, at)
                        VALUES (:date,:subscribers,:community_members,:telegram_members,:discord_members,:blog_posts,:at)
                        ON CONFLICT(date) DO UPDATE SET subscribers=COALESCE(excluded.subscribers, subscribers),
                        community_members=COALESCE(excluded.community_members, community_members),
                        telegram_members=COALESCE(excluded.telegram_members, telegram_members),
                        discord_members=COALESCE(excluded.discord_members, discord_members),
                        blog_posts=excluded.blog_posts, at=excluded.at""", {**row, "at": db.now()})
    return row


def audience() -> dict:
    """Latest known counts per channel (0 when unknown) and their total."""
    from . import community  # noqa: PLC0415

    with db.connect() as conn:
        community.ensure_tables(conn)
        rows = conn.execute("SELECT * FROM audience_stats ORDER BY date DESC LIMIT 30").fetchall()

    def last(col):
        return next((int(r[col]) for r in rows if r[col] is not None), 0)

    tg, dc = last("telegram_members"), last("discord_members")
    if not tg and not dc:  # rows from before per-channel columns existed
        tg = last("community_members")
    out = {"newsletter": last("subscribers"), "telegram": tg, "discord": dc}
    return {**out, "total": sum(out.values())}


def offdefault_audience() -> int:
    """Miura's goal metric: newsletter subscribers + community members (Telegram + Discord)."""
    return audience()["total"]


# ============================================================================ agent contract

def _once(key: str, value: str) -> bool:
    """True (and remembers) the first time `key` sees `value`."""
    with db.connect() as conn:
        ensure_tables(conn)
        if db.kv_get(conn, key) == value:
            return False
        db.kv_set(conn, key, value)
        return True


def tick() -> list[str]:
    """Cheap 2-hourly check; daily and Friday work is kv-gated."""
    lines: list[str] = []
    cfg = _cfg()
    if _once("miura_daily", _today()):
        st = sync_subscribers()
        if st["subscribers"] is None:
            lines.append("Miura: waiting for KIT_API_KEY (see checklist)")
        try:
            if _once("miura_signup_page", str(cfg.get("kit_form_id") or "")) and not publish_subscribe_page():
                with db.connect() as conn:
                    db.kv_set(conn, "miura_signup_page", "")  # retry once the form/site exists
        except Exception as e:  # noqa: BLE001
            with db.connect() as conn:
                db.kv_set(conn, "miura_signup_page", "")
            lines.append(f"Miura: newsletter page failed ({type(e).__name__})")
        lines += seo.publish_pending(int(cfg.get("blog_per_day", 1)))
        if (cfg.get("radar") or {}).get("enabled", True):
            try:
                hot = [i for i in radar.scan() if i.get("queued")]
                if hot:
                    lines.append(f"Miura: radar flagged {len(hot)} breaking stor{'y' if len(hot) == 1 else 'ies'}")
            except Exception as e:  # noqa: BLE001
                lines.append(f"Miura: radar scan failed ({type(e).__name__})")
    try:
        lines += community_plan()
    except Exception as e:  # noqa: BLE001
        lines.append(f"Miura: community plan failed ({type(e).__name__})")
    if _once("miura_weekly_growth", _week()):
        try:
            lines += weekly_growth()
        except Exception as e:  # noqa: BLE001
            lines.append(f"Miura: weekly growth step failed ({type(e).__name__})")
    day = (cfg.get("newsletter_day") or "fri").lower()[:3]
    if _now().astimezone(IST).strftime("%a").lower() == day:
        try:
            if draft_weekly():
                lines.append("Miura: weekly newsletter queued for approval")
        except Exception as e:  # noqa: BLE001
            lines.append(f"Miura: newsletter draft failed ({type(e).__name__})")
    return lines


def _stats(n: int = 2) -> list:
    from . import community  # noqa: PLC0415

    with db.connect() as conn:
        community.ensure_tables(conn)
        return conn.execute("SELECT * FROM audience_stats ORDER BY date DESC LIMIT ?", (n,)).fetchall()


def morning() -> str:
    """e.g. 'Miura: 42 subscribers (+5) · 18 in Agent Lab · 2 blog posts live'."""
    rows = _stats(8)
    parts = []
    if rows and rows[0]["subscribers"] is not None:
        prev = next((r["subscribers"] for r in rows[1:] if r["subscribers"] is not None), None)
        delta = f" ({rows[0]['subscribers'] - prev:+d})" if prev is not None else ""
        parts.append(f"{rows[0]['subscribers']} subscribers{delta}")
    else:
        parts.append("email list not connected")
    if rows and rows[0]["community_members"] is not None:
        r = rows[0]
        split = (f" (Telegram {r['telegram_members'] or 0} · Discord {r['discord_members']})"
                 if r["discord_members"] is not None else "")
        parts.append(f"{r['community_members']} in Agent Lab{split}")
    n = seo.live_count()
    parts.append(f"{n} blog post{'' if n == 1 else 's'} live")
    parts.append(f"Offdefault audience {offdefault_audience()}")
    return "Miura: " + " · ".join(parts)


def sheet_tabs() -> list[tuple[str, list[str], list[list]]]:
    from . import community  # noqa: PLC0415

    with db.connect() as conn:
        community.ensure_tables(conn)
        aud = [[r["date"], r["subscribers"], r["community_members"], r["telegram_members"], r["discord_members"],
                (r["subscribers"] or 0) + (r["community_members"] or 0), r["blog_posts"]]
               for r in conn.execute("SELECT * FROM audience_stats ORDER BY date DESC LIMIT 120")]
    posts = [[(p["posted_at"] or p["created_at"] or "")[:16], p["kind"], p["status"], (p["text"] or "")[:120]]
             for p in community.recent(100)]
    return [("Audience", ["Date (IST)", "Subscribers", "Agent Lab members", "Telegram", "Discord",
                          "Offdefault audience", "Blog posts live"], aud),
            ("Community posts", ["When", "Kind", "Status", "Text"], posts),
            ("Blog", ["Reel", "Title", "Status", "URL", "Published"], seo.rows()),
            ("News radar", ["Seen", "Source", "Headline", "Score", "Queued", "URL"], radar.rows())]


def sheet_tab() -> tuple[str, list[str], list[list]]:
    return sheet_tabs()[0]


def health() -> list[dict]:
    cfg = _cfg()
    out = []

    def add(check, ok, detail, fix, red=False):
        out.append({"check": check, "status": "green" if ok else ("red" if red else "amber"), "detail": detail,
                    "fix": "" if ok else fix})

    add("Miura: newsletter API", bool(env("KIT_API_KEY", required=False)), "Kit API key",
        "Create a free Kit account, copy a v4 API key, add GitHub secret KIT_API_KEY")
    add("Miura: signup form", str(cfg.get("kit_form_id") or "").isdigit(), "Kit form id for the signup embed",
        "Create a Kit form and put its number in settings miura.kit_form_id")
    add("Miura: blog site", seo.enabled(), "guides on GitHub Pages", "Set GH_GUIDES_TOKEN + guides.pages_repo")
    with db.connect() as conn:
        ensure_tables(conn)
        last = db.kv_get(conn, "radar_last_scan")
        failed = conn.execute("SELECT COUNT(*) FROM blog_posts WHERE status='failed'").fetchone()[0]
    stale = not last or (_now() - datetime.fromisoformat(last)).total_seconds() > 2 * 86400
    add("Miura: news radar", not stale, f"last scan {last or 'never'}", "Check the run log for radar errors")
    add("Miura: blog articles", failed == 0, f"{failed} failed article(s)", "Check the run log; they retry daily")
    from . import community  # noqa: PLC0415

    return out + [h for h in community.health() if "Newsletter" not in h["check"]]


# ============================================================================ team bus

def _extras_key() -> str:
    """Stash for the next newsletter: this week's, or next week's once this week's draft exists."""
    with db.connect() as conn:
        drafted = db.kv_get(conn, "miura_newsletter_week") == _week()
    week = _week() if not drafted else "%d-W%02d" % (_now() + timedelta(days=7)).astimezone(IST).isocalendar()[:2]
    return f"miura.extra_items.{week}"


def newsletter_extras(week: str | None = None) -> list[dict]:
    with db.connect() as conn:
        return json.loads(db.kv_get(conn, f"miura.extra_items.{week or _week()}", "[]") or "[]")


def add_newsletter_sponsor(brand: str, text: str, url: str | None = None) -> int:
    """A paid newsletter slot (Carrera deal) for the next issue, rendered with a 'Sponsored' label. Returns the count."""
    key = _extras_key().replace("extra_items", "sponsors")
    with db.connect() as conn:
        got = json.loads(db.kv_get(conn, key, "[]") or "[]")
        if not any(g["brand"] == brand and g["text"] == text for g in got):
            got.append({"brand": brand, "text": text[:1500], "url": url})
            db.kv_set(conn, key, json.dumps(got))
    return len(got)


def newsletter_sponsors(week: str | None = None) -> list[dict]:
    with db.connect() as conn:
        return json.loads(db.kv_get(conn, f"miura.sponsors.{week or _week()}", "[]") or "[]")


def _latest_hot() -> dict | None:
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT title, url, score, angle, seen_at, queued FROM radar_items WHERE score IS NOT NULL "
                           "ORDER BY seen_at DESC, score DESC LIMIT 20").fetchall()
    rows = sorted((dict(r) for r in row), key=lambda r: (-(r["score"] or 0), r["seen_at"] or ""))
    return rows[0] if rows else None


def on_message(msg: dict) -> dict | None:
    """Team asks: 'newsletter item' {text, url} -> saved for Friday's draft; 'radar topic' -> latest hot story."""
    if msg.get("kind") not in ("request", "handoff", "fyi"):
        return None
    subj, p = (msg.get("subject") or "").lower(), msg.get("payload") or {}
    if "newsletter" in subj:
        text = str(p.get("text") or msg.get("body") or "").strip()
        if not text:
            return {"text": "Send payload {\"text\": ..., \"url\": ...}."}
        key = _extras_key()
        with db.connect() as conn:
            items = json.loads(db.kv_get(conn, key, "[]") or "[]")
            if not any(i["title"] == text[:200] for i in items):
                items.append({"reel_id": None, "title": text[:200], "hook": str(msg.get("body") or "")[:200],
                              "guide_url": p.get("url") or None, "blog_url": None, "from": msg.get("sender")})
                db.kv_set(conn, key, json.dumps(items[-5:]))
        return {"text": f"Saved for the next newsletter ({len(items[-5:])} extra item(s))."}
    if "audience" in subj or "community size" in subj:
        aud = audience()
        from . import community  # noqa: PLC0415

        return {"text": f"Offdefault audience {aud['total']}: newsletter {aud['newsletter']}, Telegram "
                        f"{aud['telegram']}, Discord {aud['discord']}", **aud, "links": community.links()}
    if "community post" in subj and msg.get("kind") in ("request", "handoff"):
        text = str(p.get("text") or msg.get("body") or "").strip()
        if not text:
            return {"text": "Send payload {\"text\": ...}."}
        from . import community  # noqa: PLC0415

        st = community.publish(f"team_{(msg.get('sender') or 'team').lower()}", text[:1500], ref=str(msg.get("id")))
        return {"text": f"Community post: {st} (a new kind of post waits for the owner's OK once).", "status": st}
    if "radar" in subj or "hot" in subj or "news" in subj:
        hot = _latest_hot()
        return {**hot, "text": f"Radar: {hot['title']} (score {hot['score']}) {hot['url']}"} if hot else \
            {"text": "Nothing on the radar yet."}
    return {"text": "Miura can answer: 'newsletter item' {text, url}, 'radar topic', 'audience', "
                    "'community post' {text}."} if msg.get("kind") != "fyi" else None


_posted_week_items = week_items


def week_items(days: int = 7) -> list[dict]:  # noqa: F811 - posted reels + items the team stashed
    return _posted_week_items(days) + newsletter_extras()


from . import community as _community  # noqa: E402,F401 - registers the "community.post" approval action
