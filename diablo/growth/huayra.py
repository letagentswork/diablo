"""Huayra, the discoverability agent: SEO for YouTube and Instagram search, and AEO/GEO so Google and AI
answers (ChatGPT, Perplexity, Gemini, AI Overviews) find and cite Let Agents Work.

- YouTube: optimize_youtube() -> title (<=70, keyword first), description (keyword in the first 150 chars,
  chapters, guide/newsletter/Instagram links), tags, hashtags. Bus "seo youtube" {title, script}.
  Weekly: proposes metadata updates for existing videos (approval "huayra.update_youtube", videos.update).
- Instagram: optimize_instagram() -> keyword-first caption line, 3-5 hashtags, alt text. Bus "seo instagram".
  Monthly: profile name/bio keyword suggestions (approval; the owner edits in the app).
- Guides site (GitHub Pages, via guides._gh_put): /llms.txt, /llms-full.txt, /about/ (Organization/WebSite
  JSON-LD with sameAs), /faq/ (FAQPage JSON-LD from real questions). howto_jsonld() for guide pages.
- Weekly audit of our own pages (titles, meta, canonical, schema, broken links) -> `seo_audit`.
- Weekly GEO check: ask grounded search target questions, record if we appear / are cited -> `geo_checks`.
"""
from __future__ import annotations

import html
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import requests

from .. import db, llm
from ..config import env, settings
from ..money import ledger
from ..publish import guides
from . import seo

log = logging.getLogger("diablo.huayra")

NAME = "Huayra"
ROLE = "Discoverability: YouTube/Instagram SEO, AEO/GEO for the guides site, AI-answer tracking"
IST = ZoneInfo("Asia/Kolkata")
BRAND = guides.BRAND
TITLE_MAX = 70
FIRST = 150  # description characters shown before "more"
DEFAULT_QUESTIONS = [
    "best free AI agent guides",
    "how to build an AI email agent",
    "free n8n AI agent tutorial for beginners",
    "AI automation workflows for small business owners",
    "how to automate Instagram with AI agents",
]
STOP = set("a an the and or for to of in on with my your you i is are it this that how what why your free ai".split())


def _cfg() -> dict:
    return (settings() or {}).get("huayra") or {}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> str:
    return _now().astimezone(IST).date().isoformat()


