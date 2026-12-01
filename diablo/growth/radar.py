"""Miura's AI news radar ("Countach" duties): spot breaking AI-agent news worth a same-day reel.

Daily `scan()` reads free sources (Hacker News front page via the Algolia API, new GitHub repos via the search
API, the AI labs' RSS feeds, and Gemini grounded search as a fallback), dedups them in `radar_items`, scores the
new ones in ONE ask_json, and queues approval "radar.make_reel" for a story that scores >= 8 and is < 36h old.
On approve the topic goes to kv `radar_topic` and kv `radar_make_now`=1; Diablo's next run makes the reel.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from typing import Callable

import requests

from .. import db, llm
from ..config import settings
from ..money import ledger

log = logging.getLogger("diablo.radar")

HN_API = "https://hn.algolia.com/api/v1/search"
GH_SEARCH = "https://api.github.com/search/repositories"
# Official feeds where they exist. Anthropic and Meta AI publish no RSS; the Olshansk/rss-feeds project
# (open source, regenerated hourly on GitHub Actions) scrapes their news pages into feeds.
FEEDS = {
    "openai": "https://openai.com/news/rss.xml",
    "deepmind": "https://deepmind.google/blog/rss.xml",
    "google_ai": "https://blog.google/technology/ai/rss/",
    "anthropic": "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_anthropic_news.xml",
    "meta_ai": "https://raw.githubusercontent.com/Olshansk/rss-feeds/main/feeds/feed_meta_ai.xml",
}
AI_WORDS = re.compile(r"\b(AI|A\.I\.|LLMs?|GPT[-\w.]*|agents?|agentic|Claude|Gemini|OpenAI|Anthropic|DeepMind|Llama|"
                      r"Mistral|Qwen|DeepSeek|RAG|MCP|copilot|chatbot|n8n|Zapier|automation)\b", re.I)
UA = {"User-Agent": "diablo-radar/1.0"}
ATOM = "{http://www.w3.org/2005/Atom}"

# The lead may set this to run something extra when the owner approves a breaking-news reel.
on_make: Callable[[dict], None] | None = None


def _cfg() -> dict:
    return ((settings() or {}).get("miura") or {}).get("radar") or {}


def ensure_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS radar_items (
            id           TEXT PRIMARY KEY,   -- sha1 of the normalised url (or title)
            source       TEXT,
            title        TEXT,
            url          TEXT,
            published_at TEXT,
            score        INTEGER,
            angle        TEXT,
            queued       INTEGER DEFAULT 0,
            seen_at      TEXT
        )""")


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _key(url: str, title: str) -> str:
    norm = re.sub(r"^https?://(www\.)?", "", (url or "").strip().lower()).split("#")[0].rstrip("/")
    return hashlib.sha1((norm or title.strip().lower()).encode()).hexdigest()


def _get(url: str, **kw) -> requests.Response | None:
    try:
        r = requests.get(url, timeout=20, headers=UA, **kw)
        return r if r.status_code == 200 else None
    except requests.RequestException as e:
        log.info("radar fetch %s failed: %s", url.split("?")[0], type(e).__name__)
        return None


def _item(source: str, title: str, url: str, when: datetime | None, extra: str = "") -> dict:
    when = when or _now()
    if when.tzinfo is None:
        when = when.replace(tzinfo=timezone.utc)
    return {"source": source, "title": " ".join((title or "").split())[:200], "url": (url or "").strip(),
            "published_at": when.astimezone(timezone.utc).isoformat(timespec="seconds"), "extra": extra}


# ----------------------------------------------------------------------------- sources

def hacker_news() -> list[dict]:
    r = _get(HN_API, params={"tags": "front_page", "hitsPerPage": 60})
    out = []
    for h in (r.json().get("hits", []) if r else []):
        title = h.get("title") or ""
        if not AI_WORDS.search(title):
            continue
        url = h.get("url") or f"https://news.ycombinator.com/item?id={h.get('objectID')}"
        when = datetime.fromtimestamp(int(h.get("created_at_i") or 0), timezone.utc) if h.get("created_at_i") else None
        out.append(_item("hn", title, url, when, f"{h.get('points', 0)} points"))
    return out


