import copy
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import config, db as dbmod
from diablo.money import carrera, ledger
from diablo.publish import guides


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    s = copy.deepcopy(config.settings())
    s["carrera"] = {"min_followers_to_pitch": 3000, "pitches_per_week": 2, "subid_param": {"make": "subid"}}
    s["guides"] = {"provider": "pages", "pages_repo": "letagentswork/guides"}
    monkeypatch.setattr(carrera, "settings", lambda: s)
    monkeypatch.setattr(guides, "_cfg", lambda: s["guides"])
    monkeypatch.setattr(guides, "provider", lambda: "pages")
    from diablo import meta
    monkeypatch.setattr(meta, "diagnose", lambda: {})  # never touch the Graph API
    puts = {}
    monkeypatch.setattr(guides, "_gh_put", lambda path, content, msg: puts.__setitem__(path, content) or True)
    sent = []
    monkeypatch.setattr(carrera, "_send_email", lambda to, subj, body: sent.append((to, subj, body)))
    calls = []

    def fake_json(prompt, **kw):
        calls.append(prompt)
        if "sponsorship pitch" in prompt:
            return {"subject": "Reel idea", "body": "Hi, honest numbers inside."}
        if "Write a sponsored post" in prompt:
            return {"text": "Brand turns support emails into tickets.", "cta_label": "Try Brand"}
        if "experiment" in prompt:
            return {"idea": "Sell n8n template", "plan": "1. 2. 3.", "metric": "sales", "target": "3 sales"}
        return [{"company": "ElevenLabs", "site": "https://elevenlabs.io", "contact_email": "partners@elevenlabs.io",
                 "evidence": "sponsors AI creators", "fit": 9},
                {"company": "Guessy", "site": "https://x.io", "contact_email": "not-an-email", "fit": 4}]

    monkeypatch.setattr(carrera.llm, "ask_json", fake_json)
    monkeypatch.setattr(carrera.llm, "grounded", lambda p, **kw: "ElevenLabs sponsors creators.")
    return {"puts": puts, "sent": sent, "calls": calls}


def _reel(conn, rid=1, views=2000, caption="Built with Make.com and ElevenLabs", status="posted"):
    script = {"title": f"Agent {rid}", "hook": "Make your inbox empty", "caption": caption,
              "scenes": [{"narration": "Open n8n and connect it."}]}
    conn.execute("INSERT INTO reels (id, keyword, status, script_json, insights_json) VALUES (?,?,?,?,?)",
                 (rid, "AGENT", status, json.dumps(script),
                  json.dumps({"views": views, "reach": views * 0.8, "saved": 30, "shares": 5,
                              "permalink": f"https://www.instagram.com/reel/{rid}/"})))


def _followers(conn, n):
    conn.execute("CREATE TABLE IF NOT EXISTS follower_history (date TEXT PRIMARY KEY, instagram INTEGER, "
                 "youtube INTEGER, posts INTEGER, fetched_at TEXT)")
    conn.execute("INSERT INTO follower_history (date, instagram) VALUES ('2026-11-30', ?)", (n,))


def test_seed_and_affiliate_links(env):
    names = {a["tool"] for a in carrera.affiliates()}
    assert {"Make", "n8n", "ElevenLabs", "beehiiv"} <= names
    assert carrera.affiliate_link("make") is None  # not joined yet
    assert carrera.command("aff", "make https://www.make.com/en/register?pc=abc").startswith("Make: affiliate link saved")
    assert carrera.affiliate_link("Make.com") == "https://www.make.com/en/register?pc=abc"
    assert "https://" in carrera.command("aff", "n8n http://bad")
    assert "✅ Make" in carrera.command("aff", "")
    assert "Bolt" not in carrera.command("aff", "")  # no program: hidden
    carrera.command("aff", "elevenlabs https://try.elevenlabs.io/x")
    with dbmod.connect() as conn:
        _reel(conn)
    links = carrera.links_for_reel(1)
    tools = {l["tool"]: l for l in links}
    assert set(tools) == {"Make", "ElevenLabs"}  # n8n mentioned but not joined
    assert tools["Make"]["url"].endswith("&subid=reel_1")
    assert tools["Make"]["disclosure"] == carrera.DISCLOSURE


