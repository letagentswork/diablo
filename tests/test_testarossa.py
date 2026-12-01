"""Offline tests for Testarossa (Offdefault growth agent) and the shared Gmail sender. All HTTP mocked."""
import base64
import email
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo.money import gmail, ledger
from diablo.money import testarossa as T
from diablo.publish import guides as G

CFG: dict = {}
ENV: dict = {}


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body = status, body or {}
        self.text = json.dumps(self._body)
        self.content = self.text.encode()

    def json(self):
        return self._body


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    CFG.clear()
    ENV.clear()
    monkeypatch.setattr(T, "settings", lambda: {"testarossa": CFG})
    monkeypatch.setattr(T, "env", lambda name, required=True: ENV.get(name))
    monkeypatch.setattr(G, "_cfg", lambda: {"pages_repo": "letagentswork/guides"})
    monkeypatch.setattr(G, "env", lambda name, required=True: "tok")
    puts = []
    monkeypatch.setattr(G, "_gh_put", lambda path, content, msg: puts.append((path, content)) or True)
    return puts


def full_cfg():
    CFG.update(pricing_url="https://offdefault.com/pricing?ref=x", booking_url="https://cal.com/offdefault",
               audit_form_url="https://docs.google.com/forms/d/e/abc/viewform", audit_sheet_id="SHEET",
               price_range="$800-$5k", case_studies=[
                   {"title": "Clinic inbox agent", "problem": "200 emails/day", "agent": "triage agent", "result": "3h saved daily"},
                   {"title": "Shop returns bot", "problem": "slow refunds", "agent": "returns agent", "result": "same-day"}])
    ENV.update(GOOGLE_SA_JSON="{}", YT_REFRESH_TOKEN="r")


def test_links_empty_and_filled():
    assert T.dm_button(5) is None and T.bio_link() is None and T.guide_footer_html() == ""
    full_cfg()
    b = T.dm_button(5)
    assert b["label"] == "Done-for-your-business"
    assert b["url"] == "https://offdefault.com/pricing?ref=x&utm_source=instagram&utm_medium=dm&utm_campaign=reel_5"
    assert "utm_medium=bio" in T.bio_link()
    f = T.guide_footer_html(7)
    assert "Built by Offdefault" in f and "want this agent" in f.lower() and "utm_campaign=guide_7" in f and "#3DFFB3" in f


def test_pages_queue_then_publish_and_refresh(setup):
    full_cfg()
    assert T.publish_service_page() == "queued"
    assert T.publish_service_page() == "pending"  # no duplicate approval
    [ap] = ledger.pending_approvals()
    assert ap["action"] == "testarossa.publish_service_page"
    assert ledger.decide(ap["id"], True) == "done"
    path, page = setup[-1]
    assert path == "ai-content-team/index.html" and "AI content team" in page and "utm_medium=service_page" in page
    assert T.publish_service_page() == "live"
    T._kv_set("page.service.at", (datetime.now(timezone.utc) - timedelta(days=8)).isoformat())
    assert T.publish_service_page() == "refreshed"  # numbers only, no approval
    CFG["price_range"] = "$1k-$9k"
    assert T.publish_service_page() == "queued"  # copy changed -> approval again
    assert T.publish_audit_page() == "queued"
    aid = [a for a in ledger.pending_approvals() if a["action"] == "testarossa.publish_audit_page"][0]["id"]
    ledger.decide(aid, True)
    path, page = setup[-1]
    assert path == "audit/index.html" and "viewform?embedded=true" in page and "<iframe" in page


def test_pages_wait_without_pages_site(monkeypatch):
    monkeypatch.setattr(G, "_cfg", lambda: {})
    assert T.publish_service_page() == "waiting"


def test_service_page_stats():
    with dbmod.connect() as c:
        c.execute("CREATE TABLE follower_history (date TEXT PRIMARY KEY, instagram INTEGER, youtube INTEGER, posts INTEGER, fetched_at TEXT)")
        c.execute("INSERT INTO follower_history VALUES ('2026-11-29', 1234, NULL, 10, '')")
    assert "1,234" in T.service_page_html(T._stats())


VALUES = [["Timestamp", "Your name", "Email", "Business / company name", "Team size",
           "What eats your team's time?", "Tools you use today", "Budget range"],
          ["11/29/2026 10:00:00", "Asha Rao", "asha@clinic.in", "Rao Clinic", "6-20", "Patient emails", "Gmail", "$2k-5k"],
          ["11/29/2026 11:00:00", "Bad", "not-an-email", "X", "", "", "", ""]]


def test_parse_responses():
    [r] = T.parse_responses(VALUES)
    assert r == {"timestamp": "11/29/2026 10:00:00", "name": "Asha Rao", "email": "asha@clinic.in", "business": "Rao Clinic",
                 "team_size": "6-20", "pain": "Patient emails", "tools": "Gmail", "budget": "$2k-5k"}