def github_new() -> list[dict]:
    since = (_now() - timedelta(days=2)).date().isoformat()
    q = f"agent OR llm OR mcp in:name,description,topics created:>{since} stars:>=30"
    r = _get(GH_SEARCH, params={"q": q, "sort": "stars", "order": "desc", "per_page": 10})
    out = []
    for repo in (r.json().get("items", []) if r else []):
        when = datetime.fromisoformat(repo["created_at"].replace("Z", "+00:00")) if repo.get("created_at") else None
        title = f"{repo.get('full_name')}: {repo.get('description') or ''}".strip(": ")
        out.append(_item("github", title, repo.get("html_url", ""), when, f"{repo.get('stargazers_count', 0)} stars"))
    return out


def _parse_date(text: str | None) -> datetime | None:
    if not text:
        return None
    text = text.strip()
    try:
        return parsedate_to_datetime(text)
    except (TypeError, ValueError):
        pass
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None


def parse_feed(xml_text: str, source: str, limit: int = 10) -> list[dict]:
    """RSS 2.0 or Atom -> items."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return []
    out = []
    for it in root.iter("item"):
        out.append(_item(source, it.findtext("title") or "", it.findtext("link") or "",
                         _parse_date(it.findtext("pubDate") or it.findtext("{http://purl.org/dc/elements/1.1/}date"))))
    for it in root.iter(f"{ATOM}entry"):
        link = next((l.get("href") for l in it.findall(f"{ATOM}link") if l.get("rel") in (None, "alternate")), "")
        out.append(_item(source, it.findtext(f"{ATOM}title") or "", link or "",
                         _parse_date(it.findtext(f"{ATOM}published") or it.findtext(f"{ATOM}updated"))))
    out.sort(key=lambda x: x["published_at"], reverse=True)
    return out[:limit]


def feeds() -> list[dict]:
    out = []
    for name, url in (_cfg().get("feeds") or FEEDS).items():
        r = _get(url)
        if r is not None:
            out += parse_feed(r.text, name)
    return out


def grounded_fallback() -> list[dict]:
    """Gemini + Google Search: today's biggest AI agent / workflow news, when the free feeds return little."""
    try:
        text = llm.grounded(
            "List the 8 most important news stories from the last 36 hours about AI agents, AI workflows/automation "
            "tools, or major AI model launches relevant to creators and small businesses. Reply with JSON only: "
            '[{"title": "...", "url": "source url", "published": "ISO date"}]')
        data = llm.extract_json(text)
    except Exception as e:  # noqa: BLE001
        log.info("grounded radar fallback failed: %s", e)
        return []
    return [_item("grounded", d.get("title", ""), d.get("url", ""), _parse_date(d.get("published")))
            for d in (data if isinstance(data, list) else []) if isinstance(d, dict) and d.get("title")]


# ----------------------------------------------------------------------------- scan

SCORE_PROMPT = """You pick news for "Let Agents Work", a faceless Instagram/YouTube account about AI agents and
workflows for creators, freelancers and small-business owners (mostly non-coders).
Score each story 1-10 for: would a same-day 45-second reel about it get views from that audience AND be useful
to them (a new agent/tool they can use, a big launch that changes their workflows)? 9-10 = huge, actionable launch;
5-7 = interesting but niche; 1-3 = research/finance/drama/irrelevant.

Stories:
{stories}

Return JSON: {{"scores": [{{"i": <index>, "score": <1-10>, "angle": "one-line reel angle"}}]}}"""


def reach_sources() -> list[dict]:
    """Extra eyes from Agent Reach (web + YouTube search), only when it's installed on this machine."""
    from .. import reach

    if not reach.available():
        return []
    out = []
    for channel, q in (("web", "AI agents news today"), ("youtube", "AI agents news this week")):
        for it in reach.search(q, channel=channel, limit=8):
            title, url = reach.title_url(it)
            if title and url:
                out.append(_item(f"reach:{channel}", title, url, None, "date unknown: check it is new"))
    return out