def test_ambiguous_names():
    assert not carrera._mentions("Make your agent do it.", ["Make"])
    assert carrera._mentions("I built it in Make with two modules.", ["Make"])
    assert not carrera._mentions("we make things", ["Make"])
    assert carrera._mentions("try n8n today", ["n8n"])


def test_earn_records_commission(env):
    assert "Recorded 23.5 USD" in carrera.command("earn", "make 23.5 USD")
    carrera.command("earn", "make 10")
    with dbmod.connect() as conn:
        rows = conn.execute("SELECT * FROM revenue WHERE source='affiliate:make'").fetchall()
    assert len(rows) == 2 and rows[0]["kind"] == "commission"


def test_media_kit_first_needs_approval(env):
    with dbmod.connect() as conn:
        for i in range(1, 5):
            _reel(conn, i, views=1000 * i)
        _followers(conn, 1200)
    assert carrera.publish_media_kit() is None
    assert carrera.publish_media_kit() is None  # not queued twice
    pend = ledger.pending_approvals()
    assert len(pend) == 1 and pend[0]["action"] == "carrera.publish_media_kit"
    assert ledger.decide(pend[0]["id"], True) == "done"
    page = env["puts"]["media-kit/index.html"]
    assert "1,200" in page and "2,500" in page and "letagentswork@gmail.com" in page
    assert "https://www.instagram.com/reel/4/" in page and "from $" in page
    assert carrera.publish_media_kit() == "https://letagentswork.github.io/guides/media-kit/"  # weekly refresh, no approval
    assert len(ledger.pending_approvals()) == 0


def test_rates_formula(env):
    r = carrera.rates(0)
    assert all(lo == 50 for lo, _ in r.values())
    lo, hi = carrera.rates(20000)["Dedicated reel"]
    assert (lo, hi) == (200, 500)


def test_prospects_pitch_gate_and_send(env):
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO competitor_posts (media_id, username, caption, views) VALUES "
                     "('m1','rival','#ad Thanks @elevenlabsio for sponsoring', 10)")
        _reel(conn)
    assert carrera.build_prospects() == 2
    assert "elevenlabsio" in env["calls"][0] and "#ad Thanks" in env["calls"][0]
    with dbmod.connect() as conn:
        bad = conn.execute("SELECT contact_email FROM prospects WHERE company='Guessy'").fetchone()[0]
    assert bad == ""  # invalid email dropped
    assert carrera.queue_pitches(followers=500) == 0  # below threshold: list only
    assert carrera.queue_pitches(followers=3500) == 1  # Guessy has no email
    assert carrera.queue_pitches(followers=3500) == 0  # already queued
    a = ledger.pending_approvals()[0]
    assert a["title"] == "Pitch ElevenLabs (fit 9/10)" and "partners@elevenlabs.io" in a["detail"]
    assert ledger.decide(a["id"], True) == "done"
    assert env["sent"][0][0] == "partners@elevenlabs.io"
    with dbmod.connect() as conn:
        p = conn.execute("SELECT * FROM prospects WHERE company='ElevenLabs'").fetchone()
        lead = conn.execute("SELECT * FROM leads WHERE agent='carrera'").fetchone()
        assert p["status"] == "pitched" and lead["kind"] == "collab" and lead["stage"] == "contacted"
        old = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat(timespec="seconds")
        conn.execute("UPDATE prospects SET last_contact=? WHERE id=?", (old, p["id"]))
    assert carrera.queue_followups() == 1
    f = ledger.pending_approvals()[0]
    assert f["title"] == "Follow up ElevenLabs"
    ledger.decide(f["id"], True)
    assert carrera.queue_followups() == 0  # only once