def ensure_tables(conn) -> None:
    seo.ensure_tables(conn)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS geo_checks (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            date      TEXT NOT NULL,       -- IST date
            question  TEXT NOT NULL,
            engine    TEXT NOT NULL,       -- gemini-grounded (others later)
            appears   INTEGER,             -- brand/handle mentioned
            cited     INTEGER,             -- our site/profile URL in the answer
            snippet   TEXT,
            UNIQUE(date, question, engine)
        )""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS seo_audit (
            date    TEXT NOT NULL,
            url     TEXT NOT NULL,
            status  INTEGER,
            issues  TEXT,                  -- JSON list of fixes
            PRIMARY KEY (date, url)
        )""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS seo_meta (
            ref        TEXT PRIMARY KEY,   -- reel:<id> | yt:<video id> | ig:<reel id>
            platform   TEXT,
            json       TEXT,
            created_at TEXT
        )""")


# ============================================================================ brand entity

def same_as() -> list[str]:
    """Official profiles for sameAs, from settings brand + huayra.same_as (extra URLs) + BSKY_HANDLE."""
    b = (settings() or {}).get("brand") or {}
    ig = (b.get("instagram") or "letagentswork").lstrip("@")
    yt = (b.get("youtube") or "@letagentswork").lstrip("@")
    urls = [f"https://www.instagram.com/{ig}/", f"https://www.youtube.com/@{yt}", f"https://www.threads.com/@{ig}"]
    bsky = env("BSKY_HANDLE", required=False)
    if bsky:
        urls.append(f"https://bsky.app/profile/{bsky.lstrip('@')}")
    urls += [u for u in (_cfg().get("same_as") or []) if u]
    return list(dict.fromkeys(urls))


def _root() -> str:
    return guides._site_root()


def organization_jsonld() -> dict:
    b = (settings() or {}).get("brand") or {}
    org = {"@context": "https://schema.org", "@type": "Organization", "@id": f"{_root()}#org", "name": BRAND,
           "alternateName": ["@letagentswork", "LetAgentsWork"], "url": _root(),
           "description": f"{BRAND}: free step-by-step guides to AI agents and automation workflows. "
                          f"{b.get('tagline', '')}".strip(),
           "sameAs": same_as(), "knowsAbout": ["AI agents", "AI automation", "n8n", "workflow automation"]}
    logo = _cfg().get("logo_url")
    if logo:
        org["logo"] = logo
    return org


def person_jsonld() -> dict | None:
    """Only if the owner chooses to be public (settings huayra.person_name); the brand is faceless by default."""
    name = _cfg().get("person_name")
    if not name:
        return None
    return {"@context": "https://schema.org", "@type": "Person", "name": name, "worksFor": {"@id": f"{_root()}#org"},
            "url": f"{_root()}about/", "sameAs": _cfg().get("person_same_as") or []}


def website_jsonld() -> dict:
    return {"@context": "https://schema.org", "@type": "WebSite", "@id": f"{_root()}#site", "name": BRAND,
            "url": _root(), "publisher": {"@id": f"{_root()}#org"}}


# ============================================================================ YouTube SEO

_HEAD = re.compile(r"\b((?:ai\s+)?(?:[a-z0-9+-]+\s+){0,2}(?:agents?|automations?|workflows?|chatbots?|assistants?))\b", re.I)


def keyword_of(title: str, script: dict | None = None, keyword: str | None = None) -> str:
    """Search phrase to lead with: script 'seo_keyword' > multi-word keyword > '<...> agent/workflow' phrase in the
    title > 'AI <first key words>'."""
    if script and script.get("seo_keyword"):
        return str(script["seo_keyword"]).strip()
    if keyword and len(keyword.split()) > 1:
        return keyword.strip()
    m = _HEAD.search(title or "")
    if m:
        words = m.group(1).split()
        while words and words[0].lower() in STOP - {"ai"}:
            words = words[1:]
        if words:
            return " ".join("AI" if w.lower() == "ai" else w for w in words)
    words = [w for w in re.findall(r"[A-Za-z0-9+#.-]+", title or "") if w.lower() not in STOP]
    return " ".join(words[:3]) or (keyword or BRAND)


def _cap(t: str, n: int) -> str:
    t = " ".join((t or "").replace("<", "").replace(">", "").split())
    return t if len(t) <= n else t[: n - 1].rsplit(" ", 1)[0].rstrip(" ,.:;-|") + "…"


def seo_title(title: str, kw: str) -> str:
    """Keyword first, <=70 chars: 'This AI email agent sorts my inbox' -> 'AI email agent sorts my inbox'."""
    out = _seo_title(" ".join((title or "").split()), kw)
    return out if re.match(r"\S*\d", out) else out[:1].upper() + out[1:]


def _seo_title(t: str, kw: str) -> str:
    i = t.lower().find(kw.lower())
    if i == 0:
        return _cap(t, TITLE_MAX)
    if i > 0:
        before, after = t[:i].strip(" :-|,"), t[i:]
        keep = [w for w in before.split() if w.lower() not in STOP]
        return _cap(f"{after} | {before}" if keep else after, TITLE_MAX)
    if t and t.lower().split()[0] == kw.lower().split()[0]:
        return _cap(t, TITLE_MAX)  # the key words already lead the title
    return _cap(f"{kw}: {t}" if t else kw, TITLE_MAX)


def _ts(sec: int) -> str:
    return f"{sec // 60}:{sec % 60:02d}"


def chapters(scenes: list[dict], wps: float = 2.6) -> list[str]:
    """YouTube chapters from scene sections: first at 0:00, >=3 chapters, each >=10s; [] if that can't hold."""
    marks, t, last = [], 0.0, None
    for s in scenes or []:
        sec = (s.get("section") or "").strip()
        if sec and sec != last:
            marks.append((int(t), sec))
            last = sec
        t += len((s.get("narration") or "").split()) / wps
    if len(marks) < 3 or marks[0][0] != 0:
        return []
    ok = [marks[0]]
    for m in marks[1:]:
        if m[0] - ok[-1][0] >= 10:
            ok.append(m)
    if len(ok) < 3 or t - ok[-1][0] < 10:
        return []
    return [f"{_ts(s)} {name}" for s, name in ok]


def _hashtags(script: dict, kw: str, n: int, first: str | None = None) -> list[str]:
    raw = script.get("hashtags") or []
    if isinstance(raw, str):
        raw = raw.replace(",", " ").split()
    tags = ([first] if first else []) + ["#" + re.sub(r"[^A-Za-z0-9]", "", kw.title())]
    tags += ["#" + str(t).lstrip("#") for t in raw if str(t).strip("# ")] + ["#AIagents", "#AIautomation"]
    out: list[str] = []
    for t in tags:
        if len(t) > 1 and t.lower() not in (o.lower() for o in out):
            out.append(t)
    return out[:n]


def links() -> dict:
    out = {"instagram": same_as()[0]}
    try:
        out["guides"] = _root()
        out["newsletter"] = f"{_root()}newsletter/"
    except guides.GuideError:
        pass
    return out


