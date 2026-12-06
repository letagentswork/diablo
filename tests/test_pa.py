"""Diablo as the Telegram PA: brief for the Worker, reel lab, daily proposals, agent watchdog, message routing."""
import json

import pytest

from diablo import db as dbmod
from diablo import llm, pa, reel_lab, strategist, team, telegram
from diablo.money import ledger


@pytest.fixture
def sent(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    out = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: out.append((str(text), buttons)))
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    from diablo import ceo
    monkeypatch.setattr(ceo, "start_make_now", lambda: True)
    return out


def queue():
    with dbmod.connect() as conn:
        return json.loads(dbmod.kv_get(conn, "queue", "[]"))


# ---------------------------------------------------------------- brief

def test_brief_has_persona_actions_and_live_facts(sent):
    b = pa.brief()
    assert "Sanjay-san" in b["persona"] and b["title"] == "Sanjay-san" and "Kufufufu" in b["persona"]
    cmds = [a["cmd"] for a in b["actions"]]
    assert {"/make", "/approvals", "/reelbuild", "/propose", "/setnum"} <= set(cmds)
    assert all(c in telegram.DIABLO_COMMANDS + telegram.TEAM_COMMANDS for c in cmds)  # every one is really handled
    assert "Tempest companies" in b["text"] and "SnoutSync" in b["text"]
    json.dumps(b)  # goes to the Worker as JSON


def test_setnum_updates_company_number(sent):
    assert "SnoutSync is at 140" in pa.set_number("snoutsync 140")
    assert next(c for c in pa.tempest() if c["id"] == "snout")["current"] == 140
    assert "Tell me like this" in pa.set_number("snoutsync lots")
    assert "don't know" in pa.set_number("acme 5")


def test_office_adds_vitals_and_companies(sent):
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "agent_vitals", json.dumps({"senna": {"fails": 3, "error": "TypeError: boom"}}))
    o = pa.office()
    senna = next(a for a in o["agents"] if a["key"] == "senna")
    assert senna["vital"] == "dying" and "boom" in senna["last_error"]
    assert len(o["tempest"]) == 7
    assert pa.vital_of("working", {"fails": 1}) == "at_risk" and pa.vital_of("idle", {}) == "idle"


# ---------------------------------------------------------------- message routing

def _poll(monkeypatch, msg):
    monkeypatch.setattr(telegram, "_pending_updates", lambda offset, wait: [{"update_id": 5, "message": {"chat": {"id": 42}, **msg}}])
    return telegram.poll()


def test_plain_text_goes_to_the_pa_and_commands_still_work(sent, monkeypatch):
    assert _poll(monkeypatch, {"text": "how is snoutsync doing?"}) == [{"type": "chat", "arg": "how is snoutsync doing?"}]
    assert _poll(monkeypatch, {"text": "/make AI for vets"})[0] == {"type": "make", "arg": "AI for vets"}
    assert _poll(monkeypatch, {"text": "/reelbuild for SnoutSync, 30s"})[0]["type"] == "reelbuild"
    assert _poll(monkeypatch, {"text": "/nonsense"})[0]["type"] == "help"


def test_shared_reel_link_or_video_starts_the_lab(sent, monkeypatch):
    a = _poll(monkeypatch, {"text": "check this https://www.instagram.com/reel/AbC_1/?igsh=xyz could work for snout"})[0]
    assert a["type"] == "reel_lab" and a["url"].startswith("https://www.instagram.com/reel/AbC_1/")
    assert a["arg"] == "check this could work for snout"
    a = _poll(monkeypatch, {"video": {"file_id": "F1"}, "caption": "for StayEdge?"})[0]
    assert a == {"type": "reel_lab", "file_id": "F1", "arg": "for StayEdge?"}
    a = _poll(monkeypatch, {"document": {"file_id": "D1", "mime_type": "video/mp4"}})[0]
    assert a["file_id"] == "D1"


# ---------------------------------------------------------------- reel lab

ANALYSIS = {"summary": "A creator shows a Claude skill that finds why some videos go viral.",
            "lesson": "Compare winners vs losers to find the exact words that drive views.",
            "builds": [{"name": "Viral-pattern skill", "kind": "skill", "company": "Let Agents Work",
                        "agent": "research agent", "have_it": "partly: hook tests", "impact": "scripts built on proven patterns",
                        "how": "Gemini compares top vs flop reels weekly", "effort": "medium"}],
            "content_lesson": "contrast numbers in the hook", "recommendation": "Build the skill first",
            "questions": ["Which accounts to learn from?", "How many reels a week?"]}


