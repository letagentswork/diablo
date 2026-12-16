"""Diablo's team: digest taps and resilient agent calls."""
import types

from diablo import db as dbmod
from diablo import team, telegram
from diablo.money import ledger


def test_digest_and_taps(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append((text, buttons)))
    monkeypatch.setattr(team, "enabled", lambda: [])
    ran = []
    ledger.register_action("t.go")(lambda p: ran.append(p["n"]))
    a = ledger.queue_approval("ultima", "t.go", "Launch kit", payload={"n": 1})
    ledger.queue_approval("carrera", "t.go", "Pitch X", payload={"n": 2})
    assert team.send_digest() == 2 and "Approve all" in sent[-1][1][0][0][0]
    assert team.send_digest() == 0  # same items: not sent twice
    team.handle_tap("dg", "review")
    assert sent[-1][1][0][0][1].startswith("ap:")
    assert team.handle_tap("rj", str(a)) == "❌ Skipped. Launch kit"
    assert team.handle_tap("dg", "all").startswith("✅ Approved 1") and ran == [2]


def test_broken_agent_does_not_stop_others(monkeypatch, tmp_path):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")  # never the real memory (its watchdog notes leak in)
    good = types.SimpleNamespace(tick=lambda: ["ok"], morning=lambda: "Good: fine",
                                 sheet_tab=lambda: ("T", ["A"], [[1], [None]]))
    bad = types.SimpleNamespace(tick=lambda: 1 / 0, morning=lambda: 1 / 0)
    monkeypatch.setattr(team, "enabled", lambda: ["a", "b"])
    monkeypatch.setattr(team, "load", lambda n: good if n == "a" else bad)
    assert team.tick_all() == ["ok"]
    assert team.morning_lines() == ["• Good: fine"]
    assert team.sheet_tabs() == {"T": [["A"], [1], [""]]}


def test_time_budget_rotates(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    ran = []
    mods = {n: types.SimpleNamespace(tick=lambda n=n: ran.append(n) or []) for n in ("a", "b", "valkyrie")}
    monkeypatch.setattr(team, "enabled", lambda: ["a", "b", "valkyrie"])
    monkeypatch.setattr(team, "load", lambda n: mods[n])
    team.tick_all(budget_s=-1)          # budget gone at once: only the doctor runs
    assert ran == ["valkyrie"]
    ran.clear()
    team.tick_all(budget_s=100)         # skipped ones go first next time
    assert ran == ["a", "b", "valkyrie"]


def test_agents_talk_through_the_bus(tmp_path, monkeypatch):
    from diablo import bus
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    ultima = types.SimpleNamespace(on_message=lambda m: {"text": f"kit for {m['payload']['topic']}"})
    senna = types.SimpleNamespace(on_message=lambda m: None)
    monkeypatch.setattr(team, "enabled", lambda: ["ultima", "senna"])
    monkeypatch.setattr(team, "load", lambda n: {"ultima": ultima, "senna": senna}[n])
    mid = bus.post("senna", "ultima", "Build a kit", payload={"topic": "email agents"})
    assert team.deliver_all() == 2           # Ultima answers, Senna reads the reply in the same pass
    t = bus.thread(mid)
    assert [m["status"] for m in t] == ["done", "done"]
    assert t[1]["parent_id"] == mid and t[1]["body"] == "kit for email agents" and t[1]["recipient"] == "senna"


def test_stuck_agent_is_stopped(monkeypatch):
    import time as _t
    slow = types.SimpleNamespace(tick=lambda: _t.sleep(5) or ["never"])
    monkeypatch.setattr(team, "load", lambda n: slow)
    t0 = _t.monotonic()
    assert team._call("slow", "tick", limit_s=1) is None
    assert _t.monotonic() - t0 < 3


def test_llm_cooldown_fails_fast(monkeypatch):
    import time as _t

    from diablo import llm
    monkeypatch.setattr(llm, "_cooldown_until", _t.time() + 60)
    import pytest
    with pytest.raises(RuntimeError):
        llm._check_cooldown()