def test_deal_and_paid(env):
    msg = carrera.command("deal", "Acme AI 300 usd dedicated reel due 2026-12-20")
    assert msg.startswith("Deal #1 with Acme AI")
    topics = carrera.sponsored_topics()
    assert topics[0]["label"] == "Paid partnership" and topics[0]["due"] == "2026-12-20"
    with dbmod.connect() as conn:
        assert conn.execute("SELECT stage, value FROM leads").fetchone()[:] == ("won", 300.0)
    assert "recorded as sponsorship" in carrera.command("paid", "acme ai")
    carrera.command("paid", "1")  # idempotent
    with dbmod.connect() as conn:
        rows = conn.execute("SELECT * FROM revenue WHERE kind='sponsorship'").fetchall()
    assert len(rows) == 1 and rows[0]["amount"] == 300 and rows[0]["currency"] == "USD"
    assert carrera.sponsored_topics() == []
    assert "Usage" in carrera.command("deal", "nonsense")


def test_experiment_cycle(env):
    aid = carrera.propose_experiment()
    a = ledger.pending_approvals()[0]
    assert a["id"] == aid and a["title"] == "Try: Sell n8n template"
    ledger.decide(aid, True)
    with dbmod.connect() as conn:
        old = (datetime.now(timezone.utc) - timedelta(days=8)).isoformat(timespec="seconds")
        conn.execute("UPDATE experiments SET started_at=?", (old,))
    ledger.record_revenue("ultima", "gumroad", "sale", 9, ref="o1")
    lines = carrera.check_experiments()
    assert lines and "9.00" in lines[0]
    assert carrera.command("exp", "1 2 sales, keep it") == "Experiment #1 closed."


def test_tick_morning_sheet_health(env, monkeypatch):
    monkeypatch.setattr(carrera, "_followers", lambda: 100)
    lines = carrera.tick()
    assert any("prospect" in l for l in lines)
    assert any("pitching starts at 3000" in l for l in lines)
    assert any("media kit queued" in l for l in lines)
    assert carrera.tick() == []  # weekly + daily already done
    assert carrera.morning().startswith("Carrera: ") and "affiliates joined" in carrera.morning()
    tabs = carrera.sheet_tabs()
    assert [t[0] for t in tabs] == ["Collabs", "Affiliates"] and carrera.sheet_tab()[0] == "Collabs"
    assert all(len(r) == len(tabs[1][1]) for r in tabs[1][2])
    assert {h["check"] for h in carrera.health()} >= {"Carrera affiliates", "Carrera media kit site"}


def test_go_page(env):
    carrera.set_affiliate("n8n", "https://n8n.partnerlinks.io/abc")
    urls = carrera.publish_go_pages()
    assert urls == ["https://letagentswork.github.io/guides/go/n8n/"]
    page = env["puts"]["go/n8n/index.html"]
    assert 'http-equiv="refresh"' in page and "sponsored" in page


# ----------------------------------------------------------------------------- community slots

@pytest.fixture
def chans(env, monkeypatch):
    """Agent Lab on Telegram + Discord connected, HTTP captured."""
    from diablo.growth import community, miura
    secrets = {"COMMUNITY_CHAT_ID": "-100", "TELEGRAM_BOT_TOKEN": "b", "DISCORD_WEBHOOK_URL":
               "https://discord.com/api/webhooks/1/x"}
    monkeypatch.setattr(miura, "env", lambda name, required=True: secrets.get(name))
    monkeypatch.setattr(miura, "_cfg", lambda: {"community_url": "https://t.me/agentlab"})
    posts = []

    class R:
        status_code, text, content = 200, "", b"x"

        def __init__(self, body):
            self.body = body

        def json(self):
            return self.body

    def post(url, data=None, json=None, params=None, files=None, timeout=None):
        posts.append({"url": url, "text": (data or {}).get("text") or (json or {}).get("content")})
        return R({"id": "1"} if "discord" in url else {"ok": True, "result": {"message_id": 3}})

    monkeypatch.setattr(community.requests, "post", post)
    with dbmod.connect() as conn:
        community.ensure_tables(conn)
        conn.execute("INSERT INTO audience_stats (date, subscribers, community_members, telegram_members, "
                     "discord_members) VALUES ('2026-11-29', 2000, 1500, 1000, 500)")
    return posts