def test_reel_lab_plans_builds_and_answers_become_engineer_jobs(sent, monkeypatch, tmp_path):
    from diablo import engineer
    monkeypatch.setattr(engineer, "dispatch", lambda: False)
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "owner_notes", '["Shared reels are to learn from, not to recreate"]')
    vid = tmp_path / "v.mp4"
    vid.write_bytes(b"\0" * 1000)
    monkeypatch.setattr(reel_lab, "fetch_link", lambda url, d: vid)
    monkeypatch.setattr(reel_lab, "analyse", lambda video, caption="", post="": dict(ANALYSIS))
    assert reel_lab.start(url="https://www.instagram.com/reel/X/") == "asked"
    text = sent[-1][0]
    assert "What we can learn" in text and "Viral-pattern skill" in text and "Have it?" in text
    assert "Which accounts to learn from?" in text
    assert "OPEN REEL LAB" in pa._facts() and "learn from, not to recreate" in pa._facts()
    assert "learn from, not to recreate" in reel_lab._learn_prompt("src") and "Testarossa" in reel_lab._learn_prompt("src")

    seen = {}
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: seen.setdefault("p", prompt) and {
        "jobs": [{"what": "Add a viral-pattern skill to the research agent: compare top vs flop reels weekly"}],
        "reel_topic": "", "owner_steps": [], "reply": "Kufufu, the skill it is."})
    msg = reel_lab.build("Learn from @kallaway and our own reels, weekly")
    assert "the skill it is" in msg and "With my engineer" in msg
    assert engineer.jobs()[-1]["what"].startswith("Add a viral-pattern skill")
    assert queue() == []                                   # no reel unless he asks for one
    assert "learn from, not to recreate" in seen["p"]
    assert reel_lab.current()["status"] == "building"


def test_reel_lab_asks_for_the_file_when_instagram_refuses(sent, monkeypatch):
    monkeypatch.setattr(reel_lab, "fetch_link", lambda url, d: None)
    assert reel_lab.start(url="https://www.instagram.com/reel/X/") == "need_file"
    assert "Download" in sent[-1][0]
    assert "no shared reel open" in reel_lab.build("anything")


# ---------------------------------------------------------------- proposals

MOVES = {"moves": [
    {"title": "Reel: 3 AI agents every vet clinic needs", "why": "vets are our best-viewed niche", "kind": "reel",
     "payload": {"topic": "3 AI agents every vet clinic needs"}},
    {"title": "Testarossa: pitch 5 dental clinics", "why": "pipeline is empty", "kind": "agent",
     "payload": {"agent": "testarossa", "request": "Draft outreach to 5 dental clinics (owner approves sends)"}},
    {"title": "Post SnoutSync in 3 pet subreddits", "why": "free users", "kind": "owner", "payload": {"steps": ["a", "b"]}},
    {"title": "Fake agent", "kind": "agent", "payload": {"agent": "hacker"}},
]}


def test_proposals_go_out_with_buttons_and_run_on_approve(sent, monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: MOVES)
    assert strategist.propose(force=True) == 3          # the unknown agent is dropped
    assert all(b and b[0][0][1].startswith("ap:") for _, b in sent)
    ids = [int(b[0][0][1][3:]) for _, b in sent]
    assert ledger.decide(ids[0], True) == "done"
    assert queue() == ["3 AI agents every vet clinic needs"]
    assert ledger.decide(ids[2], True) == "done" and "Your part" in sent[-1][0]
    assert ledger.decide(ids[1], False) == "rejected"
    liked, skipped, pending = strategist._history()
    assert len(liked) == 2 and skipped == ["Testarossa: pitch 5 dental clinics"] and pending == []


def test_daily_gate_and_no_pileup(sent, monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: MOVES)
    monkeypatch.setattr(strategist, "due", lambda now=None: True)
    assert strategist.propose() == 3
    assert strategist.propose() == 0                      # 3 still waiting: nothing new piles up


def test_build_moves_go_to_the_engineer(sent, monkeypatch):
    from diablo import engineer
    monkeypatch.setattr(engineer, "dispatch", lambda: False)
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, engineer.KV, "[]")
    strategist.execute({"kind": "build", "what": "SnoutSync waitlist page"})
    assert engineer.jobs()[-1]["what"] == "SnoutSync waitlist page"
    assert "Job #" in sent[-1][0]