def optimize_youtube(reel_id: int | None = None, title: str | None = None, script: dict | None = None,
                     keyword: str | None = None, guide_url: str | None = None) -> dict:
    """{title, description, tags, hashtags, keyword} for a reel (by id) or a {title, script} pair. No LLM call."""
    if reel_id is not None:
        with db.connect() as conn:
            r = conn.execute("SELECT keyword, script_json FROM reels WHERE id=?", (reel_id,)).fetchone()
        if r:
            script = script or json.loads(r["script_json"] or "{}")
            keyword = keyword or r["keyword"]
        try:
            guide_url = guide_url or guides.url_for(reel_id)
        except Exception:  # noqa: BLE001
            guide_url = None
    script = script or {}
    title = title or script.get("title") or script.get("hook") or ""
    kw = keyword_of(title, script, keyword)
    t = seo_title(title, kw)
    hook = " ".join((script.get("caption") or script.get("hook") or title).split())
    lead = hook if kw.lower() in hook[:FIRST].lower() else f"{kw}: {hook}"
    lead = _cap(lead, FIRST)
    lk = links()
    body = [lead]
    ch = chapters(script.get("scenes") or [])
    if ch:
        body.append("Chapters\n" + "\n".join(ch))
    cta = []
    if script.get("keyword") or keyword:
        cta.append(f'Comment "{(script.get("keyword") or keyword).upper()}" on Instagram @letagentswork for the free guide.')
    if guide_url:
        cta.append(f"Free step-by-step guide: {guide_url}")
    if lk.get("newsletter"):
        cta.append(f"Weekly best AI agents (free newsletter): {lk['newsletter']}")
    cta.append(f"More guides: {lk.get('guides', lk['instagram'])}")
    body.append("\n".join(cta))
    tags_h = _hashtags(script, kw, 3, "#Shorts")
    body.append(" ".join(tags_h))
    words = [kw, *[h.lstrip("#") for h in tags_h if h != "#Shorts"], "AI agents", "AI automation", BRAND,
             f"{kw} tutorial", "no code automation"]
    from ..publish import youtube

    out = {"keyword": kw, "title": t, "description": youtube._limit_bytes("\n\n".join(body)),
           "tags": youtube._tags(words), "hashtags": tags_h}
    if reel_id is not None:
        _remember(f"reel:{reel_id}", "youtube", out)
    return out


def _remember(ref: str, platform: str, data: dict) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("INSERT INTO seo_meta (ref, platform, json, created_at) VALUES (?,?,?,?) ON CONFLICT(ref)"
                     " DO UPDATE SET json=excluded.json, created_at=excluded.created_at",
                     (ref, platform, json.dumps(data), db.now()))


def propose_youtube_updates(limit: int = 3) -> list[str]:
    """Weekly: compare live metadata of posted Shorts to optimized metadata; queue updates for approval."""
    if not env("YT_REFRESH_TOKEN", required=False):
        return []
    from ..publish import youtube

    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute("SELECT id, yt_video_id FROM reels WHERE yt_video_id IS NOT NULL AND status='posted'"
                            " AND id NOT IN (SELECT CAST(substr(ref, 6) AS INTEGER) FROM seo_meta WHERE ref LIKE 'done:%')"
                            " ORDER BY posted_at DESC LIMIT 20").fetchall()
    if not rows:
        return []
    ids = [r["yt_video_id"] for r in rows]
    try:
        live = {i["id"]: i for i in youtube.api("GET", "videos", {"part": "snippet", "id": ",".join(ids)}).get("items", [])}
    except Exception as e:  # noqa: BLE001
        log.warning("videos.list failed: %s", e)
        return []
    queued = 0
    for r in rows:
        snip = (live.get(r["yt_video_id"]) or {}).get("snippet")
        if not snip or queued >= limit:
            continue
        new = optimize_youtube(r["id"])
        if snip.get("title") == new["title"] and snip.get("description") == new["description"]:
            continue
        ledger.queue_approval(NAME.lower(), "huayra.update_youtube", f"Update YouTube SEO for reel {r['id']}",
                              f"Now: {snip.get('title')}\nNew: {new['title']}\n\n{new['description'][:600]}",
                              {"video_id": r["yt_video_id"], "reel_id": r["id"], "title": new["title"],
                               "description": new["description"], "tags": new["tags"],
                               "categoryId": snip.get("categoryId") or "28"})
        _remember(f"done:{r['id']}", "youtube", {"queued": True})
        queued += 1
    return [f"Huayra: {queued} YouTube metadata update(s) queued"] if queued else []