def collect() -> list[dict]:
    items = hacker_news() + github_new() + feeds() + reach_sources()
    if len(items) < int(_cfg().get("min_items_before_fallback", 5)):
        items += grounded_fallback()
    return [i for i in items if i["title"]]


def _age_h(item: dict) -> float:
    return (_now() - datetime.fromisoformat(item["published_at"])).total_seconds() / 3600


def scan() -> list[dict]:
    """Fetch, dedup, score new stories (one LLM call) and queue breaking ones. Returns the new scored items."""
    cfg = _cfg()
    max_age = float(cfg.get("max_age_hours", 36))
    min_score = int(cfg.get("min_score", 8))
    with db.connect() as conn:
        ensure_tables(conn)
        fresh, seen = [], set()
        for it in collect():
            k = _key(it["url"], it["title"])
            if k in seen or _age_h(it) > 72:
                continue
            seen.add(k)
            if conn.execute("SELECT 1 FROM radar_items WHERE id=?", (k,)).fetchone():
                continue
            it["id"] = k
            fresh.append(it)
    fresh = sorted(fresh, key=_age_h)[: int(cfg.get("max_items", 30))]
    if not fresh:
        return []
    stories = "\n".join(f"{i}. [{it['source']}] {it['title']} ({it['extra'] or 'news'}, {_age_h(it):.0f}h old)"
                        for i, it in enumerate(fresh))
    try:
        res = llm.ask_json(SCORE_PROMPT.format(stories=stories), tier="fast", max_tokens=3000)
        scores = {int(s["i"]): s for s in (res.get("scores") if isinstance(res, dict) else res) or []
                  if isinstance(s, dict) and str(s.get("i", "")).isdigit()}
    except Exception as e:  # noqa: BLE001 - store unscored so we don't re-fetch forever; try again tomorrow
        log.warning("radar scoring failed: %s", e)
        scores = {}
    for i, it in enumerate(fresh):
        s = scores.get(i) or {}
        it["score"] = max(0, min(10, int(s.get("score") or 0)))
        it["angle"] = str(s.get("angle") or "")[:200]
    queued = 0
    limit = int(cfg.get("max_alerts_per_day", 2))
    with db.connect() as conn:
        for it in sorted(fresh, key=lambda x: -x["score"]):
            hot = it["score"] >= min_score and _age_h(it) < max_age and queued < limit
            if hot:
                ledger.queue_approval(
                    "miura", "radar.make_reel", f"Breaking: {it['title'][:120]} — make a same-day reel?",
                    f"{it['url']}\nSource: {it['source']} · {_age_h(it):.0f}h old · score {it['score']}/10\n"
                    f"Angle: {it['angle']}", {k: it[k] for k in ("id", "title", "url", "source", "angle")})
                queued += 1
            it["queued"] = int(hot)
            conn.execute("INSERT OR IGNORE INTO radar_items (id, source, title, url, published_at, score, angle, queued,"
                         " seen_at) VALUES (?,?,?,?,?,?,?,?,?)",
                         (it["id"], it["source"], it["title"], it["url"], it["published_at"], it["score"], it["angle"],
                          it["queued"], db.now()))
        db.kv_set(conn, "radar_last_scan", db.now())
    return fresh


@ledger.register_action("radar.make_reel")
def make_reel(payload: dict) -> None:
    """Owner said yes: hand the topic to Diablo's next run (kv radar_topic + radar_make_now=1)."""
    topic = {"headline": payload.get("title"), "url": payload.get("url"), "angle": payload.get("angle"),
             "source": payload.get("source")}
    with db.connect() as conn:
        db.kv_set(conn, "radar_topic", json.dumps(topic, ensure_ascii=False))
        db.kv_set(conn, "radar_make_now", "1")
    if on_make:
        on_make(topic)


def rows(limit: int = 60) -> list[list]:
    with db.connect() as conn:
        ensure_tables(conn)
        return [[(r["seen_at"] or "")[:16], r["source"], r["title"], r["score"], "yes" if r["queued"] else "",
                 r["url"]] for r in conn.execute("SELECT * FROM radar_items ORDER BY seen_at DESC, score DESC LIMIT ?",
                                                 (limit,))]
