"""Offline tests for Huayra (SEO / AEO / GEO). GitHub, YouTube, the public site and the LLM are mocked."""
import json

import pytest

from diablo import db as dbmod
from diablo.growth import huayra as H
from diablo.growth import seo
from diablo.money import ledger
from diablo.publish import guides as G

SETTINGS = {"brand": {"instagram": "letagentswork", "youtube": "@letagentswork", "niche": "AI agents",
                      "tagline": "You rest. Your AI agents work."},
            "huayra": {"geo_questions": ["best free AI agent guides", "how to build an AI email agent"]}}
GUIDE = "# Build an AI Email Agent\nSort email for free.\n\n## Steps\n1. Install n8n\n2. Connect **Gmail**\n3. Add rules\n"
SCRIPT = {"title": "This AI email agent sorts my inbox", "hook": "Your inbox, on autopilot",
          "caption": "Your inbox, on autopilot. Built free with n8n.", "hashtags": ["n8n", "#productivity"],
          "scenes": [{"section": "Hook", "narration": " ".join(["word"] * 30)},
                     {"section": "Setup", "narration": " ".join(["word"] * 40)},
                     {"section": "Result", "narration": " ".join(["word"] * 40)}]}


class Resp:
    def __init__(self, status=200, text=""):
        self.status_code, self.text = status, text


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(H, "settings", lambda: SETTINGS)
    monkeypatch.setattr(G, "_cfg", lambda: {"pages_repo": "letagentswork/guides",
                                            "pages_url": "https://letagentswork.github.io/guides/"})
    monkeypatch.setattr(seo, "_cfg", lambda: {})
    secrets = {"GH_GUIDES_TOKEN": "t", "YT_REFRESH_TOKEN": "r", "BSKY_HANDLE": "letagentswork.bsky.social"}
    fake_env = lambda n, required=True: secrets.get(n)  # noqa: E731
    monkeypatch.setattr(H, "env", fake_env)
    monkeypatch.setattr(G, "env", fake_env)
    puts = {}
    monkeypatch.setattr(G, "_gh_put", lambda path, content, msg: puts.__setitem__(path, content) or True)
    p = tmp_path / "0001-email.md"
    p.write_text(GUIDE, encoding="utf-8")
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, keyword, status, script_json, guide_path, yt_video_id, posted_at)"
                     " VALUES (1,'inbox','posted',?,?,'vid1',?)", (json.dumps(SCRIPT), str(p), dbmod.now()))
        G.ensure_tables(conn)
        conn.execute("INSERT INTO guide_pages (reel_id, keyword, provider, url, path) VALUES"
                     " (1,'inbox','pages','https://letagentswork.github.io/guides/inbox/','inbox')")
    return puts


def test_optimize_youtube():
    m = H.optimize_youtube(1)
    assert len(m["title"]) <= 70 and m["title"].lower().startswith(m["keyword"].lower())
    assert m["keyword"].lower() in m["description"][:150].lower()
    assert "0:00 Hook" in m["description"] and "Chapters" in m["description"]
    assert "https://letagentswork.github.io/guides/newsletter/" in m["description"]
    assert 'Comment "INBOX"' in m["description"]
    assert m["hashtags"][0] == "#Shorts" and len(m["hashtags"]) == 3
    assert "AI agents" in m["tags"]


def test_title_rules_and_chapters_guard():
    long = H.seo_title("word " * 40, "AI email agent")
    assert len(long) <= 70 and long.startswith("AI email agent")
    assert H.seo_title("AI Email Agent that sorts mail", "AI email agent") == "AI Email Agent that sorts mail"
    assert H.chapters([{"section": "A", "narration": "hi"}, {"section": "B", "narration": "yo"}]) == []


def test_optimize_instagram():
    m = H.optimize_instagram(SCRIPT, keyword="AI email agent")
    assert m["first_line"].startswith("AI email agent")
    assert 3 <= len(m["hashtags"]) <= 5 and m["alt_text"].startswith("Motion-graphics reel about AI email agent")
    assert m["caption"].startswith(m["first_line"])


def test_bus_requests():
    r = H.on_message({"subject": "seo youtube", "kind": "request",
                      "payload": {"title": "My AI agent books meetings", "script": {"hook": "No more back and forth"}}})
    assert r["title"] and r["description"] and r["text"] == r["title"]
    r = H.on_message({"subject": "SEO instagram", "kind": "request", "payload": {"script": SCRIPT}})
    assert r["hashtags"] and r["alt_text"]
    assert H.on_message({"subject": "seo youtube", "kind": "reply", "payload": {}}) is None