@ledger.register_action("huayra.update_youtube")
def update_youtube(payload: dict) -> None:
    """videos.update (snippet). Needs the youtube.force-ssl scope. 50 quota units per call."""
    from ..publish import youtube

    youtube.api("PUT", "videos", {"part": "snippet"}, {
        "id": payload["video_id"],
        "snippet": {"title": payload["title"], "description": payload["description"], "tags": payload.get("tags") or [],
                    "categoryId": payload.get("categoryId") or "28"}})


# ============================================================================ Instagram SEO

def optimize_instagram(script: dict, keyword: str | None = None) -> dict:
    """{caption, first_line, hashtags, alt_text, keyword}. Instagram search reads captions, alt text and the name field."""
    title = script.get("title") or script.get("hook") or ""
    kw = keyword_of(title, script, keyword)
    hook = " ".join((script.get("hook") or title).split())
    first = hook if kw.lower() in hook.lower() else f"{kw.title() if kw.islower() else kw}: {hook}"
    first = _cap(first, 125)  # first ~125 characters show before "more"
    rest = (script.get("caption") or "").strip()
    if rest.lower().startswith(hook.lower()):
        rest = rest[len(hook):].strip(" .,:;-\n")
    tags = _hashtags(script, kw, int(_cfg().get("ig_hashtags", 4)))
    tags = tags[:5] if len(tags) >= 3 else (tags + ["#AItools", "#automation"])[:3]
    steps = [s.get("narration", "") for s in (script.get("scenes") or [])][:3]
    alt = _cap(f"Motion-graphics reel about {kw}: " + " ".join(steps), 280) if steps else f"Reel about {kw}"
    caption = "\n\n".join(x for x in (first, rest, " ".join(tags)) if x)
    return {"keyword": kw, "first_line": first, "caption": caption[:2200], "hashtags": tags, "alt_text": alt}


PROFILE_PROMPT = """Suggest Instagram profile SEO for "{brand}" (@letagentswork), niche: {niche}.
Instagram search matches the Name field and bio keywords. Top keywords from our recent reels: {kws}.
Reply JSON: {{"name": "<=30 chars, brand + main keyword", "bio": "<=150 chars, keyword-rich, with CTA>",
"youtube_description_first_line": "<=150 chars"}}"""


def profile_suggestions() -> int | None:
    """Monthly: one approval with name/bio suggestions (the owner edits them in the app)."""
    with db.connect() as conn:
        kws = [r["keyword"] for r in conn.execute("SELECT keyword FROM reels WHERE keyword IS NOT NULL"
                                                  " ORDER BY id DESC LIMIT 15")]
    b = (settings() or {}).get("brand") or {}
    try:
        s = llm.ask_json(PROFILE_PROMPT.format(brand=BRAND, niche=b.get("niche", "AI agents"), kws=", ".join(kws)),
                         tier="fast", max_tokens=600)
    except Exception as e:  # noqa: BLE001
        log.warning("Profile suggestions failed: %s", e)
        return None
    steps = ("Instagram app -> Profile -> Edit profile -> Name / Bio -> paste -> Done.\n"
             "YouTube Studio -> Customization -> Basic info -> Description -> Publish.")
    return ledger.queue_approval(NAME.lower(), "huayra.profile_done", "Profile SEO: new name/bio suggestion",
                                 f"Name: {s.get('name')}\nBio: {s.get('bio')}\nYouTube: "
                                 f"{s.get('youtube_description_first_line')}\n\n{steps}", s)


@ledger.register_action("huayra.profile_done")
def profile_done(payload: dict) -> None:
    """The owner edits the profile by hand; approving just records it."""
    _remember(f"profile:{_today()}", "instagram", payload)


# ============================================================================ AEO / GEO site files

def _entries() -> list[dict]:
    with db.connect() as conn:
        ensure_tables(conn)
        g = conn.execute("SELECT gp.reel_id, gp.url, r.script_json, r.guide_path FROM guide_pages gp LEFT JOIN reels r"
                         " ON r.id = gp.reel_id WHERE gp.provider='pages' AND gp.url IS NOT NULL ORDER BY gp.reel_id"
                         ).fetchall()
        b = conn.execute("SELECT title, meta, url FROM blog_posts WHERE status='live' ORDER BY published_at").fetchall()
    out = []
    for r in g:
        sc = json.loads(r["script_json"] or "{}")
        out.append({"kind": "guide", "url": r["url"], "title": sc.get("title") or f"Guide {r['reel_id']}",
                    "summary": sc.get("hook") or "", "path": r["guide_path"]})
    out += [{"kind": "blog", "url": r["url"], "title": r["title"], "summary": r["meta"] or ""} for r in b]
    return out


