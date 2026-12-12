"""Agent factory: proposal -> owner approval -> active -> tick with whitelisted actions only; retire; budgets."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from diablo import bus, db as dbmod, llm, team
from diablo.agents import factory, orchestrator as orch
from diablo.money import ledger

MONDAY = datetime(2026, 11, 30, 10, 0, tzinfo=ZoneInfo("Asia/Kolkata")).astimezone(timezone.utc)
SPEC = {"name": "Jesko", "role": "Replies to YouTube comments (drafts for approval)", "goal": "Answer 20 comments",
        "instructions": "Read comments, draft replies, queue them for approval.", "schedule": "daily",
        "tools": ["reels", "insights", "shell"]}


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    cfg = {"timezone": "Asia/Kolkata", "orchestrator": {"max_llm_calls_day": 6}, "factory": {}}
    monkeypatch.setattr(orch, "settings", lambda: cfg)
    monkeypatch.setattr(factory, "settings", lambda: cfg)
    monkeypatch.setattr(orch, "_now", lambda: MONDAY)
    monkeypatch.setattr(team, "enabled", lambda: ["senna", "ultima"])
    replies = []
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **k: replies.pop(0) if replies else {})
    return cfg, replies


def _hire(replies, spec=SPEC):
    replies.append(dict(spec))
    res = factory.propose("Nobody owns YouTube comments", created_by="diablo")
    item = ledger.pending_approvals()[-1]
    assert item["action"] == "factory.activate" and item["title"].startswith(f"Hire new agent {res['name']}")
    assert factory.active_agents() == []                     # nothing runs before the owner says yes
    assert ledger.decide(item["id"], True) == "done"
    return factory.get(res["name"])


def test_proposal_approval_active(env):
    _cfg, replies = env
    a = _hire(replies)
    assert a and a.NAME == "Jesko" and a.tools == ["reels", "insights"]   # unknown tool dropped
    assert a.morning() == "Jesko: hired, first run pending"
    assert bus.inbox("jesko")[0]["subject"] == "Welcome to the team"
    replies.append({**SPEC, "name": "Senna"})                # taken name -> next free car name
    assert factory.propose("another")["name"] == "Regera"


def test_tick_runs_only_whitelisted_actions(env, monkeypatch):
    _cfg, replies = env
    monkeypatch.setattr(factory, "MAX_ACTIONS", 20)
    a = _hire(replies)
    week = orch.week_id()
    bus.set_goal(week, "jesko", "Answer 20 comments", "", 20)
    bus.set_goal(week, "senna", "Not yours", "", 1)
    mine = bus.goals_for("jesko", week)[0]["id"]
    other = bus.goals_for("senna", week)[0]["id"]
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, keyword, status, created_at, updated_at) VALUES (1,'email','posted','x','x')")
    replies.append({"summary": "did things", "actions": [
        {"type": "post", "to": "senna", "subject": "money per reel"},
        {"type": "note", "text": "comments spike after 7pm"},
        {"type": "query", "name": "recent_reels"},
        {"type": "goal_progress", "goal_id": mine, "current": 4},
        {"type": "make_reel", "topic": "Reply to comments with agents"},
        {"type": "approval", "title": "Post 3 comment replies", "detail": "drafts..."},
        # not allowed:
        {"type": "shell", "cmd": "rm -rf /"},
        {"type": "sql", "sql": "DROP TABLE reels"},
        {"type": "query", "name": "calendar_week"},           # tool not granted
        {"type": "query", "name": "x; DROP TABLE reels"},
        {"type": "research", "q": "web"},                     # tool not granted
        {"type": "post", "to": "owner", "subject": "hi"},     # not a teammate
        {"type": "goal_progress", "goal_id": other, "current": 1},
        "free text",
    ]})
    lines = a.tick()
    assert lines == ["Jesko: 6 actions, 8 rejected"]
    assert bus.inbox("senna")[0]["sender"] == "jesko"
    assert bus.inbox("diablo")[0]["subject"] == "make reel"
    assert bus.goals_for("jesko", week)[0]["current"] == 4 and bus.goals_for("senna", week)[0]["current"] is None
    appr = ledger.pending_approvals()[-1]
    assert appr["agent"] == "jesko" and appr["action"] == "factory.custom_approved"
    assert ledger.decide(appr["id"], True) == "done"
    assert any(m["subject"].startswith("Owner approved") for m in bus.inbox("jesko"))
    kinds = [n["kind"] for n in a.notes(limit=50)]
    assert kinds.count("rejected") == 8 and "query" in kinds and "note" in kinds
    with dbmod.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM reels").fetchone()[0] == 1
    assert a.tick() == []                                     # daily schedule: once a day
    assert a.health()[0]["status"] == "amber" and "6 actions last run" in a.morning()
    title, header, rows = a.sheet_tab()
    assert title == "Agent Jesko" and rows
    monkeypatch.setattr(factory, "MAX_ACTIONS", 2)               # flood: extras are rejected unrun
    assert a.execute([{"type": "note", "text": f"n{i}"} for i in range(5)]) == (2, 3)


def test_inbox_flows_into_next_run_and_budget(env, monkeypatch):
    cfg, replies = env
    cfg["factory"] = {"max_llm_calls_per_agent_day": 1}
    a = _hire(replies, {**SPEC, "schedule": "every_tick"})
    monkeypatch.setattr(team, "load", lambda n: factory.get(n) if n == "jesko" else None)
    monkeypatch.setattr(team, "enabled", lambda: ["jesko"])
    q = bus.post("senna", "jesko", "draft a reply to the top comment")
    team.deliver_all()
    assert "got it" in bus.thread(q)[1]["body"]
    seen = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: seen.append(p) or {"actions": []})
    assert a.tick() == ["Jesko: 0 actions"]
    assert "draft a reply to the top comment" in seen[0]
    assert a.tick() == ["Jesko: LLM budget used for today, next run tomorrow"] and len(seen) == 1
    cfg["factory"] = {"max_llm_calls_per_agent_day": 10}
    cfg["orchestrator"] = {"max_llm_calls_day": orch.llm_used()}   # team cap also applies
    assert "budget used" in a.tick()[0] and len(seen) == 1


def test_commands_retire_and_hire_via_bus(env):
    _cfg, replies = env
    assert factory.command("agents").startswith("No custom agents")
    assert factory.command("hire", "x").startswith("Usage")
    replies.append(dict(SPEC))
    assert "Jesko" in factory.command("hire", "an agent that replies to YouTube comments")
    assert "🕓 Jesko" in factory.command("agents")
    ledger.decide(ledger.pending_approvals()[-1]["id"], True)
    assert "🟢 Jesko" in factory.command("agents")
    assert factory.command("fire", "jesko") == "👋 Jesko retired." and factory.active_agents() == []
    assert "No active custom agent" in factory.command("fire", "jesko")
    replies.append({**SPEC, "name": "Mistral"})
    r = orch.on_message({"id": 0, "sender": "ultima", "kind": "request", "subject": "need agent",
                         "body": "Nobody owns Pinterest", "payload": {}})
    assert r["name"] == "Mistral" and ledger.pending_approvals()[-1]["action"] == "factory.activate"
    assert "mistral" not in orch.roster()                     # still only proposed


def test_proposal_falls_back_without_llm(env, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("quota")
    monkeypatch.setattr(llm, "ask_json", boom)
    r = factory.propose("Track Pinterest saves weekly")
    assert r["name"] == "Jesko"
    row = factory._rows("proposed")[0]
    assert row["schedule"] == "daily" and json.loads(row["tools"]) == ["reels"]


def test_diablo_hires_only_useful_agents_and_probation(env, monkeypatch):
    _cfg, replies = env
    replies.append({**SPEC, "gap": "nobody curates", "goal": "curate transcripts", "overlaps": ""})
    assert factory.propose("curate viral transcripts")["text"].startswith("Not hired: goal has no number")
    replies.append({**SPEC, "gap": "x", "goal": "5 a week", "overlaps": "Senna"})
    assert "overlaps Senna" in factory.propose("track money")["text"]
    assert not ledger.pending_approvals()
    replies.append({**SPEC, "gap": "x", "goal": "fix it", "useful": False})  # the owner's own /hire still goes up
    assert "Jesko" in factory.command("hire", "an agent that curates transcripts")
    assert "⚠️" in ledger.pending_approvals()[-1]["detail"]
    ledger.decide(ledger.pending_approvals()[-1]["id"], True)
    with dbmod.connect() as conn:
        conn.execute("UPDATE custom_agents SET created_at='2026-01-01', stats=? WHERE name='Jesko'",
                     (json.dumps({"runs": 3, "actions": 9, "rejected": 5}),))
    assert factory.review_hires() == 1 and ledger.pending_approvals()[-1]["action"] == "factory.retire_ok"
    ledger.decide(ledger.pending_approvals()[-1]["id"], True)
    assert factory.active_agents() == []