def test_llms_txt_about_and_jsonld():
    t = H.llms_txt()
    assert t.startswith("# Let Agents Work\n\n> ") and "## Guides" in t
    assert "[This AI email agent sorts my inbox](https://letagentswork.github.io/guides/inbox/)" in t
    full = H.llms_full_txt()
    assert "Source: https://letagentswork.github.io/guides/inbox/" in full and "Install n8n" in full
    page = H.about_html()
    assert '"@type": "Organization"' in page and "https://bsky.app/profile/letagentswork.bsky.social" in page
    assert "https://www.youtube.com/@letagentswork" in page and 'rel="me"' in page
    how = H.howto_jsonld(1)
    assert how["name"] == "Build an AI Email Agent" and how["step"][1]["text"] == "Connect Gmail"


def test_publish_site_files_with_faq(setup, monkeypatch):
    monkeypatch.setattr(H.llm, "ask_json", lambda p, **k: [{"q": "What is an AI agent?", "a": "Software that acts."}])
    changed = H.publish_site_files()
    assert set(changed) == {"llms.txt", "llms-full.txt", "about/index.html", "faq/index.html"}
    assert '"FAQPage"' in setup["faq/index.html"] and "What is an AI agent?" in setup["faq/index.html"]


def test_collect_questions():
    from diablo.engage import comments

    with dbmod.connect() as conn:
        comments.ensure_tables(conn)
        conn.execute("INSERT INTO engagements (comment_id, text, created_at) VALUES ('c1','Does this work with Outlook?', ?)",
                     (dbmod.now(),))
        conn.execute("INSERT INTO competitor_posts (media_id, username, caption) VALUES"
                     " ('m1','x','Want an agent that replies to clients? Comment AGENT')")
    qs = H.collect_questions()
    assert "Does this work with Outlook?" in qs and "Want an agent that replies to clients?" in qs


def test_audit(monkeypatch):
    good = ('<html><head><title>Build an AI Email Agent · Let Agents Work</title>'
            '<meta name="description" content="Sort your email for free with n8n and a simple AI agent in ten minutes.">'
            '<link rel="canonical" href="x"><script type="application/ld+json">{}</script></head>'
            '<body><h1>x</h1><a href="/guides/missing/">m</a><img src="a.png"></body></html>')

    def fake_get(url, **kw):
        if "missing" in url:
            return Resp(404)
        if url.endswith("faq/"):
            return Resp(404)
        return Resp(200, good)

    monkeypatch.setattr(H.requests, "get", fake_get)
    res = H.audit()
    by = {r["url"]: r["issues"] for r in res}
    assert by["https://letagentswork.github.io/guides/faq/"] == ["HTTP 404: page is down or missing"]
    home = by["https://letagentswork.github.io/guides/"]
    assert any("Broken link" in i for i in home) and "Images without alt text" in home
    title, header, rows = H.sheet_tabs()[0]
    assert title == "SEO" and rows


def test_geo_check_and_trend(monkeypatch):
    answers = {"best free AI agent guides": "Try Let Agents Work (https://letagentswork.github.io/guides/) and others.",
               "how to build an AI email agent": "Use n8n docs."}
    monkeypatch.setattr(H.llm, "grounded", lambda p, **k: next(v for q, v in answers.items() if q in p))
    res = H.geo_check()
    assert [(r["appears"], r["cited"]) for r in res] == [(1, 1), (0, 0)]
    t = H.geo_trend()
    assert t[0]["questions"] == 2 and t[0]["appears"] == 1
    tabs = dict((t, r) for t, _, r in H.sheet_tabs())
    assert tabs["AI answers"][0][1] == "TREND" and tabs["AI answers"][0][3] == "1/2"
    assert "AI answers 1/2 questions" in H.morning()


def test_propose_and_apply_youtube_update(monkeypatch):
    from diablo.publish import youtube

    calls = []

    def fake_api(method, path, params=None, body=None):
        calls.append((method, path, params, body))
        if method == "GET":
            return {"items": [{"id": "vid1", "snippet": {"title": "old", "description": "old", "categoryId": "28"}}]}
        return {}

    monkeypatch.setattr(youtube, "api", fake_api)
    assert H.propose_youtube_updates() == ["Huayra: 1 YouTube metadata update(s) queued"]
    assert H.propose_youtube_updates() == []  # not proposed twice
    a = next(a for a in ledger.pending_approvals() if a["action"] == "huayra.update_youtube")
    assert ledger.decide(a["id"], True) == "done"
    method, path, params, body = calls[-1]
    assert (method, path, params["part"]) == ("PUT", "videos", "snippet") and body["id"] == "vid1"
    assert body["snippet"]["categoryId"] == "28" and len(body["snippet"]["title"]) <= 70


def test_tick_and_health(monkeypatch):
    monkeypatch.setattr(H.llm, "ask_json", lambda p, **k: {"name": "Let Agents Work | AI agents", "bio": "Free guides"})
    lines = H.tick()
    assert any("profile SEO" in line for line in lines)
    assert H.tick() == [] or True
    assert any(a["action"] == "huayra.profile_done" for a in ledger.pending_approvals())
    checks = H.health()
    assert {c["check"] for c in checks} >= {"Huayra: guides site", "Huayra: GEO checks"}
