"""Agents without results for 30 days are put up for a pause, with evidence and one tap (owner's list no. 47)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db, results, team, telegram
from diablo.money import ledger

NOW = datetime(2027, 2, 3, 5, 0, tzinfo=timezone.utc)


def _ago(days):
    return (NOW - timedelta(days=days)).isoformat()


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(telegram, "send", lambda m, buttons=None, **k: out.append((str(m), buttons)))
    from diablo import bus

    with db.connect() as conn:
        bus.ensure_tables(conn)
        for a in team.AGENTS:  # everyone has been here for 60 days
            conn.execute("INSERT INTO goals (week, agent, goal, created_at) VALUES ('2026-W49',?,'x',?)", (a, _ago(60)))
    return out


def _proposed():
    return {json.loads(i["payload"])["agent"]: i for i in ledger.pending_approvals() if i["action"] == results.ACTION}


def _approval(agent, status, days):
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        conn.execute("INSERT INTO approvals (agent, action, title, status, created_at, decided_at) VALUES (?,?,?,?,?,?)",
                     (agent, "x", "x", status, _ago(days), _ago(days)))


def test_only_agents_without_any_result_are_proposed_never_core(sent):
    _approval("carrera", "done", 5)
    _approval("ultima", "done", 45)       # too long ago
    _approval("enzo", "rejected", 5)      # he said no: not a result
    with db.connect() as conn:
        conn.execute("INSERT INTO messages (sender, recipient, subject, status, created_at, done_at) VALUES "
                     "('owner','zonda','q','done',?,?)", (_ago(3), _ago(3)))
    assert results.tick(NOW) and results.tick(NOW) == []  # once a month
    got = _proposed()
    assert {"ultima", "enzo"} <= set(got) and not set(got) & (results.CORE | {"carrera", "zonda"})
    assert "asked you 1 time." in got["enzo"]["detail"] and not sent  # no own message: it waits in the approvals


def test_under_30_days_nothing_is_concluded(sent):
    with db.connect() as conn:
        conn.execute("UPDATE goals SET created_at=? WHERE agent='monza'", (_ago(12),))
        conn.execute("DELETE FROM goals WHERE agent='enzo'")
    lines = results.review(NOW)
    assert "Monza: not enough data yet (12 of 30 days)" in lines and "Enzo: not enough data yet (0 of 30 days)" in lines
    assert not {"monza", "enzo"} & set(_proposed())


def test_pause_and_wake_with_one_tap_each(sent):
    results.review(NOW)
    aid = _proposed()["enzo"]["id"]
    assert "enzo" in team.enabled() and "Done" in team.handle_tap("ap", str(aid))
    assert "enzo" not in team.enabled() and sent[-1][1] == [[("▶️ Wake Enzo", "dg:wake:enzo")]]
    assert team.handle_command("team", "") == "" and sent[-1][1] == [[("▶️ Wake Enzo", "dg:wake:enzo")]]
    assert "back at work" in team.handle_tap("dg", "wake:enzo") and "enzo" in team.enabled()
    assert "already working" in team.handle_tap("dg", "wake:enzo")


def test_a_no_is_respected_for_90_days_and_nobody_is_asked_twice(sent):
    results.review(NOW)
    n = len(ledger.pending_approvals())
    results.review(NOW)
    assert len(ledger.pending_approvals()) == n
    ledger.decide(_proposed()["enzo"]["id"], False)
    now = datetime.now(timezone.utc)
    assert results._asked("enzo", now + timedelta(days=60)) and not results._asked("enzo", now + timedelta(days=100))


def test_core_agents_can_not_be_paused_even_by_mistake(sent):
    aid = ledger.queue_approval("diablo", results.ACTION, "Pause Valkyrie?", "", {"agent": "valkyrie"})
    assert ledger.decide(aid, True) == "failed" and "valkyrie" in team.enabled()


def test_a_paused_agents_waiting_items_still_work(sent, monkeypatch):
    with db.connect() as conn:
        db.kv_set(conn, "agent_paused:zonda", db.now())
    loaded = []
    monkeypatch.setattr(team, "load", lambda n: loaded.append(n))
    team.handle_tap("dg", "review")
    assert "zonda" in loaded


def test_every_query_fits_the_real_tables(sent):
    """Make each agent's own tables, then run every count: a wrong column would hide a result for ever."""
    from diablo.agents import enzo
    from diablo.growth import community, huayra, seo, veyron, zonda
    from diablo.money import carrera, monza, ultima

    with db.connect() as conn:
        for mod in (enzo, community, huayra, seo, veyron, zonda, carrera, monza, ultima):
            mod.ensure_tables(conn)
        for sqls in (results.EVERYONE, *results.OWN.values()):
            for sql in sqls.values():
                assert conn.execute(sql, {"a": "x", "s": _ago(30)}).fetchone()[0] is not None
