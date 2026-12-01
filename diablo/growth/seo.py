"""Miura's SEO blog: an article version of every published guide on the guides site.

Pages live in the same GitHub Pages repo as the guides (diablo.publish.guides):
  blog/<slug>/index.html   article (title, meta, H1/H2, FAQ, Article + FAQPage JSON-LD, canonical, internal links)
  blog/index.html          list of articles
  sitemap.xml, robots.txt  at the site root (plus an optional Google Search Console verification file)

The first article waits for the owner's tap (approval "miura.publish_article"); after that articles go out on
their own when settings miura.blog_auto_after_first is true (default).
"""
from __future__ import annotations

import html
import json
import logging
import re

from .. import db, llm
from ..config import settings
from ..money import ledger
from ..publish import guides

log = logging.getLogger("diablo.seo")

BRAND = guides.BRAND
IG_URL = guides.INSTAGRAM_URL


def _cfg() -> dict:
    return (settings() or {}).get("miura") or {}


def ensure_tables(conn) -> None:
    guides.ensure_tables(conn)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS blog_posts (
            reel_id      INTEGER PRIMARY KEY,
            slug         TEXT UNIQUE,
            title        TEXT,
            meta         TEXT,
            url          TEXT,
            draft_json   TEXT,
            status       TEXT,          -- drafted | queued | live | failed
            approval_id  INTEGER,
            published_at TEXT,
            updated_at   TEXT
        )""")


def enabled() -> bool:
    """The blog needs the branded GitHub Pages site (Telegraph can't host it)."""
    try:
        return guides.provider() == "pages"
    except guides.GuideError:
        return False


def blog_root() -> str:
    return f"{guides._site_root()}blog/"


# ----------------------------------------------------------------------------- head extras

def gsc_token() -> str:
    """Google Search Console verification token from settings (accepts the full <meta> tag or just content)."""
    raw = str(_cfg().get("gsc_meta_tag") or "").strip()
    m = re.search(r'content\s*=\s*["\']([^"\']+)["\']', raw)
    return (m.group(1) if m else raw).strip()


def head_tags(extra_jsonld: list[dict] | None = None) -> str:
    out = []
    tok = gsc_token()
    if tok:
        out.append(f'<meta name="google-site-verification" content="{html.escape(tok)}">')
    for obj in extra_jsonld or []:
        data = json.dumps(obj, ensure_ascii=False).replace("</", "<\\/")
        out.append(f'<script type="application/ld+json">{data}</script>')
    return "\n".join(out)


def inject_head(page: str, extra: str) -> str:
    return page.replace("</head>", extra + "\n</head>", 1) if extra else page


# ----------------------------------------------------------------------------- drafting

def _slugify(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:70].strip("-")


PROMPT = """You are an SEO editor for "{brand}", a site with free step-by-step guides about AI agents and workflows
for creators, freelancers and small-business owners (mostly non-coders).
Turn this guide into a search-friendly blog article. Be accurate: only use facts in the guide; no invented stats,
prices or features. Clear, practical, short sentences.

Target keyword idea: {keyword}
Reel title: {reel_title}

GUIDE (markdown):
{md}

Return JSON:
{{"title": "SEO title, <= 60 chars, includes the main keyword",
  "meta_description": "<= 155 chars, benefit + keyword",
  "slug": "short-url-slug-with-keyword",
  "h1": "on-page headline",
  "intro": "2-3 sentence intro paragraph (markdown allowed)",
  "sections": [{{"h2": "section heading (question or how-to phrasing)", "body_md": "expanded markdown: steps, lists, code"}}],
  "faq": [{{"q": "real question people search", "a": "1-3 sentence answer"}}],
  "keywords": ["3-6 keyword phrases"]}}
Use 4-7 sections and 3-5 FAQs."""


def draft(reel_id: int) -> dict:
    """One ask_json: title/meta/outline + expanded body from the guide markdown. Stored as draft_json."""
    with db.connect() as conn:
        ensure_tables(conn)
        g = guides._load(conn, reel_id)
    data = llm.ask_json(PROMPT.format(brand=BRAND, keyword=g["keyword"] or "-", reel_title=g["reel_title"] or "-",
                                      md=g["md"][:12000]), tier="smart", max_tokens=6000)
    if not isinstance(data, dict) or not data.get("sections"):
        raise ValueError("article draft came back empty")
    data["title"] = str(data.get("title") or g["reel_title"] or g["keyword"])[:70]
    data["meta_description"] = str(data.get("meta_description") or "")[:160]
    with db.connect() as conn:
        ensure_tables(conn)
        slug = _slugify(data.get("slug") or data["title"]) or g["slug"]
        taken = conn.execute("SELECT 1 FROM blog_posts WHERE slug=? AND reel_id<>?", (slug, reel_id)).fetchone()
        data["slug"] = f"{slug}-{reel_id}" if taken else slug
        conn.execute(
            """INSERT INTO blog_posts (reel_id, slug, title, meta, draft_json, status, updated_at)
               VALUES (?,?,?,?,?, 'drafted', ?) ON CONFLICT(reel_id) DO UPDATE SET slug=excluded.slug,
               title=excluded.title, meta=excluded.meta, draft_json=excluded.draft_json, updated_at=excluded.updated_at""",
            (reel_id, data["slug"], data["title"], data["meta_description"], json.dumps(data), db.now()))
    return data


# ----------------------------------------------------------------------------- rendering

def _md(md: str) -> str:
    return guides.nodes_to_html(guides.md_to_nodes(md or "", "h3", "h4")[1])


def _related(conn, reel_id: int, n: int = 3) -> list[dict]:
    rows = conn.execute(
        """SELECT g.reel_id, g.url, g.keyword FROM guide_pages g WHERE g.provider='pages' AND g.reel_id<>?
           ORDER BY g.published_at DESC LIMIT ?""", (reel_id, n * 2)).fetchall()
    out, seen = [], set()
    for r in rows:
        if r["url"] in seen:
            continue
        seen.add(r["url"])
        b = conn.execute("SELECT title FROM blog_posts WHERE reel_id=?", (r["reel_id"],)).fetchone()
        out.append({"title": (b["title"] if b and b["title"] else None) or f"{(r['keyword'] or 'AI').title()} guide",
                    "url": r["url"]})
    return out[:n]


def article_html(reel_id: int, data: dict, published: str | None = None) -> tuple[str, str]:
    """Render the article -> (url, html)."""
    with db.connect() as conn:
        ensure_tables(conn)
        guide_url = guides.url_for(reel_id)
        related = _related(conn, reel_id)
    url = f"{blog_root()}{data['slug']}/"
    published = published or db.now()
    cfg = _cfg()
    e = html.escape
    parts = [f'<p class="kicker">Blog</p><h1>{e(data.get("h1") or data["title"])}</h1>', _md(data.get("intro", ""))]
    if guide_url:
        parts.append(f'<p><a href="{e(guide_url)}">Get the free step-by-step guide</a> (with copy-paste prompts).</p>')
    toc = [s for s in data.get("sections", []) if s.get("h2")]
    for s in toc:
        parts.append(f'<h2>{e(s["h2"])}</h2>\n{_md(s.get("body_md", ""))}')
    faq = [f for f in data.get("faq", []) if f.get("q") and f.get("a")]
    if faq:
        parts.append("<h2>FAQ</h2>" + "".join(f"<h3>{e(f['q'])}</h3><p>{e(f['a'])}</p>" for f in faq))
    links = [f'<li><a href="{e(r["url"])}">{e(r["title"])}</a></li>' for r in related]
    if cfg.get("shop_url"):
        links.append(f'<li><a href="{e(cfg["shop_url"])}">Templates and kits in the shop</a></li>')
    if cfg.get("audit_url"):
        links.append(f'<li><a href="{e(cfg["audit_url"])}">Get a free AI workflow audit for your business</a></li>')
    links.append(f'<li><a href="{e(guides._site_root())}">All free guides</a></li>')
    links.append(f'<li><a href="{e(blog_root())}">More articles</a></li>')
    parts.append("<h2>Keep going</h2><ul>" + "".join(links) + "</ul>")
    parts.append(f'<p class="made">Written by {e(BRAND)} — follow <a href="{IG_URL}">@letagentswork</a></p>')
    org = {"@type": "Organization", "name": BRAND, "url": IG_URL}
    jsonld = [{"@context": "https://schema.org", "@type": "Article", "headline": data["title"][:110],
               "description": data["meta_description"], "datePublished": published, "dateModified": db.now(),
               "author": org, "publisher": org, "mainEntityOfPage": url,
               "keywords": ", ".join(data.get("keywords") or [])}]
    if faq:
        jsonld.append({"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}} for f in faq]})
    page = guides._render(data["title"], data["meta_description"], url, "\n".join(parts))
    return url, inject_head(page, head_tags(jsonld))


def index_html() -> str:
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute("SELECT title, meta, url, published_at FROM blog_posts WHERE status='live'"
                            " ORDER BY published_at DESC").fetchall()
    e = html.escape
    cards = "\n".join(f'<li><a class="card" href="{e(r["url"])}"><b>{e(r["title"])}</b>'
                      f'<span>{e((r["published_at"] or "")[:10])} · {e(r["meta"] or "")}</span></a></li>'
                      for r in rows) or "<li>First article soon.</li>"
    body = ('<h1 class="hero">The <em>Let Agents Work</em> blog</h1>'
            '<p class="lede">Practical write-ups of AI agents and workflows that do real work.</p>'
            f'<ul class="cards">\n{cards}\n</ul>')
    page = guides._render("AI agents & workflows blog", "Practical AI agent and workflow tutorials from @letagentswork.",
                          blog_root(), body)
    return inject_head(page, head_tags())


def sitemap_xml() -> str:
    root = guides._site_root()
    with db.connect() as conn:
        ensure_tables(conn)
        urls = [(root, None), (f"{root}newsletter/", None), (blog_root(), None)]
        urls += [(r["url"], r["updated_at"]) for r in conn.execute(
            "SELECT url, updated_at FROM guide_pages WHERE provider='pages' AND url IS NOT NULL")]
        urls += [(r["url"], r["updated_at"]) for r in conn.execute(
            "SELECT url, updated_at FROM blog_posts WHERE status='live'")]
    seen, items = set(), []
    for u, mod in urls:
        if u in seen:
            continue
        seen.add(u)
        lm = f"<lastmod>{html.escape(mod[:10])}</lastmod>" if mod else ""
        items.append(f"  <url><loc>{html.escape(u)}</loc>{lm}</url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(items) + "\n</urlset>\n")


def robots_txt() -> str:
    return f"User-agent: *\nAllow: /\nSitemap: {guides._site_root()}sitemap.xml\n"


def rebuild_site_files() -> None:
    """Blog index, sitemap.xml, robots.txt and (if set) the GSC HTML verification file."""
    guides._gh_put("blog/index.html", index_html(), "blog: update index")
    guides._gh_put("sitemap.xml", sitemap_xml(), "seo: sitemap")
    guides._gh_put("robots.txt", robots_txt(), "seo: robots.txt")
    fname = str(_cfg().get("gsc_html_file") or "").strip()
    if re.fullmatch(r"google[0-9a-f]+\.html", fname):
        guides._gh_put(fname, f"google-site-verification: {fname}", "seo: search console verification")


# ----------------------------------------------------------------------------- publishing

def _push(reel_id: int) -> str:
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT draft_json, published_at FROM blog_posts WHERE reel_id=?", (reel_id,)).fetchone()
    if not row or not row["draft_json"]:
        raise ValueError(f"no article draft for reel {reel_id}")
    data = json.loads(row["draft_json"])
    url, page = article_html(reel_id, data, row["published_at"])
    guides._gh_put(".nojekyll", "", "guides: disable Jekyll")
    guides._gh_put(f"blog/{data['slug']}/index.html", page, f"blog: {data['slug']}")
    ts = db.now()
    with db.connect() as conn:
        conn.execute("UPDATE blog_posts SET status='live', url=?, published_at=COALESCE(published_at, ?), updated_at=?"
                     " WHERE reel_id=?", (url, ts, ts, reel_id))
    rebuild_site_files()
    log.info("blog article for reel %s live: %s", reel_id, url)
    return url


@ledger.register_action("miura.publish_article")
def _approved(payload: dict) -> None:
    _push(int(payload["reel_id"]))


def live_count() -> int:
    with db.connect() as conn:
        ensure_tables(conn)
        return conn.execute("SELECT COUNT(*) FROM blog_posts WHERE status='live'").fetchone()[0]


def publish_article(reel_id: int) -> str | None:
    """Draft (one LLM call) and publish the SEO article for a published guide.

    Returns the URL when it went live, or None when it was queued for the owner's approval
    (the first article always is; all are when miura.blog_auto_after_first is false).
    """
    if not enabled():
        raise guides.GuideError("blog needs the GitHub Pages guides site (GH_GUIDES_TOKEN + guides.pages_repo)")
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT status, draft_json FROM blog_posts WHERE reel_id=?", (reel_id,)).fetchone()
    if row and row["status"] == "queued":
        return None
    data = json.loads(row["draft_json"]) if row and row["draft_json"] else draft(reel_id)
    if row and row["status"] == "live":
        return _push(reel_id)  # refresh in place
    auto = bool(_cfg().get("blog_auto_after_first", True))
    if auto and live_count() > 0:
        return _push(reel_id)
    with db.connect() as conn:
        waiting = conn.execute("SELECT COUNT(*) FROM blog_posts WHERE status='queued'").fetchone()[0]
    if auto and waiting:  # first article still waiting for the owner: hold the rest as drafts
        return None
    sections = "\n".join(f"• {s.get('h2')}" for s in data.get("sections", []))
    aid = ledger.queue_approval(
        "miura", "miura.publish_article", f"Publish blog article: {data['title']}",
        f"{blog_root()}{data['slug']}/\nMeta: {data['meta_description']}\n\nSections:\n{sections}\n\n"
        f"FAQ: {len(data.get('faq') or [])} questions. After this first one, articles publish on their own.",
        {"reel_id": reel_id})
    with db.connect() as conn:
        conn.execute("UPDATE blog_posts SET status='queued', approval_id=? WHERE reel_id=?", (aid, reel_id))
    return None


def pending_reels() -> list[int]:
    """Reels whose guide is on the Pages site but that have no article yet (or only a held draft)."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute(
            """SELECT g.reel_id FROM guide_pages g JOIN reels r ON r.id=g.reel_id
               LEFT JOIN blog_posts b ON b.reel_id=g.reel_id
               WHERE g.provider='pages' AND r.status<>'rejected' AND r.parent_id IS NULL
                 AND (b.reel_id IS NULL OR b.status IN ('drafted','failed')) ORDER BY g.reel_id""").fetchall()
    return [r[0] for r in rows]


def publish_pending(limit: int = 1) -> list[str]:
    """Daily: write up to `limit` new articles. Returns status lines."""
    if not enabled():
        return []
    lines = []
    for rid in pending_reels()[:limit]:
        try:
            url = publish_article(rid)
            lines.append(f"Miura: blog article live {url}" if url else f"Miura: blog article for reel {rid} awaiting approval")
        except Exception as e:  # noqa: BLE001
            log.warning("blog article for reel %s failed: %s", rid, e)
            with db.connect() as conn:
                conn.execute("UPDATE blog_posts SET status='failed', updated_at=? WHERE reel_id=?", (db.now(), rid))
            lines.append(f"Miura: blog article for reel {rid} failed ({type(e).__name__})")
    return lines


def rows() -> list[list]:
    with db.connect() as conn:
        ensure_tables(conn)
        return [[r["reel_id"], r["title"], r["status"], r["url"] or "", (r["published_at"] or "")[:16]]
                for r in conn.execute("SELECT * FROM blog_posts ORDER BY reel_id DESC")]
