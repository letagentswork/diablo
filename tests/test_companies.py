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


def test_officers_work_then_ceo_sends_one_message_with_their_best_moves(monkeypatch, setup):
    from diablo import officers

    prompts = []

    def brain(p, **k):
        prompts.append(p)
        if "the AI CEO of" in p:
            return {"status": "0 clients; first outreach batch is the blocker",
                    "priorities": ["Follow up the 3 proposals", "Audit 20 listings"], "pick": [1, 9],
                    "assign": [{"to": "cmo", "what": "3 posts on listing mistakes by Friday"}],
                    "moves": [{"title": "Repo change without access", "kind": "code", "payload": {"what": "x", "repo": "a/b"}}]}
        if p.startswith("You are the CRO"):
            return {"status": "20 Tirupati listings found",
                    "work": {"title": "Lead list", "output": "1. [Host] - listing A"},
                    "proposal": {"title": "WhatsApp follow-up for 3 hosts", "why": "1 close = first revenue",
                                 "kind": "draft", "payload": {"request": "a follow-up message"}},
                    "requests": [{"to": "cco", "what": "audit cover design by Thursday"}, {"to": "ghost", "what": "x"}]}
        return {"status": "on it", "work": None, "proposal": None, "requests": []}

    monkeypatch.setattr(llm, "ask_json", brain)
    assert officers.active("stay") == [] and officers.seed("stay") == ["cro", "cmo", "cco", "customer", "cfo"]
    assert officers.seed("snout") and officers.active("snout") == []  # ready, but off until switched on
    done = []
    for _ in range(3):  # 3 units per run: StayEdge's 5 officers, then its CEO
        done += companies.tick()
    assert done[0].startswith("StayEdge CRO") and any(d.startswith("StayEdge:") for d in done)
    assert any("audit cover design" in m["what"] for m in officers.get("stay", "cco")["inbox"]) or         officers.get("stay", "cco")["at"]  # cco may already have answered it today
    assert officers.work_log("stay")[0]["title"] == "Lead list"
    msgs = [d for m, d in setup if m == "sendMessage"]
    assert len(msgs) == 1 and "Follow up the 3 proposals" in msgs[0]["text"] and "CRO: WhatsApp follow-up" in msgs[0]["text"]
    kb = json.loads(msgs[0]["reply_markup"])["inline_keyboard"]
    assert len(kb) == 1 and kb[0][0]["callback_data"].startswith("ap:")  # bad pick and no-access code move dropped
    assert any("3 posts on listing mistakes" in m["what"] for m in officers.get("stay", "cmo")["inbox"])
    assert "The team (5)" in msgs[0]["text"]


def test_officer_command(monkeypatch):
    from diablo import officers

    officers.seed("stay")
    assert "CRO (Revenue & Sales)" in officers.command("StayEdge")
    assert "is on" in officers.command("StayEdge on cto") and "cto" in officers.active("stay")
    assert "has it" in officers.command("StayEdge marketing: plan 12 posts")
    assert officers.get("stay", "cmo")["inbox"][-1] == {**officers.get("stay", "cmo")["inbox"][-1], "from": "Owner"}
    assert "Tell me like this" in officers.command("Nowhere cmo: x")
    officers.seed("socialhouse")
    assert "has it" in officers.command("Social House coo: line up 2 white-label partners")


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


@pytest.mark.parametrize("day, want", [(7, "This week"), (11, "Week in review")])
def test_monday_plan_and_friday_review(monkeypatch, setup, day, want):
    from diablo import officers

    monkeypatch.setattr(companies, "_local_now", lambda: datetime(2026, 12, day, 13, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    officers.seed("stay")

    def brain(p, **k):
        if "the AI CEO of" in p:
            assert ("IT IS MONDAY" in p) == (day == 7) and ("IT IS FRIDAY" in p) == (day == 11)
            return {"status": "ok", "week_plan": {"cro": "40 audits, 10 conversations"},
                    "review": "Hit 30 of 40 audits; no close yet"}
        return {"status": "done"}

    monkeypatch.setattr(llm, "ask_json", brain)
    for _ in range(3):
        companies.tick()
    text = [d for m, d in setup if m == "sendMessage"][0]["text"]
    assert want in text
    assert (officers.get("stay", "cro").get("week") == "40 audits, 10 conversations") == (day == 7)
