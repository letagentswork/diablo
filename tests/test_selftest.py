"""The weekly walk with a pretend client (owner's list no. 50): it passes, it notices real breakage, it can't reach anything real."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db, digest, selftest
from diablo.config import DATA_DIR, ROOT

NOW = datetime(2027, 3, 10, 5, 0, tzinfo=timezone.utc)
MAIN = "; from diablo import selftest; selftest.main()"


def _files():
    return {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in DATA_DIR.glob("diablo.db*")}  # the memory; other tests use the rest


def test_every_step_works_and_nothing_real_is_touched(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "real-looking")
    before = _files()
    with db.connect() as c:
        db.kv_set(c, "agency_lead:1", '{"status": "new"}')
    mine = db.DB_PATH.read_bytes()
    out = selftest.run()
    assert out["failed"] == [] and len(out["ok"]) == 17
    assert _files() == before and db.DB_PATH.read_bytes() == mine


@pytest.mark.parametrize("broken, step", [
    ("import diablo.outreach as o; o._due = lambda now: []", "the follow-up on day 3"),
    ("import diablo.coldmail as m; m.tap = lambda a: ''", "approving the email"),
    ("import diablo.coldmail as m; m.stopped = lambda a: False", "a no by email is respected"),
    ("import diablo.ceo as c; c._reel_is_due = lambda *a: True", "approving the reel"),
    ("import sys; sys.addaudithook = lambda h: None", "the test is sealed off"),
])
def test_a_real_breakage_is_named(broken, step):
    before = _files()
    out = selftest.run(broken + MAIN)
    assert _files() == before  # not even when the guard is off
    assert [f["step"] for f in out["failed"]] == [step]
    assert out["failed"][0]["at"] and step not in out["ok"]


def test_the_sealed_copy_sees_no_keys_and_a_crash_is_a_failure(monkeypatch):
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "someone@example.com|secret")
    monkeypatch.setenv("FREE_KEY_TEST", "secret")
    out = selftest.run("import os, json; print(json.dumps({'ok': sorted(os.environ), 'failed': []}))")
    assert not {"COLD_MAIL_OFFDEFAULT", "FREE_KEY_TEST", "TELEGRAM_BOT_TOKEN"} & set(out["ok"])
    assert selftest.run("raise SystemExit('boom')")["failed"][0] == {"step": "starting the self-test", "why": "boom", "at": "selftest.py"}
    monkeypatch.setattr(selftest, "TIMEOUT", 0.01)
    assert "not finished" in selftest.run()["failed"][0]["why"]


def test_only_run_may_start_it(monkeypatch):
    monkeypatch.delenv("DIABLO_SELFTEST", raising=False)
    with pytest.raises(AssertionError):
        selftest.child()
    assert db.DB_PATH.name == "scratch.db"


def test_weekly_one_evening_line_when_all_is_well(monkeypatch):
    monkeypatch.setattr("diablo.telegram.send", lambda *a, **k: pytest.fail("no own message"))
    monkeypatch.setattr(selftest, "run", lambda: {"ok": ["a", "b"], "failed": []})
    assert selftest.tick(NOW) == ["Self-test: all 2 steps work"] and selftest.tick(NOW + timedelta(days=1)) == []
    assert [n["text"] for n in digest.take("evening")] == ["🧪 Self-test: all 2 steps work"]
    assert selftest.tick(NOW + timedelta(days=7))


def test_a_failure_makes_a_job_and_a_message(monkeypatch):
    from diablo import engineer

    said, started = [], []
    monkeypatch.setattr("diablo.telegram.send", lambda t, **k: said.append(str(t)))
    monkeypatch.setattr(engineer, "dispatch", lambda *a, **k: started.append(1))
    monkeypatch.setattr(selftest, "run", lambda: {"ok": ["a"], "failed": [{"step": "tapping Sent", "why": "KeyError: 'x'", "at": "outreach.py:1"},
                                                              {"step": "approving the reel", "why": "x", "at": "ceo.py:2"}]})
    selftest.tick(NOW)
    (job,) = engineer.jobs()
    assert started and job["status"] == "queued" and job["source"] == "selftest" and "outreach.py:1" in job["detail"] and "ceo.py:2" in job["detail"]
    assert len(said) == 1 and "tapping Sent" in said[0] and "approving the reel" in said[0] and "KeyError" not in said[0] and digest.take("evening") == []
