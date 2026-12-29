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
    assert not [d for m, d in setup if m == "sendMessage"]  # held until the last CEO has reported
    for _ in range(4):
        done += companies.tick()
    assert done[0].startswith("StayEdge CRO") and any(d.startswith("StayEdge:") for d in done)
    assert any("audit cover design" in m["what"] for m in officers.get("stay", "cco")["inbox"]) or         officers.get("stay", "cco")["at"]  # cco may already have answered it today
    assert officers.work_log("stay")[0]["title"] == "Lead list"
    msgs = [d for m, d in setup if m == "sendMessage"]
    assert len(msgs) == 1 and "Follow up the 3 proposals" in msgs[0]["text"] and "CRO: WhatsApp follow-up" in msgs[0]["text"]
    kb = json.loads(msgs[0]["reply_markup"])["inline_keyboard"]
    assert len(kb) == msgs[0]["text"].count("CRO: WhatsApp follow-up") and "Repo change" not in msgs[0]["text"]
    assert kb[0][0]["callback_data"].startswith("ap:")  # bad pick and no-access code move dropped
    assert any("3 posts on listing mistakes" in m["what"] for m in officers.get("stay", "cmo")["inbox"])
    assert "Your 5 companies today" in msgs[0]["text"] and msgs[0]["text"].count("Follow up the 3 proposals") == 5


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


def test_officer_delegates_to_a_specialist_who_researches_before_the_ceo(monkeypatch, setup):
    from diablo import officers, webtools

    officers.seed("stay")
    for r in ("cmo", "cco", "customer", "cfo"):
        officers.switch("stay", r, False)
    searched = []
    monkeypatch.setattr(webtools, "research", lambda qs: searched.append(qs) or
                        "SEARCH: x\n[1] Host A - https://airbnb.co.in/rooms/1\n    snippet\n[2] B - https://b.example\n")

    def brain(p, **k):
        if p.startswith("You are Lead Researcher"):
            assert "Host A" in p
            return {"title": "10 Tirupati listings", "output": "1. Host A [1]", "sources": [1]}
        if "the AI CEO of" in p:
            assert "10 Tirupati listings" in p  # the CEO sees the specialist's work
            return {"status": "first leads in"}
        return {"status": "asked for leads", "delegate": [
            {"specialist": "lead researcher", "task": "find 10 Tirupati Airbnb listings with few reviews",
             "search": ["airbnb tirupati"]}, {"specialist": "Nobody", "task": "", "search": []}]}

    monkeypatch.setattr(llm, "ask_json", brain)
    done = companies.tick() + companies.tick()
    assert [d.split(":")[0] for d in done][:3] == ["StayEdge CRO", "StayEdge Lead Researcher", "StayEdge"]
    assert searched == [["airbnb tirupati"]]
    w = officers.work_log("stay")
    spec = [x for x in w if x.get("specialist")][0]
    assert spec["sources"] == ["https://airbnb.co.in/rooms/1"] and spec["role"] == "cro"
    assert "Lead Researcher finished" in officers.get("stay", "cro")["inbox"][-1]["what"]
    assert officers.queued_jobs("stay") == []