def llms_txt() -> str:
    """https://llmstxt.org format: H1, blockquote summary, then sections of markdown links."""
    root, e = _root(), _entries()
    lines = [f"# {BRAND}", "", f"> Free step-by-step guides to AI agents and automation workflows for creators, "
             "freelancers and small businesses, by @letagentswork on Instagram and YouTube.", "",
             f"{BRAND} (also written LetAgentsWork, @letagentswork) publishes one practical build per reel: the tools, "
             "the steps and what it costs.", "", "## Guides"]
    lines += [f"- [{x['title']}]({x['url']}): {x['summary']}".rstrip(": ") for x in e if x["kind"] == "guide"] or ["- Coming soon"]
    blog = [x for x in e if x["kind"] == "blog"]
    if blog:
        lines += ["", "## Blog"] + [f"- [{x['title']}]({x['url']}): {x['summary']}".rstrip(": ") for x in blog]
    lines += ["", "## About", f"- [About {BRAND}]({root}about/): who we are and official profiles",
              f"- [FAQ]({root}faq/): common questions about AI agents", "", "## Optional",
              f"- [Full text for LLMs]({root}llms-full.txt)"] + [f"- [{u}]({u})" for u in same_as()]
    return "\n".join(lines) + "\n"


def llms_full_txt(max_chars: int = 400_000) -> str:
    """Every guide's markdown in one file, so assistants can read the whole site in one fetch."""
    parts = [llms_txt()]
    for x in _entries():
        if x["kind"] != "guide" or not x.get("path"):
            continue
        try:
            with open(x["path"], encoding="utf-8") as f:
                md = f.read()
        except OSError:
            continue
        parts.append(f"\n---\n\nSource: {x['url']}\n\n{md.strip()}\n")
    return "".join(parts)[:max_chars]


def _ld(obj: dict) -> str:
    return seo.head_tags([obj])


def about_html() -> str:
    e = html.escape
    profiles = "".join(f'<li><a href="{e(u)}" rel="me">{e(u)}</a></li>' for u in same_as())
    body = (f'<h1 class="hero">About <em>{e(BRAND)}</em></h1>'
            f'<p class="lede">{e(BRAND)} (@letagentswork) makes free, step-by-step guides to AI agents and automation '
            'workflows that do real work: the tools, the steps and what it costs. Every reel on Instagram and YouTube '
            'Shorts comes with a written guide on this site.</p>'
            '<h2>What you will find here</h2><ul><li>Guides: one build per reel, beginner friendly.</li>'
            '<li>Blog: longer write-ups of the best agents.</li><li>Newsletter: the best AI agents each week.</li></ul>'
            f'<h2>Official profiles</h2><ul>{profiles}</ul>')
    page = guides._render(f"About {BRAND}", f"{BRAND} makes free step-by-step guides to AI agents and workflows.",
                          f"{_root()}about/", body)
    extra = [organization_jsonld(), website_jsonld()] + ([person_jsonld()] if person_jsonld() else [])
    return seo.inject_head(page, seo.head_tags(extra))


def collect_questions(limit: int = 12) -> list[str]:
    """Real questions: comments ending in '?' on our posts and competitor captions, newest first."""
    qs: list[str] = []
    with db.connect() as conn:
        try:
            from ..engage import comments

            comments.ensure_tables(conn)
            qs += [r["text"] for r in conn.execute("SELECT text FROM engagements WHERE text LIKE '%?%'"
                                                    " ORDER BY created_at DESC LIMIT 40")]
        except Exception as e:  # noqa: BLE001
            log.warning("engagements unreadable: %s", e)
        qs += [m for (c,) in conn.execute("SELECT caption FROM competitor_posts WHERE caption LIKE '%?%' LIMIT 40")
               for m in re.findall(r"[^.!?\n]{12,140}\?", c or "")]
    seen, out = set(), []
    for q in qs:
        q = " ".join(q.split()).strip()
        k = q.lower()
        if 12 <= len(q) <= 160 and k not in seen:
            seen.add(k)
            out.append(q)
    return out[:limit]


FAQ_PROMPT = """You write the FAQ for "{brand}", a site of free guides to AI agents and automation workflows.
Questions real people asked us: {asked}
Search-style questions people also ask about: {topics}
Pick the 8 most useful, merge duplicates, and answer each in 40-80 words: direct answer first, practical, no hype,
mention free tools where true. Reply JSON: [{{"q": "...", "a": "..."}}]"""


