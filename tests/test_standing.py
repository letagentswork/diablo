"""Idle agents get one standing job a day; drafts only."""
import pytest

from diablo import db, llm, standing


@pytest.fixture(autouse=True)
def _tmp_db(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")


def _reset(agent):
    with db.connect() as conn:
        db.kv_set(conn, f"standing_day:{agent}", "")


def test_idle_agent_gets_one_job_a_day(monkeypatch):
    _reset("ultima")
    asked = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: asked.append(p) or
                        {"title": "AI prompt pack", "output": "contents...", "next_step": "list it", "needs_owner": True})
    monkeypatch.setattr("diablo.pa._facts", lambda: "5 followers")
    lines = standing.run(["ultima"], 200)
    assert lines == ["Ultima: standing work done: AI prompt pack"]
    assert "Gumroad" in asked[0] and "5 followers" in asked[0]
    assert standing.recent(1)[0]["agent"] == "ultima"
    assert standing.run(["ultima"], 200) == []  # once a day


def test_failure_is_quiet_and_waits_till_tomorrow(monkeypatch):
    _reset("enzo")
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: (_ for _ in ()).throw(RuntimeError("no brain")))
    monkeypatch.setattr("diablo.pa._facts", lambda: "")
    assert standing.run(["enzo"], 200) == []
    assert not standing.due("enzo")


def test_agents_without_a_list_are_skipped():
    assert standing.tasks("valkyrie") == [] and not standing.due("valkyrie")