# ---------------------------------------------------------------- watchdog

def test_watchdog_alerts_once_per_level_and_reports_recovery(sent, monkeypatch):
    import types
    boom = types.SimpleNamespace(tick=lambda: (_ for _ in ()).throw(TypeError("bad arg")))
    monkeypatch.setattr(team, "load", lambda n: boom)
    for _ in range(3):
        team._call("senna", "tick", limit_s=0)
    team.watchdog()
    assert "about to die" in sent[-1][0] and "engineer" in sent[-1][0]
    assert "Fix agent senna" in strategist.backlog()[0]["what"]
    n = len(sent)
    team.watchdog()
    assert len(sent) == n                                  # told once per level
    with dbmod.connect() as conn:
        assert dbmod.kv_get(conn, "team_skipped").startswith("senna")  # goes first next run
    monkeypatch.setattr(team, "load", lambda n: types.SimpleNamespace(tick=lambda: ["fine"]))
    team._call("senna", "tick", limit_s=0)
    team.watchdog()
    assert "back on its feet" in sent[-1][0]
    assert pa.vitals()["senna"]["fails"] == 0


def test_outside_trouble_is_not_sent_to_the_backlog(sent, monkeypatch):
    import types
    monkeypatch.setattr(team, "load", lambda n: types.SimpleNamespace(tick=lambda: (_ for _ in ()).throw(RuntimeError("503 busy"))))
    for _ in range(3):
        team._call("miura", "tick", limit_s=0)
    team.watchdog()
    assert "struggling" in sent[-1][0] and strategist.backlog() == []


def test_voice_note_chat_runs_the_brains_command_in_the_same_run(sent, monkeypatch):
    from diablo import ceo, relay
    monkeypatch.setattr(relay, "url", lambda: "https://w.dev")
    monkeypatch.setattr(relay, "chat", lambda text: {"reply": "ok", "action": {"cmd": "/setnum", "arg": "snoutsync 150"}})
    ceo.handle_action({"type": "chat", "arg": "snoutsync has 150 users now"}, [])
    assert "SnoutSync is at 150" in sent[-1][0]
    monkeypatch.setattr(relay, "chat", lambda text: None)          # Worker unreachable: the help menu
    ceo.handle_action({"type": "chat", "arg": "hello"}, [])
    assert "Diablo commands" in sent[-1][0]


def test_backup_brain_uses_the_worker_until_freellmapi_has_keys(sent, monkeypatch):
    import os

    from diablo import backup_brain, relay
    monkeypatch.delenv("FREELLMAPI_KEYS", raising=False)
    monkeypatch.delenv("GITHUB_ENV", raising=False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(relay, "url", lambda: "https://w.dev")
    for k in ("LLM_FALLBACK_URL", "LLM_FALLBACK_KEY"):
        monkeypatch.delenv(k, raising=False)
    assert backup_brain.up()["backup_brain"].startswith("on (Cloudflare")
    assert os.environ["LLM_FALLBACK_URL"] == "https://w.dev/v1" and os.environ["LLM_FALLBACK_KEY"] == relay.secret()
    monkeypatch.setattr(relay, "url", lambda: None)
    assert backup_brain.up()["backup_brain"].startswith("off")


def test_reel_with_an_instruction_is_built_without_questions(sent, monkeypatch, tmp_path):
    vid = tmp_path / "r.mp4"
    vid.write_bytes(b"x")
    monkeypatch.setattr(reel_lab, "fetch_link", lambda url, d: vid)
    monkeypatch.setattr(reel_lab, "analyse", lambda video, caption="", post="": dict(ANALYSIS))
    built = []
    monkeypatch.setattr(reel_lab, "build", lambda answers: built.append(answers) or "With my engineer: #1 Agent office")
    out = reel_lab.start(url="https://www.instagram.com/reel/X/",
                         caption="Create a workspace like the reel for agents in each company island")
    assert out == "building" and built == ["Create a workspace like the reel for agents in each company island"]
    text = " ".join(str(s) for s in sent)
    assert "Doing what you asked" in text and "Tell me" not in text
    assert reel_lab.start(url="https://www.instagram.com/reel/Y/", caption="") == "asked"  # a bare link still asks