def faq_items() -> list[dict]:
    """One LLM call (weekly). Questions come from our comments/competitor captions + 'People also ask' topics."""
    topics = _cfg().get("geo_questions") or DEFAULT_QUESTIONS
    data = llm.ask_json(FAQ_PROMPT.format(brand=BRAND, asked=json.dumps(collect_questions()), topics=json.dumps(topics)),
                        tier="fast", max_tokens=2500)
    return [{"q": str(d["q"]).strip(), "a": str(d["a"]).strip()} for d in data if d.get("q") and d.get("a")][:10]


def faq_jsonld(items: list[dict]) -> dict:
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": i["q"], "acceptedAnswer": {"@type": "Answer", "text": i["a"]}}
                           for i in items]}


def faq_html(items: list[dict]) -> str:
    e = html.escape
    qa = "".join(f"<h2>{e(i['q'])}</h2><p>{e(i['a'])}</p>" for i in items)
    page = guides._render("AI agents FAQ", "Straight answers to common questions about AI agents and automation.",
                          f"{_root()}faq/", f'<h1 class="hero">AI agents <em>FAQ</em></h1>{qa}')
    return seo.inject_head(page, seo.head_tags([faq_jsonld(items), organization_jsonld()]))


def howto_jsonld(reel_id: int) -> dict | None:
    """HowTo JSON-LD from a guide's numbered steps (for the lead to add to guide pages via seo.head_tags).
    Google no longer shows HowTo rich results, but assistants parse the structure."""
    with db.connect() as conn:
        r = conn.execute("SELECT guide_path, script_json FROM reels WHERE id=?", (reel_id,)).fetchone()
    if not r or not r["guide_path"]:
        return None
    try:
        with open(r["guide_path"], encoding="utf-8") as f:
            md = f.read()
    except OSError:
        return None
    steps = re.findall(r"^\s*\d{1,2}[.)]\s+(.+)$", md, re.M)
    if len(steps) < 2:
        return None
    name = (re.search(r"^#\s+(.+)$", md, re.M) or [None, json.loads(r["script_json"] or "{}").get("title", "")])[1]
    return {"@context": "https://schema.org", "@type": "HowTo", "name": name,
            "step": [{"@type": "HowToStep", "position": i + 1, "text": re.sub(r"[*_`]", "", s).strip()}
                     for i, s in enumerate(steps[:20])]}


def publish_site_files(with_faq: bool = True) -> list[str]:
    """Push llms.txt, llms-full.txt, about/ and (weekly) faq/ to the guides repo. Returns changed paths."""
    if not seo.enabled():
        return []
    files = {"llms.txt": llms_txt(), "llms-full.txt": llms_full_txt(), "about/index.html": about_html()}
    if with_faq:
        try:
            items = faq_items()
            if items:
                files["faq/index.html"] = faq_html(items)
        except Exception as e:  # noqa: BLE001
            log.warning("FAQ skipped: %s", e)
    return [p for p, c in files.items() if guides._gh_put(p, c, f"aeo: {p}")]


# ============================================================================ weekly audit

def _tag(page: str, pattern: str) -> str | None:
    m = re.search(pattern, page, re.I | re.S)
    return html.unescape(m.group(1)).strip() if m else None


def audit_page(url: str, page: str, status: int) -> list[str]:
    """Fixes for one page (empty = clean)."""
    if status >= 400:
        return [f"HTTP {status}: page is down or missing"]
    fixes = []
    title = _tag(page, r"<title[^>]*>(.*?)</title>")
    if not title:
        fixes.append("Add a <title>")
    elif not 15 <= len(title) <= 65:
        fixes.append(f"Title is {len(title)} chars; aim for 15-65")
    desc = _tag(page, r'<meta\s+name=["\']description["\']\s+content=["\'](.*?)["\']')
    if not desc:
        fixes.append("Add a meta description")
    elif not 50 <= len(desc) <= 160:
        fixes.append(f"Meta description is {len(desc)} chars; aim for 50-160")
    if not re.search(r'<link\s+rel=["\']canonical["\']', page, re.I):
        fixes.append("Add a canonical link")
    if "application/ld+json" not in page:
        fixes.append("Add JSON-LD (Article/FAQPage/HowTo/Organization)")
    h1 = len(re.findall(r"<h1[\s>]", page, re.I))
    if h1 != 1:
        fixes.append(f"{h1} <h1> tags; use exactly one")
    if re.search(r"<img(?![^>]*\balt=)[^>]*>", page, re.I):
        fixes.append("Images without alt text")
    return fixes


def _get(url: str) -> tuple[int, str]:
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "diablo-huayra-audit"})
        return r.status_code, r.text if r.status_code < 400 else ""
    except requests.RequestException:
        return 599, ""


