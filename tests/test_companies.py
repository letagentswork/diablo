"""Tempest companies: registry, CEO agents (daily report + tap-to-approve moves), /ceo, /project, drafts."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from diablo import ceo, companies, engineer, llm, strategist, telegram
from diablo import db as dbmod
from diablo.money import ledger


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    sent = []
    monkeypatch.setattr(telegram, "_call", lambda method, data, files=None: sent.append((method, data)) or {"ok": True})
    monkeypatch.setattr(companies, "context", lambda c: {"site": "up", "code": []})
    monkeypatch.setattr(companies, "_local_now", lambda: datetime(2026, 12, 2, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    return sent


def test_registry_merges_public_defaults_with_private_records():
    names = {c["id"]: c for c in companies.all()}
    assert {"stay", "snout", "socialhouse", "offdefault", "sol", "content"} <= set(names)
    assert names["stay"]["ceo"] == "Shuna"
    c = companies.find("stayedge")
    c["kb"] = "Airbnb listing optimisation in Tirupati"
    companies.save(c)
    assert companies.find("StayEdge")["kb"].startswith("Airbnb") and companies.find("stay")["ceo"] == "Shuna"


def test_add_company_gets_next_free_ceo_name(monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"name": "Acme Walks", "what": "dog walking app",
                                                        "repos": ["me/acme", "bad repo"], "goal": "100 users"})
    out = companies.add("Acme Walks, a dog walking app, repo me/acme, goal 100 users")
    c = companies.find("acme walks")
    assert "Welcome to Tempest" in out and c["ceo"] == "Leon" and c["repos"] == ["me/acme"]


def test_projects_add_and_done():
    assert "project #1" in companies.add_project("StayEdge: launch the booking page")
    assert "marked done" in companies.add_project("StayEdge done 1")
    assert companies.find("stay")["projects"][0]["status"] == "done"
    assert "Tell me like this" in companies.add_project("Nowhere: x")


def test_ceo_daily_report_is_one_message_with_tap_buttons_stayedge_first(monkeypatch, setup):
    prompts = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: prompts.append(p) or {
        "status": "0 clients; 3 proposals out, no follow-ups yet",
        "priorities": ["Follow up the 3 proposals", "Audit 20 listings"],
        "moves": [{"title": "Follow-up message for the 3 hosts", "why": "1 close = first revenue", "kind": "draft",
                   "payload": {"request": "a WhatsApp follow-up for hosts who got a proposal"}},
                  {"title": "Post on a site we can't touch", "kind": "code", "payload": {"what": "x", "repo": "a/b"}}]})
    out = companies.tick()
    assert out and out[0].startswith("StayEdge") and "Shuna" in prompts[0]
    msgs = [d for m, d in setup if m == "sendMessage"]
    assert len(msgs) == 1 and "StayEdge" in msgs[0]["text"] and "Follow up the 3 proposals" in msgs[0]["text"]
    kb = json.loads(msgs[0]["reply_markup"])["inline_keyboard"]
    assert len(kb) == 1 and kb[0][0]["callback_data"].startswith("ap:")  # the code move had no access: dropped
    assert companies.find("stay")["log"][-1]["priorities"][0] == "Follow up the 3 proposals"
    companies.tick()  # next run: the next company, StayEdge is done for today
    assert "Social House" in prompts[1]


def test_approved_draft_is_written_and_sent(monkeypatch, setup):
    monkeypatch.setattr(llm, "ask", lambda p, **k: "Hi [Host name], following up on the audit...")
    aid = ledger.queue_approval("diablo", strategist.ACTION, "[StayEdge] Follow-up", "",
                                {"kind": "draft", "title": "[StayEdge] Follow-up", "request": "a follow-up",
                                 "company": "stay"})
    assert ledger.decide(aid, True) in ("done", "approved")
    assert any("following up on the audit" in d.get("text", "") for m, d in setup if m == "sendMessage")


def test_ceo_answers_adds_projects_and_remembers(monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"reply": "The blocker is follow-ups.",
                                                        "project": "Follow up every proposal in 48 h",
                                                        "remember": "Only Tirupati for now"})
    out = companies.ask("StayEdge: what's blocking the first client?")
    c = companies.find("stay")
    assert "Shuna" in out and "follow-ups" in out and "project #1" in out and "Only Tirupati" in c["kb"]
    assert "Tell me like this" in companies.ask("nowhere")


def test_telegram_commands_route_to_companies(monkeypatch, setup):
    assert telegram.text_action("/ceo StayEdge: hi")["type"] == "ceo"
    monkeypatch.setattr(companies, "ask", lambda arg: f"asked {arg}")
    ceo.handle_action({"type": "ceo", "arg": "StayEdge: hi"}, [])
    assert any(d.get("text") == "asked StayEdge: hi" for m, d in setup if m == "sendMessage")
    ceo.handle_action({"type": "company", "arg": ""}, [])
    assert any("Tempest companies" in d.get("text", "") for m, d in setup if m == "sendMessage")


def test_company_repo_jobs_always_need_the_owner_and_dedupe_per_repo(monkeypatch):
    monkeypatch.setattr(engineer, "dispatch", lambda: False)
    a = engineer.queue("Add a booking page to the website", "company", repo="me/site")
    b = engineer.queue("Add a booking page to the website", "owner")  # same words, Diablo's own repo
    assert a["id"] != b["id"] and a["repo"] == "me/site" and "repo" not in b
    assert "company" in engineer.prompt(a["id"]).lower()
