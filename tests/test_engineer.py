"""Diablo's engineer: safe fixes ship alone, risky ones wait for a tap, failures retry once before telling the owner."""
import json

import pytest

from diablo import db, engineer
from diablo.money import ledger


class _R:
    def __init__(self, status, data=None):
        self.status_code, self._data, self.text, self.ok = status, data or {}, "", status < 300

    def json(self):
        return self._data


@pytest.fixture
def eng(monkeypatch, tmp_path):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    with db.connect() as conn:
        db.kv_set(conn, engineer.KV, "[]")
    calls, sent = [], []

    def gh(method, path, **kw):
        calls.append((method, path, kw.get("json")))
        if path == "/pulls":
            return _R(201, {"number": 7})
        if path.endswith("/merge"):
            return _R(200)
        return _R(204)
    monkeypatch.setattr(engineer, "_gh", gh)
    monkeypatch.setattr(engineer.telegram, "send", lambda m, **k: sent.append((str(m), k.get("buttons"))))
    return calls, sent


def test_risk_rules():
    assert engineer.risk(["diablo/growth/veyron.py", "tests/test_x.py"], 40) == []
    assert "diablo/money" in engineer.risk(["diablo/money/ultima.py"], 10)
    assert "requirements" in engineer.risk(["requirements.txt"], 1)
    assert engineer.risk(["diablo/x.py"], 900) == ["big change (900 lines)"]


def test_queue_dedupes_and_starts(eng):
    calls, _ = eng
    a = engineer.queue("Veyron outline times out", "audit")
    b = engineer.queue("veyron outline times out!", "owner")
    assert a["id"] == b["id"] and engineer.get(a["id"])["status"] == "working"
    assert calls[0][1] == "/actions/workflows/fix.yml/dispatches" and calls[0][2]["inputs"]["job"] == str(a["id"])
    assert f"JOB #{a['id']}: Veyron outline times out" in engineer.prompt(a["id"])


def test_safe_fix_merges_on_its_own(eng):
    calls, sent = eng
    j = engineer.queue("Make Veyron faster", "audit")
    assert engineer.finish(j["id"], "fix/1-9", ["diablo/growth/veyron.py"], 30, True, "Shorter outline call.") == "merged"
    assert engineer.get(j["id"])["status"] == "merged"
    assert any(p.endswith("/pulls/7/merge") for _, p, _ in calls)
    assert "Fixed on my own" in sent[-1][0]


def test_risky_fix_waits_for_tap_then_ships(eng):
    calls, sent = eng
    j = engineer.queue("Post to LinkedIn too", "owner")
    assert engineer.finish(j["id"], "fix/2-9", ["diablo/growth/platforms/linkedin.py"], 80, True, "Adds LinkedIn.") == "review"
    text, buttons = sent[-1]
    assert "needs your OK" in text and buttons[0][0][1].startswith("ap:")
    assert not any(p.endswith("/merge") for _, p, _ in calls)
    aid = engineer.get(j["id"])["approval"]
    assert ledger.decide(aid, True) == "done"
    assert engineer.get(j["id"])["status"] == "merged"


def test_failed_tests_retry_once_then_tell_owner(eng):
    _, sent = eng
    j = engineer.queue("Something hard", "audit")
    assert engineer.finish(j["id"], "fix/3-9", ["diablo/x.py"], 5, False, "") == "retry"
    assert sent == []
    engineer._update(j["id"], tries=2)
    assert engineer.finish(j["id"], "fix/3-9", ["diablo/x.py"], 5, False, "") == "failed"
    assert "couldn't fix this on my own" in sent[-1][0]


def test_audit_turns_problems_into_jobs(eng, monkeypatch):
    from diablo import llm

    monkeypatch.setattr(llm, "pool", lambda: ["github:x", "gemini:y"])  # a retired brain outside the pool is no job
    with db.connect() as conn:
        db.kv_set(conn, "agent_vitals", json.dumps({"miura": {"fails": 4, "last_error": "KeyError: 'x'"}}))
        db.kv_set(conn, "brain_status", json.dumps({"at": engineer._now().strftime("%Y-%m-%d %H:%M UTC"), "github:x": "FAILED: 404", "gemini:y": "ok",
                                                    "gemini:retired": "FAILED: 404"}))
    lines = engineer.audit(["Team: veyron tick took 120s"])
    whats = [j["what"] for j in engineer.jobs()]
    assert any("miura" in w for w in whats) and any("veyron" in w for w in whats) and any("github:x" in w for w in whats)
    assert not any("gemini:retired" in w for w in whats)
    assert lines
    with db.connect() as conn:
        db.kv_set(conn, "agent_vitals", "{}")
        db.kv_set(conn, "brain_status", "{}")


def test_same_job_in_other_words_is_not_queued_twice():
    from diablo import engineer

    a = "Add a GitHub trending API scraper workflow to Enzo to auto-detect viral AI repository tools weekly."
    b = "Add a GitHub trending scraper workflow to Enzo to automatically fetch trending open-source AI repos via cron."
    assert engineer.same_work(a, b)
    assert not engineer.same_work(a, "Fix Veyron's long-video outline timeout in the team tick")


def test_free_coder_first_then_claude_on_retry_capped_per_day(eng, monkeypatch):
    from diablo import engineer

    monkeypatch.setattr(engineer, "dispatch", lambda: False)
    monkeypatch.setattr(engineer, "claude_cap", lambda: 1)
    a = engineer.queue("Speed up the leads sheet sync", "owner")
    b = engineer.queue("Add alt text to every guide image", "owner")
    engineer._update(a["id"], tries=1)
    assert engineer.coder_for(a["id"]) == "free"          # first try: free models
    engineer._update(a["id"], tries=2)
    assert engineer.coder_for(a["id"]) == "claude"        # retry: the owner's Claude
    engineer._update(b["id"], tries=2)
    assert engineer.coder_for(b["id"]) == "free"          # today's Claude runs are used up