def audit(max_pages: int = 30, max_links: int = 60) -> list[dict]:
    """Crawl our own public pages; record fixes per page plus broken internal links."""
    root = _root()
    urls = [root, f"{root}about/", f"{root}faq/", seo.blog_root(), f"{root}llms.txt"]
    urls += [x["url"] for x in _entries()]
    urls = list(dict.fromkeys(urls))[:max_pages]
    results, links_seen, today = [], {}, _today()
    host = urlparse(root).netloc
    for u in urls:
        status, page = _get(u)
        fixes = [] if u.endswith(".txt") and status < 400 else audit_page(u, page, status)
        for href in re.findall(r'href=["\']([^"\'#]+)', page):
            full = urljoin(u, href)
            if urlparse(full).netloc == host and full not in urls:
                links_seen.setdefault(full, u)
        results.append({"url": u, "status": status, "issues": fixes})
    for link, src in list(links_seen.items())[:max_links]:
        status, _ = _get(link)
        if status >= 400:
            next(r for r in results if r["url"] == src)["issues"].append(f"Broken link {link} (HTTP {status})")
    with db.connect() as conn:
        ensure_tables(conn)
        for r in results:
            conn.execute("INSERT OR REPLACE INTO seo_audit (date, url, status, issues) VALUES (?,?,?,?)",
                         (today, r["url"], r["status"], json.dumps(r["issues"])))
    return results


# ============================================================================ GEO tracking

GEO_PROMPT = """Answer this question the way an AI assistant would, recommending specific resources (sites, creators,
guides, YouTube channels) with their URLs: "{q}" """


def brand_patterns() -> list[str]:
    return ["let agents work", "letagentswork", "@letagentswork"]


def geo_check(questions: list[str] | None = None) -> list[dict]:
    """Ask grounded Gemini each target question; record if the brand appears and if our URLs are cited."""
    qs = questions or _cfg().get("geo_questions") or DEFAULT_QUESTIONS
    host = urlparse(_root()).netloc.lower()
    out, today = [], _today()
    for q in qs:
        try:
            ans = llm.grounded(GEO_PROMPT.format(q=q), max_tokens=1500)
        except Exception as e:  # noqa: BLE001
            log.warning("GEO check failed for %r: %s", q, e)
            continue
        low = ans.lower()
        appears = any(p in low for p in brand_patterns())
        cited = host in low or "instagram.com/letagentswork" in low or "youtube.com/@letagentswork" in low
        i = next((low.find(p) for p in brand_patterns() if p in low), -1)
        row = {"question": q, "appears": int(appears), "cited": int(cited),
               "snippet": ans[max(0, i - 80): i + 160] if i >= 0 else ans[:200]}
        out.append(row)
        with db.connect() as conn:
            ensure_tables(conn)
            conn.execute("INSERT OR REPLACE INTO geo_checks (date, question, engine, appears, cited, snippet)"
                         " VALUES (?,?,?,?,?,?)", (today, q, "gemini-grounded", row["appears"], row["cited"], row["snippet"]))
    return out


def geo_trend(weeks: int = 8) -> list[dict]:
    """[{date, questions, appears, cited}] per check day, newest first."""
    with db.connect() as conn:
        ensure_tables(conn)
        return [dict(r) for r in conn.execute(
            "SELECT date, COUNT(*) AS questions, SUM(appears) AS appears, SUM(cited) AS cited FROM geo_checks"
            " GROUP BY date ORDER BY date DESC LIMIT ?", (weeks,))]


# ============================================================================ agent contract

def _once(key: str, value: str) -> bool:
    with db.connect() as conn:
        ensure_tables(conn)
        if db.kv_get(conn, key) == value:
            return False
        db.kv_set(conn, key, value)
        return True


def _week() -> str:
    y, w, _ = _now().astimezone(IST).isocalendar()
    return f"{y}-W{w:02d}"


def tick() -> list[str]:
    """Daily: refresh llms.txt/about (cheap, no LLM). Weekly (settings huayra.weekday, default Wed): FAQ, audit,
    GEO check, YouTube metadata proposals. Monthly: profile suggestions."""
    lines: list[str] = []
    cfg = _cfg()
    if not seo.enabled():
        lines.append("Huayra: waiting for the GitHub Pages guides site (GH_GUIDES_TOKEN + guides.pages_repo)")
    weekly = _now().astimezone(IST).weekday() == int(cfg.get("weekday", 2)) and _once("huayra_weekly", _week())
    if _once("huayra_daily", _today()) and seo.enabled() and not weekly:
        try:
            changed = publish_site_files(with_faq=False)
            if changed:
                lines.append(f"Huayra: updated {', '.join(changed)}")
        except Exception as e:  # noqa: BLE001
            lines.append(f"Huayra: site files failed ({type(e).__name__})")
    if weekly:
        for label, fn in (("site files", lambda: publish_site_files(with_faq=True)), ("audit", audit),
                          ("GEO check", geo_check), ("YouTube SEO", propose_youtube_updates)):
            if label in ("site files", "audit") and not seo.enabled():
                continue
            try:
                res = fn()
            except Exception as e:  # noqa: BLE001
                lines.append(f"Huayra: {label} failed ({type(e).__name__})")
                continue
            if label == "audit":
                bad = sum(1 for r in res if r["issues"])
                lines.append(f"Huayra: audited {len(res)} pages, {bad} need fixes")
            elif label == "GEO check" and res:
                lines.append(f"Huayra: AI answers mention us in {sum(r['appears'] for r in res)}/{len(res)} questions")
            elif label == "YouTube SEO":
                lines += res
    if _once("huayra_monthly", _now().astimezone(IST).strftime("%Y-%m")) and profile_suggestions():
        lines.append("Huayra: profile SEO suggestion queued")
    return lines


