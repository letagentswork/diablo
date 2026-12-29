"""Weekly test of every free brain (owner's list no. 48): dead ones are skipped, never the last working ones."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import digest, llm

T0 = datetime(2027, 1, 4, 4, 0, tzinfo=timezone.utc)
GOOD = '{"total": 43, "busier_day": "Tuesday"}'


@pytest.fixture
def pool(monkeypatch):
    answers = {n: GOOD for n in ("direct:a", "direct:b", "direct:c", "direct:d")}
    calls = []

    def call(name, *a, **k):
        calls.append(name)
        if isinstance(answers[name], Exception):
            raise answers[name]
        return answers[name]

    monkeypatch.setattr(llm, "pool", lambda: list(answers))
    monkeypatch.setattr(llm, "_available", lambda n: n in answers)
    monkeypatch.setattr(llm, "_call_pool", call)
    return type("P", (), {"answers": answers, "calls": calls})


def _run(now, runs=10):
    out = []
    for i in range(runs):  # every 30 minutes
        out += llm.brain_check(now + timedelta(minutes=30 * i))
    return out


def test_one_brain_per_run_each_once_a_week(pool):
    assert llm.brain_check(T0) == ["Brain check: direct:a passed"] and pool.calls == ["direct:a"]
    _run(T0)
    assert sorted(pool.calls) == sorted(pool.answers)
    assert _run(T0 + timedelta(days=5)) == [] and len(_run(T0 + timedelta(days=8))) == 4


@pytest.mark.parametrize("bad", ["not json", '{"total": 42, "busier_day": "Tuesday"}', RuntimeError("404 model gone"),
                                 '{"total": 43}', "[1, 2]"])
def test_dead_after_three_failures_over_two_days_and_back_when_it_answers(pool, bad):
    pool.answers["direct:a"] = bad
    _run(T0)
    _run(T0 + timedelta(days=1, hours=1))
    assert not llm.dropped() and not digest.take("evening")
    _run(T0 + timedelta(days=2, hours=2))
    assert llm.dropped() == {"direct:a"} and llm._ranked()[0] == "direct:b"
    notes = digest.take("evening")
    assert len(notes) == 1 and "a failed 3 checks" in notes[0]["text"] and "3 others work" in notes[0]["text"]
    pool.calls.clear()
    assert llm._ask_pool("hi", "s", 10, False) == GOOD and pool.calls == ["direct:b"]
    assert _run(T0 + timedelta(days=4)) == []  # a dropped one is only tested weekly
    pool.answers["direct:a"] = GOOD
    _run(T0 + timedelta(days=9, hours=12))
    assert not llm.dropped() and "works again" in digest.take("evening")[0]["text"]


def test_a_bad_hour_is_not_dead(pool):
    pool.answers["direct:a"] = RuntimeError("429")
    for h in (0, 5, 10, 15):  # pa-test pressed again and again on one day
        llm._record("direct:a", False, 1, T0 + timedelta(hours=h))
    assert not llm.dropped()


def test_the_last_working_brains_are_never_dropped(pool):
    for n in ("direct:a", "direct:b", "direct:c"):
        pool.answers[n] = RuntimeError("down")
    for d in range(4):
        _run(T0 + timedelta(days=d, hours=d))
    assert llm.dropped() == set()  # one works: nobody is dropped (2 working ones have to stay)
    pool.answers["direct:c"] = GOOD
    for d in range(5, 9):
        _run(T0 + timedelta(days=d, hours=d))
    assert llm.dropped() == {"direct:a", "direct:b"}


def test_only_dropped_brains_here_are_still_asked(pool, monkeypatch):
    llm._save_brain("direct:a", {"out": True})
    monkeypatch.setattr(llm, "_available", lambda n: n == "direct:a")
    assert llm._ask_pool("hi", "s", 10, False) == GOOD


def test_order_is_reliability_then_speed_once_there_is_enough_data(pool):
    at = T0.isoformat()
    llm._save_brain("direct:a", {"use": [5, 7], "checks": [[at, True, 1.0]]})
    llm._save_brain("direct:c", {"use": [20, 0], "checks": [[at, True, 9.0]]})
    llm._save_brain("direct:d", {"use": [20, 0], "checks": [[at, True, 2.0]]})
    llm._save_brain("direct:b", {"use": [3, 0], "checks": [[at, True, 0.1]]})  # too little data: keeps its place
    assert llm._ranked() == ["direct:d", "direct:b", "direct:c", "direct:a"]


def test_real_use_is_counted_per_brain(pool):
    pool.answers["direct:a"] = RuntimeError("busy")
    llm._ask_pool("hi", "s", 10, False)
    recs = llm._brains()
    assert recs["direct:a"]["use"] == [0, 1] and recs["direct:b"]["use"] == [1, 0]


def test_a_dropped_brain_is_no_longer_an_engineer_job(pool, monkeypatch):
    from diablo import db, engineer

    monkeypatch.setattr(engineer, "dispatch", lambda: False)
    monkeypatch.setattr(engineer, "_gh", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("offline")))
    with db.connect() as conn:
        db.kv_set(conn, "brain_status", json.dumps({"at": engineer._now().strftime("%Y-%m-%d %H:%M UTC"),
                                                    "direct:a": "FAILED: 404", "direct:b": "FAILED: 404"}))
    llm._save_brain("direct:a", {"out": True})
    engineer.audit([])
    what = " ".join(j["what"] for j in engineer.jobs())
    assert "direct:b" in what and "direct:a" not in what