def test_poll_score_approve_send_followup(monkeypatch):
    full_cfg()
    from diablo.publish import sheets, youtube
    monkeypatch.setattr(sheets, "access_token", lambda: "sa")
    monkeypatch.setattr(youtube, "google_access_token", lambda: "yt")
    calls = []
    monkeypatch.setattr(T.requests, "get", lambda url, **kw: calls.append(url) or Resp(200, {"values": VALUES}))
    asks = []
    monkeypatch.setattr(T.llm, "ask_json", lambda p, **kw: asks.append(p) or {
        "score": 8, "agent": "Inbox triage agent", "price_range": "$1.5k-3k", "why": "clear pain",
        "subject": "Your AI agent audit", "body": "Hi Asha, ..."})
    lines = T.poll_audits()
    assert len(asks) == 1 and "SHEET/values/A1%3AZ" in calls[0] and "reply queued" in lines[0]
    assert T.poll_audits() == [] and len(asks) == 1  # idempotent
    [ap] = ledger.pending_approvals()
    assert ap["title"] == "Reply to Asha Rao (Rao Clinic) — score 8/10"
    p = json.loads(ap["payload"])
    assert p["to"] == "asha@clinic.in" and p["lead_id"]
    sent = []
    monkeypatch.setattr(gmail.requests, "post", lambda url, **kw: sent.append((url, kw)) or Resp(200, {"id": "m1", "threadId": "t1"}))
    assert ledger.decide(ap["id"], True) == "done"
    assert sent[0][0] == gmail.SEND_URL and sent[0][1]["headers"]["Authorization"] == "Bearer yt"
    msg = email.message_from_bytes(base64.urlsafe_b64decode(sent[0][1]["json"]["raw"]))
    assert msg["To"] == "asha@clinic.in" and msg["Subject"] == "Your AI agent audit"
    [lead] = T.open_leads()
    assert lead["stage"] == "contacted" and lead["score"] == 8
    assert T.followups() == []  # too soon
    old = (datetime.now(timezone.utc) - timedelta(days=5)).isoformat()
    with dbmod.connect() as c:
        c.execute("UPDATE leads SET updated_at=? WHERE id=?", (old, lead["id"]))
    assert len(T.followups()) == 1 and T.followups() == []  # only once
    nudge = ledger.pending_approvals()[-1]
    assert nudge["action"] == "testarossa.send_reply" and "cal.com" in json.loads(nudge["payload"])["body"]
    ledger.decide(nudge["id"], True)
    assert sent[-1][1]["json"]["threadId"] == "t1"
    tab, head, rows = T.sheet_tab()
    assert tab == "Offdefault leads" and rows[0][7] == "Inbox triage agent" and len(head) == len(rows[0])
    assert "1 new lead" in T.morning()


def test_gmail_scope_error_marks_health(monkeypatch):
    full_cfg()
    from diablo.publish import youtube
    monkeypatch.setattr(youtube, "google_access_token", lambda: "yt")
    monkeypatch.setattr(gmail.requests, "post", lambda url, **kw: Resp(403, {"error": {"message": "Request had insufficient authentication scopes."}}))
    aid = ledger.queue_approval("testarossa", "testarossa.send_reply", "x", payload={"to": "a@b.co", "subject": "s", "body": "b"})
    assert ledger.decide(aid, True) == "failed"
    g = {h["check"]: h["status"] for h in T.health()}
    assert g["testarossa.gmail"] == "red"


def test_gmail_build_raw_rejects_bad_input():
    with pytest.raises(ValueError):
        gmail.build_raw("a@b.co\nBcc: x@y.z", "s", "b")
    raw = gmail.build_raw("a@b.co", "Hi\r\nBcc: evil@x.com", "body")
    msg = email.message_from_bytes(base64.urlsafe_b64decode(raw))
    assert msg["Bcc"] is None and msg["Subject"].startswith("Hi")


def test_command_and_set_stage():
    assert T.command("lead", "") == "No open Offdefault leads."
    lid = ledger.upsert_lead("testarossa", "offdefault", "r1", name="Asha", company="Rao Clinic", score=7)
    assert f"#{lid} Asha" in T.command("lead", "")
    assert "-> call" in T.command("lead", f"{lid} call")
    assert "Unknown stage" in T.command("lead", f"{lid} maybe")
    assert "No Offdefault lead" in T.command("lead", "999 call")
    assert "$1,500" in T.command("/lead", f"{lid} won 1500")
    with dbmod.connect() as c:
        assert c.execute("SELECT amount FROM revenue WHERE ref=?", (f"lead-{lid}",)).fetchone()[0] == 1500
    assert T.command("lead", "") == "No open Offdefault leads."
    assert "Usage" in T.command("lead", "abc")


def test_topics_gate():
    full_cfg()
    t1 = T.next_case_study_topic()
    assert t1.startswith("Built by Offdefault: Clinic inbox agent")
    assert T.next_case_study_topic() is None  # 14-day gate
    T._kv_set("case_topic_at", (datetime.now(timezone.utc) - timedelta(days=15)).isoformat())
    assert "Shop returns bot" in T.next_case_study_topic()
    T._kv_set("case_topic_at", "")
    assert T.next_case_study_topic() is None  # all used
    assert "15 AI agents" in T.diablo_service_topic() and T.diablo_service_topic() is None


def test_tick_morning_health_empty():
    lines = T.tick()
    assert "Testarossa: waiting for pricing_url (checklist)" in lines
    assert T.tick() == []  # once a day
    assert "waiting for pricing_url" in T.morning()
    h = {x["check"]: x["status"] for x in T.health()}
    assert h["testarossa.pricing_url"] == "amber" and all(x["fix"] for x in T.health() if x["status"] != "green")
    assert T.sheet_tab()[2] == []


def test_scenario_topics_rotate_industries(tmp_path, monkeypatch):
    from diablo import db as dbmod
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "s.db")
    monkeypatch.setattr(T, "_cfg", lambda: {"case_studies": [], "industries": ["Dentists", "Plumbers"],
                                           "scenario_every_days": 0, "website": "https://www.offdefault.in"})
    a, b = T.next_case_study_topic(), T.next_case_study_topic()
    assert "Dentists" in a and "Plumbers" in b and "Do NOT invent" in a and "offdefault.in" in a