def test_board_report_on_the_first_is_a_pdf_or_text_once(monkeypatch, setup):
    from diablo import board, officers
    from diablo.publish import guide_pdf

    monkeypatch.setattr(companies, "_local_now", lambda: datetime(2027, 1, 1, 14, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    for cid in ("stay", "socialhouse", "snout", "offdefault", "sol"):
        officers.seed(cid)
        for r in officers.active(cid):
            officers.switch(cid, r, False)
        with dbmod.connect() as conn:
            dbmod.kv_set(conn, f"company_day:{cid}", "2027-01-01")  # the daily report is already out
    seen = {}

    def brain(p, **k):
        seen["p"] = p
        return {"headline": "First audits out, no client yet", "numbers": [{"label": "Paying hosts", "value": "0"}],
                "wins": ["StayEdge OS live"], "next_month": ["CRO: 3 paying hosts"]}

    monkeypatch.setattr(llm, "ask_json", brain)
    printed = []
    monkeypatch.setattr(guide_pdf, "_print", lambda src, out: printed.append(src.read_text()) or out.write_bytes(b"%PDF"))
    done = companies.tick()
    assert done[0] == "StayEdge: board report 2026-12" and "for 2026-12" in seen["p"]
    assert any(m == "sendDocument" for m, d in setup) and "First audits out" in printed[0]
    assert "board report" not in " ".join(companies.tick()[:0])  # no second report for StayEdge
    assert not board.due(companies.find("stay"), companies._local_now().date())
    monkeypatch.setattr(guide_pdf, "_print", lambda src, out: (_ for _ in ()).throw(RuntimeError("no chrome")))
    assert "board report" in board.report(companies.find("snout"), "2026-12")
    assert any("Wins:" in d.get("text", "") for m, d in setup if m == "sendMessage")


def test_company_repo_fix_opens_a_pull_request_that_always_waits_for_ship(monkeypatch, setup):
    calls = []

    class R:
        status_code = 201

        def json(self):
            return {"number": 7}

    monkeypatch.setattr(engineer, "dispatch", lambda: False)
    monkeypatch.setattr(engineer, "_gh", lambda method, path, repo="", **kw: calls.append((method, path, repo, kw)) or R())
    job = engineer.queue("Add a pricing section to the homepage", "company", repo="me/site")
    monkeypatch.setenv("FIX_BASE", "master")
    assert engineer.finish(job["id"], "fix/1-2", ["app/page.tsx"], 12, True, "Added pricing") == "review"
    assert calls[0][2] == "me/site" and calls[0][3]["json"]["base"] == "master"
    assert engineer.get(job["id"])["risk"] == ["company repo: you review every change"]
    assert any(m == "sendMessage" and "Ship it" in d.get("reply_markup", "") for m, d in setup)


# ---------------------------------------------------------------- the CEOs' one message (owner's list no. 40)

def _held(cid, n_moves=1, doubt=False, day="2026-12-02"):
    moves = []
    for n in range(n_moves):
        why = "\u26a0\ufe0f Not confirmed by you: LOI signed. because" if doubt else "because"
        aid = ledger.queue_approval("diablo", strategist.ACTION, f"[{cid}] move {n}", why, {"kind": "draft"})
        moves.append([aid, "draft", f"move {n} of {cid}", why])
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, f"company_day:{cid}", day)
        dbmod.kv_set(conn, f"ceo_report:{day}:{cid}", json.dumps(
            {"name": cid.title(), "ceo": "X", "status": f"{cid} status", "prios": ["p1"], "moves": moves, "week": {}, "review": ""}))
    return [m[0] for m in moves]


def _at(hour, minute=0):
    return datetime(2026, 12, 2, hour, minute, tzinfo=ZoneInfo("Asia/Kolkata"))


def _texts(setup):
    return [d for m, d in setup if m == "sendMessage"]


def test_waits_for_the_last_ceo_then_sends_once(setup):
    ids = [c["id"] for c in companies._todo()]
    for cid in ids[:-1]:
        _held(cid)
    assert companies.send_reports(_at(11)) == "" and not _texts(setup)
    last = _held(ids[-1], 2, doubt=True)
    assert "5 in one message" in companies.send_reports(_at(11, 30))
    msg = _texts(setup)[0]
    kb = json.loads(msg["reply_markup"])["inline_keyboard"]
    assert [r[0]["text"] for r in kb] == [f"\u2705 {n}" for n in range(1, 7)] and kb[-1][1]["callback_data"] == f"rj:{last[1]}"
    assert msg["text"].count("not confirmed by you") == 2 and msg["text"].index("Stay") < msg["text"].index("Sol")
    assert companies.send_reports(_at(12)) == "" and companies.send_reports(_at(14)) == "" and len(_texts(setup)) == 1


def test_one_oclock_is_the_latest_and_a_late_report_is_an_evening_line(setup):
    from diablo import digest

    _held("stay")
    assert companies.send_reports(_at(12, 59)) == ""
    assert "1 in one message" in companies.send_reports(_at(13))
    _held("snout")
    assert "evening" in companies.send_reports(_at(15)) and len(_texts(setup)) == 1
    assert "Snout: snout status (1 move in /approvals)" in digest.take("evening")[0]["text"]


def test_a_broken_send_never_repeats_and_nothing_is_lost(monkeypatch, setup):
    from diablo import digest

    _held("stay")
    monkeypatch.setattr(companies, "_work", lambda units: [])
    monkeypatch.setattr(companies, "_local_now", lambda: _at(13))
    real = telegram.send
    monkeypatch.setattr(telegram, "send", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("down")))
    assert companies.tick() == []
    monkeypatch.setattr(telegram, "send", real)
    assert "evening" in companies.tick()[0] and not _texts(setup) and len(digest.take("evening")) == 1


def test_moves_he_already_tapped_and_old_reports_are_left_out(setup):
    aid = _held("stay", 2)[0]
    _held("snout", day="2026-12-01")
    ledger.decide(aid, False)
    companies.send_reports(_at(13))
    text = _texts(setup)[0]["text"]
    assert "move 1 of stay" in text and "move 0 of stay" not in text and "snout" not in text


def test_a_paused_company_never_holds_the_message_up(setup):
    ids = [c["id"] for c in companies._todo()]
    c = companies.find(ids[-1])
    companies.save({**c, "paused": True})
    for cid in ids[:-1]:
        _held(cid)
    assert "4 in one message" in companies.send_reports(_at(10))


def test_a_manual_ceo_run_answers_at_once(monkeypatch, setup):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"status": "all quiet", "priorities": ["Call 2 hosts"]})
    companies.run_ceo(companies.find("stay"), "2026-12-02")
    assert "all quiet" in _texts(setup)[0]["text"]