def morning() -> str:
    """e.g. 'Huayra: AI answers 1/5 questions · 3 pages need SEO fixes · llms.txt live'."""
    t = geo_trend(1)
    parts = [f"AI answers {t[0]['appears'] or 0}/{t[0]['questions']} questions" if t else "AI answers: first check pending"]
    with db.connect() as conn:
        ensure_tables(conn)
        d = conn.execute("SELECT MAX(date) FROM seo_audit").fetchone()[0]
        if d:
            bad = sum(1 for (i,) in conn.execute("SELECT issues FROM seo_audit WHERE date=?", (d,)) if json.loads(i))
            parts.append(f"{bad} page{'s' if bad != 1 else ''} need SEO fixes")
    return "Huayra: " + " · ".join(parts)


def sheet_tabs() -> list[tuple[str, list[str], list[list]]]:
    with db.connect() as conn:
        ensure_tables(conn)
        d = conn.execute("SELECT MAX(date) FROM seo_audit").fetchone()[0]
        aud = [[r["date"], r["url"], r["status"], "; ".join(json.loads(r["issues"])) or "OK"]
               for r in conn.execute("SELECT * FROM seo_audit WHERE date=? ORDER BY url", (d,))] if d else []
        geo = [[r["date"], r["question"], r["engine"], "yes" if r["appears"] else "no", "yes" if r["cited"] else "no",
                r["snippet"]] for r in conn.execute("SELECT * FROM geo_checks ORDER BY date DESC, id LIMIT 200")]
    trend = [[t["date"], "TREND", "", f"{t['appears'] or 0}/{t['questions']}", f"{t['cited'] or 0}/{t['questions']}", ""]
             for t in geo_trend()]
    return [("SEO", ["Audit date", "URL", "HTTP", "Fixes"], aud),
            ("AI answers", ["Date", "Question", "Engine", "Mentioned", "Cited", "Snippet"], trend + geo)]


def sheet_tab() -> tuple[str, list[str], list[list]]:
    return sheet_tabs()[0]


def on_message(msg: dict) -> dict | None:
    """'seo youtube' {title, script, keyword?, reel_id?} -> metadata; 'seo instagram' {script} -> caption kit."""
    if msg.get("kind") in ("reply", "fyi"):
        return None
    subj, p = (msg.get("subject") or "").lower(), msg.get("payload") or {}
    if "seo" in subj and "youtube" in subj:
        m = optimize_youtube(p.get("reel_id"), p.get("title"), p.get("script"), p.get("keyword"), p.get("guide_url"))
        return {"text": m["title"], **m}
    if "seo" in subj and "instagram" in subj:
        m = optimize_instagram(p.get("script") or {}, p.get("keyword"))
        return {"text": m["first_line"], **m}
    if "geo" in subj or "ai answers" in subj:
        t = geo_trend(1)
        return {"text": morning(), "trend": t}
    return None


def health() -> list[dict]:
    out = []

    def add(check, ok, detail, fix):
        out.append({"check": check, "status": "green" if ok else "amber", "detail": detail, "fix": "" if ok else fix})

    add("Huayra: guides site", seo.enabled(), "GitHub Pages guides site", "Set GH_GUIDES_TOKEN + guides.pages_repo")
    t = geo_trend(1)
    stale = not t or (_now().date() - datetime.fromisoformat(t[0]["date"]).date()).days > 10
    add("Huayra: GEO checks", not stale, f"last {t[0]['date'] if t else 'never'}", "Check Gemini quota / run log")
    add("Huayra: YouTube SEO updates", bool(env("YT_REFRESH_TOKEN", required=False)), "YouTube token (force-ssl)",
        "Run youtube_auth and set YT_REFRESH_TOKEN")
    return out
