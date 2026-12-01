"""Offline tests for Miura (newsletter, SEO blog, news radar, community). All HTTP and LLM calls mocked."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo.growth import miura, radar, seo
from diablo.money import ledger
from diablo.publish import guides as G

CFG = {"kit_form_id": "12345", "community_url": "https://t.me/+lab", "shop_url": "https://shop.example/kit",
       "audit_url": "https://audit.example", "gsc_meta_tag": '<meta name="google-site-verification" content="abc123" />',
       "gsc_html_file": "google0a1b2c.html", "radar": {"feeds": {"openai": "https://openai.com/news/rss.xml"}}}
GUIDE = "# Build an Inbox Agent\nSort email for free with n8n.\n\n## Steps\n1. Install n8n\n2. Connect Gmail\n"


class Resp:
    def __init__(self, status=200, body=None, text=""):
        self.status_code, self._body, self.text = status, body if body is not None else {}, text
        self.content = b"x"

    def json(self):
        return self._body


@pytest.fixture(autouse=True)
def env_setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(G, "GUIDES_DIR", tmp_path / "guides")
    (tmp_path / "guides").mkdir()
    monkeypatch.setattr(G, "_cfg", lambda: {"pages_repo": "letagentswork/guides",
                                            "pages_url": "https://letagentswork.github.io/guides/"})
    for mod in (miura, seo):
        monkeypatch.setattr(mod, "_cfg", lambda: CFG)
    monkeypatch.setattr(radar, "_cfg", lambda: CFG["radar"])
    secrets = {"GH_GUIDES_TOKEN": "t", "KIT_API_KEY": "k", "COMMUNITY_CHAT_ID": "-100", "TELEGRAM_BOT_TOKEN": "b"}
    fake_env = lambda name, required=True: secrets.get(name)  # noqa: E731
    for mod in (G, miura):
        monkeypatch.setattr(mod, "env", fake_env)
    puts = {}
    monkeypatch.setattr(G, "_gh_put", lambda path, content, msg: puts.__setitem__(path, content) or True)
    return puts


def add_reel(tmp_path, rid=1, posted=True):
    p = tmp_path / "guides" / f"{rid:04d}-inbox.md"
    p.write_text(GUIDE, encoding="utf-8")
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, keyword, status, script_json, guide_path, posted_at) VALUES (?,?,?,?,?,?)",
                     (rid, "inbox", "posted" if posted else "approved",
                      json.dumps({"title": f"AI sorts my inbox {rid}", "hook": "Your inbox, on autopilot"}),
                      str(p), dbmod.now()))
        G.ensure_tables(conn)
        conn.execute("INSERT INTO guide_pages (reel_id, keyword, provider, url, path, published_at, updated_at)"
                     " VALUES (?,?,?,?,?,?,?)", (rid, "inbox", "pages", f"https://letagentswork.github.io/guides/g{rid}/",
                                                 f"g{rid}", dbmod.now(), dbmod.now()))


ARTICLE = {"title": "Build an AI inbox agent with n8n", "meta_description": "Sort email for free.", "slug": "AI Inbox Agent!",
           "h1": "How to build an AI inbox agent", "intro": "Intro **text**.",
           "sections": [{"h2": "What you need", "body_md": "- n8n\n- Gmail"}],
           "faq": [{"q": "Is n8n free?", "a": "Yes, self-hosted."}], "keywords": ["ai inbox agent"]}


# ----------------------------------------------------------------------------- SEO blog

def test_first_article_queued_then_auto(tmp_path, monkeypatch, env_setup):
    add_reel(tmp_path, 1)
    add_reel(tmp_path, 2)
    calls = []
    monkeypatch.setattr(seo.llm, "ask_json", lambda p, **k: calls.append(p) or json.loads(json.dumps(ARTICLE)))
    assert seo.publish_article(1) is None  # first one waits for the owner
    [ap] = ledger.pending_approvals()
    assert ap["action"] == "miura.publish_article" and "Publish blog article" in ap["title"]
    assert seo.publish_pending() == ["Miura: blog article for reel 2 awaiting approval"]  # held as a draft
    assert len(ledger.pending_approvals()) == 1
    assert "blog/ai-inbox-agent/index.html" not in env_setup
    assert ledger.decide(ap["id"], True) == "done"
    page = env_setup["blog/ai-inbox-agent/index.html"]
    assert '<link rel="canonical" href="https://letagentswork.github.io/guides/blog/ai-inbox-agent/">' in page
    assert '"@type": "FAQPage"' in page and '"@type": "Article"' in page
    assert 'google-site-verification" content="abc123"' in page
    assert "<h2>What you need</h2>" in page and "https://shop.example/kit" in page and "g2/" in page
    assert "https://letagentswork.github.io/guides/blog/ai-inbox-agent/" in env_setup["sitemap.xml"]
    assert "Sitemap: https://letagentswork.github.io/guides/sitemap.xml" in env_setup["robots.txt"]
    assert env_setup["google0a1b2c.html"] == "google-site-verification: google0a1b2c.html"
    assert "Build an AI inbox agent" in env_setup["blog/index.html"]
    # after the first, the next goes live on its own with a unique slug
    url = seo.publish_article(2)
    assert url == "https://letagentswork.github.io/guides/blog/ai-inbox-agent-2/"
    assert seo.live_count() == 2 and len(calls) == 2


def test_blog_disabled_without_pages(monkeypatch):
    monkeypatch.setattr(G, "env", lambda name, required=True: None)
    assert not seo.enabled() and seo.publish_pending() == []


# ----------------------------------------------------------------------------- newsletter

def test_signup_html_and_page(env_setup):
    h = miura.signup_html()
    assert 'action="https://app.kit.com/forms/12345/subscriptions"' in h and 'name="email_address"' in h
    assert miura.publish_subscribe_page() == "https://letagentswork.github.io/guides/newsletter/"
    assert "app.kit.com/forms/12345" in env_setup["newsletter/index.html"]


def test_weekly_draft_and_send(tmp_path, monkeypatch):
    add_reel(tmp_path, 1)
    monkeypatch.setattr(miura, "_product", lambda: {"name": "Agent Kit", "url": "https://shop.example/kit", "price": "$9"})
    monkeypatch.setattr(miura, "_affiliates", lambda: [{"tool": "n8n", "url": "https://n8n.io/?ref=law"}])
    monkeypatch.setattr(miura.llm, "ask_json", lambda p, **k: {
        "subject": "3 agents that run my week", "preview_text": "Inbox on autopilot", "intro": "Hi!",
        "items": [{"i": 0, "headline": "Inbox agent", "blurb": "Sorts email."}],
        "tool_mentions": [{"tool": "n8n", "line": "We built it on n8n."}], "outro": "Bye", "teaser": "New issue out"})
    with dbmod.connect() as conn:
        miura.ensure_tables(conn)
        conn.execute("INSERT INTO audience_stats (date, subscribers) VALUES ('2026-11-29', 42)")
    aid = miura.draft_weekly(force=True)
    ap = ledger.pending_approvals()[0]
    assert ap["id"] == aid and ap["title"] == "Send newsletter: 3 agents that run my week to 42 subscribers"
    payload = json.loads(ap["payload"])
    assert "Disclosure" in payload["html"] and "Agent Kit" in payload["html"] and "g1/" in payload["html"]
    assert miura.draft_weekly() is None  # once a week

    sent = {}

    def fake_request(method, url, headers=None, json=None, params=None, timeout=None):
        sent.update(method=method, url=url, headers=headers, body=json)
        return Resp(201, {"broadcast": {"id": 77}})

    posts = []
    monkeypatch.setattr(miura.requests, "request", fake_request)
    monkeypatch.setattr(miura.requests, "post", lambda url, data=None, timeout=None: posts.append((url, data)) or
                        Resp(200, {"ok": True, "result": {"message_id": 5}}))
    assert ledger.decide(aid, True) == "done"
    assert sent["url"] == "https://api.kit.com/v4/broadcasts" and sent["headers"]["X-Kit-Api-Key"] == "k"
    assert sent["body"]["subject"] == "3 agents that run my week" and sent["body"]["send_at"]
    assert posts and posts[0][1]["chat_id"] == "-100" and "New issue out" in posts[0][1]["text"]
    with dbmod.connect() as conn:
        assert conn.execute("SELECT status, broadcast_id FROM newsletters").fetchone()[:] == ("sent", "77")


def test_sync_and_morning(monkeypatch):
    monkeypatch.setattr(miura.requests, "request", lambda *a, **k: Resp(200, {"pagination": {"total_count": 47}}))
    monkeypatch.setattr(miura.requests, "post", lambda url, data=None, timeout=None: Resp(200, {"ok": True, "result": 18}))
    with dbmod.connect() as conn:
        miura.ensure_tables(conn)
        conn.execute("INSERT INTO audience_stats (date, subscribers) VALUES ('2000-01-01', 42)")
    st = miura.sync_subscribers()
    assert st["subscribers"] == 47 and st["community_members"] == 18
    assert miura.morning() == "Miura: 47 subscribers (+5) · 18 in Agent Lab · 0 blog posts live · Offdefault audience 65"
    assert miura.offdefault_audience() == 65
    titles = [t for t, _, _ in miura.sheet_tabs()]
    assert titles == ["Audience", "Community posts", "Blog", "News radar"]


def test_announce_reel_once(tmp_path, monkeypatch):
    add_reel(tmp_path, 3)
    posts = []
    monkeypatch.setattr(miura.requests, "post", lambda url, data=None, timeout=None: posts.append(data) or
                        Resp(200, {"ok": True, "result": {"message_id": 1}}))
    monkeypatch.setattr(G, "url_for", lambda rid: "https://letagentswork.github.io/guides/g3/")
    assert miura.announce_reel(3) and not miura.announce_reel(3)
    assert len(posts) == 1 and "g3/" in posts[0]["text"]


def test_missing_kit_key_is_harmless(monkeypatch):
    monkeypatch.setattr(miura, "env", lambda name, required=True: None)
    assert miura.newsletter() is None
    assert miura.sync_subscribers()["subscribers"] is None
    assert "email list not connected" in miura.morning()
    assert any(h["status"] == "amber" and "newsletter" in h["check"] for h in miura.health())


# ----------------------------------------------------------------------------- radar

RSS = """<?xml version="1.0"?><rss><channel>
<item><title>Introducing Agent Builder</title><link>https://openai.com/agent-builder</link>
<pubDate>{d}</pubDate></item></channel></rss>"""
ATOM = """<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Gemini agents</title>
<link href="https://deepmind.google/x"/><updated>2026-11-29T10:00:00Z</updated></entry></feed>"""


def test_parse_feed_rss_and_atom():
    rss = radar.parse_feed(RSS.format(d="Sun, 29 Nov 2026 10:00:00 GMT"), "openai")
    assert rss[0]["url"] == "https://openai.com/agent-builder" and rss[0]["published_at"].startswith("2026-11-29T10")
    assert radar.parse_feed(ATOM, "deepmind")[0]["url"] == "https://deepmind.google/x"
    assert radar.parse_feed("not xml", "x") == []


def test_scan_queues_breaking_and_dedups(monkeypatch):
    now = datetime.now(timezone.utc)
    hn = {"hits": [{"title": "Claude ships a new agent SDK", "url": "https://anthropic.com/sdk", "points": 500,
                    "created_at_i": int((now - timedelta(hours=3)).timestamp()), "objectID": "1"},
                   {"title": "Rust 2.0 released", "url": "https://rust.org", "created_at_i": int(now.timestamp())}]}
    gh = {"items": [{"full_name": "a/agentx", "description": "agents", "html_url": "https://github.com/a/agentx",
                     "created_at": (now - timedelta(hours=10)).isoformat().replace("+00:00", "Z"), "stargazers_count": 90}]}
    rss = RSS.format(d=(now - timedelta(hours=50)).strftime("%a, %d %b %Y %H:%M:%S GMT"))

    def fake_get(url, timeout=None, headers=None, params=None):
        return Resp(200, hn) if "algolia" in url else Resp(200, gh) if "github" in url else Resp(200, text=rss)

    monkeypatch.setattr(radar.requests, "get", fake_get)
    monkeypatch.setattr(radar.llm, "grounded", lambda p: (_ for _ in ()).throw(AssertionError("no fallback needed")))
    monkeypatch.setattr(radar, "collect", lambda: radar.hacker_news() + radar.github_new() + radar.feeds())
    asked = []

    def score(prompt, **k):
        asked.append(prompt)
        return {"scores": [{"i": 0, "score": 9, "angle": "Build an agent in 5 min"},
                           {"i": 1, "score": 5}, {"i": 2, "score": 9, "angle": "old"}]}

    monkeypatch.setattr(radar.llm, "ask_json", score)
    items = radar.scan()
    assert len(items) == 3 and "Rust" not in asked[0]
    aps = ledger.pending_approvals()
    assert len(aps) == 1 and aps[0]["action"] == "radar.make_reel"  # the 50h-old 9 is too old to be "breaking"
    assert aps[0]["title"] == "Breaking: Claude ships a new agent SDK — make a same-day reel?"
    assert radar.scan() == [] and len(asked) == 1  # all seen
    assert ledger.decide(aps[0]["id"], True) == "done"
    with dbmod.connect() as conn:
        assert dbmod.kv_get(conn, "radar_make_now") == "1"
        assert json.loads(dbmod.kv_get(conn, "radar_topic"))["url"] == "https://anthropic.com/sdk"


def test_tick_daily_gate(monkeypatch):
    calls = []
    monkeypatch.setattr(miura, "sync_subscribers", lambda: calls.append("sync") or {"subscribers": 1})
    monkeypatch.setattr(miura, "publish_subscribe_page", lambda: "u")
    monkeypatch.setattr(seo, "publish_pending", lambda n: [])
    monkeypatch.setattr(radar, "scan", lambda: calls.append("scan") or [])
    monkeypatch.setattr(miura, "draft_weekly", lambda: None)
    monkeypatch.setattr(miura, "community_plan", lambda: [])
    monkeypatch.setattr(miura, "weekly_growth", lambda: [])
    miura.tick()
    miura.tick()
    assert calls == ["sync", "scan"]


# ----------------------------------------------------------------------------- community plan

def _tg_posts(monkeypatch):
    posts = []
    monkeypatch.setattr(miura.requests, "post", lambda url, data=None, timeout=None: posts.append(data) or
                        Resp(200, {"ok": True, "result": {"message_id": 9}}))
    return posts


def _at(monkeypatch, y, m, d, h_utc):
    monkeypatch.setattr(miura, "_now", lambda: datetime(y, m, d, h_utc, 0, tzinfo=timezone.utc))


def test_monday_tool_of_week_with_disclosed_affiliate(tmp_path, monkeypatch):
    from diablo.money import carrera
    add_reel(tmp_path, 1)
    carrera.set_affiliate("n8n", "https://n8n.io/?ref=law")
    posts = _tg_posts(monkeypatch)
    asked = []
    monkeypatch.setattr(miura.llm, "ask", lambda p, **k: asked.append(p) or "🔧 Tool of the week: n8n\nIt runs workflows.")
    _at(monkeypatch, 2026, 11, 30, 3)  # Monday 08:30 IST: too early
    assert miura.community_plan() == []
    _at(monkeypatch, 2026, 11, 30, 7)  # Monday 12:30 IST
    assert miura.community_plan() == ["Miura: community post 'Tool of the week (Mon)' queued"]
    assert miura.community_plan() == [] and len(asked) == 1  # once a day, one LLM call
    [ap] = ledger.pending_approvals()
    assert "https://n8n.io/?ref=law" in ap["detail"] and "affiliate" in ap["detail"]
    assert ledger.decide(ap["id"], True) == "done"
    assert posts and "n8n.io/?ref=law" in posts[-1]["text"] and "commission" in posts[-1]["text"]
    assert "Try n8n" in posts[-1]["reply_markup"]


def test_offdefault_post_rotates_industries(monkeypatch):
    posts = _tg_posts(monkeypatch)
    monkeypatch.setattr(miura, "settings", lambda: {"testarossa": {
        "industries": ["Dentists", "HVAC companies"], "website": "https://www.offdefault.in",
        "booking_url": "https://cal.example/offdefault"}})
    with dbmod.connect() as conn:
        from diablo.growth import community
        community.ensure_tables(conn)
        dbmod.kv_set(conn, "community.kind_ok.offdefault", "1")  # owner approved this kind before
    prompts = []
    monkeypatch.setattr(miura.llm, "ask", lambda p, **k: prompts.append(p) or "Running a dentist business? This is "
                        "the agent we'd build. It answers calls.")
    _at(monkeypatch, 2026, 12, 3, 7)  # Thursday
    assert miura.community_plan() == ["Miura: community post 'Offdefault: the agent we'd build for your business' posted"]
    assert "Running a dentist business? This is the agent we'd build." in prompts[0] and "never as a past project" in prompts[0]
    markup = json.loads(posts[-1]["reply_markup"])["inline_keyboard"]
    assert "offdefault.in" in markup[0][0]["url"] and "utm_source=community" in markup[0][0]["url"]
    assert markup[1][0]["url"] == "https://cal.example/offdefault"
    monkeypatch.setattr(miura.llm, "ask", lambda p, **k: (_ for _ in ()).throw(RuntimeError("quota")))
    text, _ = miura._offdefault_post()  # next industry, template fallback
    assert text.startswith("Running a HVAC business? This is the agent we'd build.")
    assert miura.industry_noun("Med spas") == "med spa" and miura.industry_noun("Veterinary clinics") == "veterinary clinic"


def test_friday_teaser_and_newsletter_sponsor(tmp_path, monkeypatch):
    add_reel(tmp_path, 1)
    posts = _tg_posts(monkeypatch)
    _at(monkeypatch, 2026, 12, 4, 7)  # Friday
    assert miura.community_plan() == ["Miura: community post 'Newsletter teaser (Fri)' queued"]
    assert "newsletter/" in ledger.pending_approvals()[0]["detail"]
    miura.add_newsletter_sponsor("Acme AI", "📢 Sponsored · Acme AI\n\nAcme builds agents.", "https://acme.example")
    monkeypatch.setattr(miura.llm, "ask_json", lambda p, **k: {"subject": "S", "items": [{"i": 0, "headline": "H"}]})
    miura.draft_weekly(force=True)
    ap = [a for a in ledger.pending_approvals() if a["action"] == "miura.send_newsletter"][0]
    html = json.loads(ap["payload"])["html"]
    assert "<b>Sponsored</b> · Acme AI" in html and "https://acme.example" in html and "Acme AI" in ap["detail"]


def test_signup_html_has_community_links(monkeypatch):
    cfg = {**CFG, "discord_invite": "xyz789"}
    monkeypatch.setattr(miura, "_cfg", lambda: cfg)
    h = miura.signup_html("guide")
    assert "app.kit.com/forms/12345" in h and "https://t.me/+lab" in h and "https://discord.gg/xyz789" in h
    monkeypatch.setattr(miura, "_cfg", lambda: {**cfg, "kit_form_id": ""})
    assert "t.me/+lab" in miura.signup_html() and "<form" not in miura.signup_html()


def test_weekly_growth_bus_and_cta(monkeypatch):
    from diablo import bus
    with dbmod.connect() as conn:
        from diablo.growth import community
        community.ensure_tables(conn)
        conn.execute("INSERT INTO audience_stats (date, subscribers, community_members, telegram_members) "
                     "VALUES ('2026-11-29', 40, 25, 25)")
        bus.ensure_tables(conn)
        conn.execute("INSERT INTO goals (week, agent, goal, metric, target) VALUES (?, 'miura', 'grow', "
                     "'offdefault_audience', 60)", (miura._week(),))
    assert miura.offdefault_audience() == 65
    assert miura.weekly_growth() == ["Miura: Offdefault audience 65 (reported to Testarossa)"]
    to_diablo = bus.inbox("diablo")[0]
    assert "Agent Lab" in to_diablo["subject"] and "t.me/+lab" in to_diablo["payload"]["cta"]
    assert bus.inbox("testarossa")[0]["payload"]["total"] == 65
    assert bus.goals_for("miura", miura._week())[0]["current"] == 65
    assert "t.me/+lab" in miura.reel_cta() and miura.reel_cta() is None  # one reel a week
    assert miura.on_message({"kind": "request", "subject": "audience"})["total"] == 65
