"""Look before you build (owner's list no. 46): asked-for features that exist are not built twice; repairs always run."""
import json

import pytest

from diablo import engineer, exists, llm, strategist, team, telegram

GROQ = "Add a Groq fallback so Diablo keeps thinking when Gemini is overloaded"


@pytest.fixture
def eng(monkeypatch):
    sent, started, asked = [], [], []
    monkeypatch.setattr(telegram, "send", lambda m, buttons=None, **k: sent.append((str(m), buttons)))
    monkeypatch.setattr(engineer, "_gh", lambda method, path, **k: started.append(k["json"]["inputs"]["job"])
                        or type("R", (), {"status_code": 204})())

    def brain(p, **k):
        asked.append(p)
        return {"already": 1, "how": "Groq is already one of the free backup brains; nothing for you to do."}
    monkeypatch.setattr(llm, "ask_json", brain)
    return type("E", (), {"sent": sent, "started": started, "asked": asked})


def test_the_index_finds_what_is_there():
    assert any("groq" in m["text"].lower() or "llm" in m["where"] for m in exists.matches(GROQ)[:3])
    assert {"/mail", "diablo/coldmail.py"} & {m["where"] for m in exists.matches("Build a cold email sender with daily limits")[:4]}
    assert any("hooktest" in m["where"] for m in exists.matches("Set up Instagram trial reels to test hooks")[:3])
    assert not [m for m in exists.matches("Add a crypto arbitrage scanner") if m["score"] >= 0.3]


def test_an_existing_feature_is_not_built_and_he_can_insist(eng):
    j = engineer.queue(GROQ, "owner")
    assert j["status"] == "exists" and not eng.started and len(eng.asked) == 1
    text, buttons = eng.sent[-1]
    assert "already have this" in text and buttons == [[("🔨 Build it anyway", f"dg:build:{j['id']}")]]
    engineer.queue(GROQ, "owner")  # asked again: told again, no second question to the brain
    assert len(eng.sent) == 2 and len(eng.asked) == 1
    assert "with my engineer" in team.handle_tap("dg", f"build:{j['id']}")
    assert engineer.get(j["id"])["status"] == "working" and eng.started == [str(j["id"])]
    assert "ALREADY EXISTS" not in engineer.prompt(j["id"])
    assert "already working" in team.handle_tap("dg", f"build:{j['id']}") and len(eng.started) == 1


def test_automatic_jobs_close_quietly_and_an_approved_build_is_explained_once(eng):
    strategist.add_backlog("Integrate Groq API as fallback LLM provider")
    assert engineer.jobs()[-1]["status"] == "exists" and engineer.jobs()[-1]["reason"] and not eng.sent
    strategist.execute({"kind": "build", "what": "Build a cold email sender with daily limits"})
    assert len(eng.sent) == 1 and "already have this" in eng.sent[0][0]


@pytest.mark.parametrize("what, source", [
    ("Fix agent miura: its tick keeps failing with KeyError: 'x'", "backlog"),
    ("The Groq fallback doesn't work when Gemini is overloaded", "owner"),
    ("Agent miura keeps failing: ValueError", "watchdog"),
    ("Self-test step 'reply' broke", "selftest"),
])
def test_repairs_are_never_checked(eng, what, source):
    assert engineer.queue(what, source)["status"] in ("queued", "working") and not eng.asked
    assert engineer.get(engineer.jobs()[-1]["id"])["status"] == "working"


def test_we_have_that_never_swallows_a_bug_report(eng):
    a = engineer.queue(GROQ, "owner")
    b = engineer.queue("The Groq fallback is broken when Gemini is overloaded", "owner")
    assert b["id"] != a["id"] and engineer.get(b["id"])["status"] == "working"


@pytest.mark.parametrize("answer", [{"already": 0, "how": ""}, {"already": 99, "how": "it is in there somewhere"},
                                    {"already": 1, "how": ""}, {"already": "yes"}, RuntimeError("no brain")])
def test_any_doubt_builds_it(eng, monkeypatch, answer):
    def brain(p, **k):
        if isinstance(answer, Exception):
            raise answer
        return answer
    monkeypatch.setattr(llm, "ask_json", brain)
    assert engineer.get(engineer.queue(GROQ, "owner")["id"])["status"] == "working"


def test_company_repo_jobs_are_not_checked(eng):
    assert engineer.queue("Add a booking page to the website", "company", repo="me/site")["status"] != "exists"
    assert not eng.asked


def test_the_coder_sees_what_is_related_and_can_say_it_exists(eng, monkeypatch, capsys):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"already": 0})
    j = engineer.queue(GROQ, "owner")
    p = engineer.prompt(j["id"])
    assert "looks related" in p and "backup_brain" in p and "ALREADY EXISTS" in p and capsys.readouterr().out == ""
    assert engineer.finish(j["id"], "", [], 0, True, "ALREADY EXISTS: the free pool already uses Groq.") == "exists"
    assert "free pool already uses Groq" in eng.sent[-1][0]
    bug = engineer.queue("The leads list shows the wrong city", "owner")
    assert engineer.finish(bug["id"], "", [], 0, True, "ALREADY EXISTS: it is fine.") == "retry"


def test_graphify_map_is_used_when_there(monkeypatch, tmp_path):
    (tmp_path / "diablo").mkdir()
    (tmp_path / "graphify-out").mkdir()
    (tmp_path / "graphify-out" / "graph.json").write_text(json.dumps(
        {"nodes": [{"label": "Zeppelin balloon tracker", "source_file": "docs/z.md", "file_type": "document"}]}), encoding="utf-8")
    monkeypatch.setattr(exists, "ROOT", tmp_path)
    exists.index.cache_clear()
    try:
        assert exists.matches("Add a zeppelin balloon tracker")[0]["where"] == "docs/z.md"
    finally:
        exists.index.cache_clear()