def test_community_rates(env, chans):
    r = carrera.community_rates()
    assert r["Sponsored post in Agent Lab"] == 30 and r["Newsletter sponsor slot"] == 60
    assert r["Bundle (reel + community + newsletter)"] == round((50 + 30 + 60) * 0.85)
    tiny = carrera.community_rates({"newsletter": 3, "telegram": 5, "discord": 0}, avg_views=0)
    assert tiny["Sponsored post in Agent Lab"] == 10 and tiny["Newsletter sponsor slot"] == 10  # $10 minimum
    page = carrera.media_kit_html()
    assert "Sponsored post in Agent Lab</b> — from $30" in page and "1,500</b> members in Agent Lab" in page
    assert "from $" in carrera.on_message({"kind": "request", "subject": "community rates"})["text"]
    assert "1500 members" in carrera._community_offer() and "from $30" in carrera._community_offer()
    assert carrera._community_offer({"newsletter": 0, "telegram": 0, "discord": 0, "total": 0}) == ""


def test_community_deal_flow(env, chans):
    env["calls"].clear()
    msg = carrera.command("deal", "Brand 50 USD community post due 2026-12-10")
    assert "drafted the Sponsored post" in msg
    with dbmod.connect() as conn:
        d = conn.execute("SELECT * FROM deals").fetchone()
    assert d["kind"] == "community" and d["post_status"] == "queued"
    assert carrera.sponsored_topics() == []  # not a reel for the planner
    [ap] = ledger.pending_approvals()
    assert ap["title"] == "Sponsored post for Brand — $50" and "📢 Sponsored · Brand" in ap["detail"]
    assert len(env["calls"]) == 1  # one LLM call for the draft
    assert ledger.decide(ap["id"], True) == "done"
    assert chans == []  # due 2026-12-10 is in the future: scheduled, not posted yet
    with dbmod.connect() as conn:
        conn.execute("UPDATE deals SET due='2020-01-01'")
    assert carrera.post_due_sponsored() == 1
    assert len(chans) == 2 and all(p["text"].startswith("📢 Sponsored · Brand") for p in chans)
    assert "paid to appear here" in chans[0]["text"]
    with dbmod.connect() as conn:
        d = conn.execute("SELECT * FROM deals").fetchone()
    assert d["status"] == "delivered" and d["post_status"] == "posted"
    assert carrera.post_due_sponsored() == 0  # once
    assert "recorded as sponsorship" in carrera.command("paid", "Brand")
    with dbmod.connect() as conn:
        rev = conn.execute("SELECT kind, amount FROM revenue WHERE source='sponsor:brand'").fetchone()
    assert tuple(rev) == ("sponsorship", 50.0)


def test_newsletter_deal_and_bundle(env, chans):
    from diablo.growth import miura
    assert carrera.deal_kind("dedicated reel") == "reel" and carrera.deal_kind("bundle") == "bundle"
    carrera.record_deal("Acme", 120, "USD", "newsletter sponsor slot")
    ap = ledger.pending_approvals()[0]
    assert ledger.decide(ap["id"], True) == "done"
    assert chans == [] and miura.newsletter_sponsors()[0]["brand"] == "Acme"  # newsletter only
    carrera.record_deal("Zeta", 300, "USD", "reel + community post bundle")
    assert [t["company"] for t in carrera.sponsored_topics()] == ["Zeta"]  # the reel part still goes to the planner


def test_monthly_advertise_post(env, chans, monkeypatch):
    monkeypatch.setattr(carrera, "queue_followups", lambda: 0)
    monkeypatch.setattr(carrera, "check_experiments", lambda: [])
    with dbmod.connect() as conn:
        carrera.ensure_tables(conn)
        dbmod.kv_set(conn, "carrera.weekly", "%d-W%02d" % carrera._now().date().isocalendar()[:2])
    lines = carrera.tick()
    assert "Carrera: 'advertise in our community' post queued" in lines
    [ap] = ledger.pending_approvals()
    assert "advertise" in ap["title"].lower() and "from $30" in ap["detail"] and "Sponsored" in ap["detail"]
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "carrera.daily", "")
    assert not any("advertise" in x for x in carrera.tick())  # once a month
