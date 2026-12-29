"""Three opening lines on the approval card: a tap remakes that reel with the new line and brings it back for approval."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import ceo, llm, telegram
from diablo import db as dbmod
from diablo.agents import hookpick, reel_desk
from diablo.production import produce

ALTS = [{"angle": "pain_first", "hook": "Missed calls cost you bookings", "narration": "Missed calls cost you bookings.",
         "on_screen_text": "Missed calls"},
        {"angle": "contrarian", "hook": "Stop answering the phone yourself", "narration": "Stop answering the phone yourself.",
         "on_screen_text": "Stop answering"}]


@pytest.fixture(autouse=True)
def world(monkeypatch):
    w = {"sent": [], "cards": [], "made": []}
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None, **k: w["sent"].append(str(text)) or {})
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: json.loads(json.dumps(ALTS)))
    monkeypatch.setattr(ceo, "start_make_now", lambda: True)
    monkeypatch.setattr(produce, "produce", lambda rid: w["made"].append(rid))
    monkeypatch.setattr(ceo, "send_for_approval", lambda rid: w["cards"].append(rid))
    script = {"title": "T", "hook": "This agent answers 24 calls", "scenes": [
        {"narration": "This agent answers 24 calls.", "on_screen_text": "24 calls", "accent": ["24"], "visual": {"type": "flow"}, "delivery": "calm"},
        {"narration": "It picks up at once.", "on_screen_text": "Picks up", "visual": {"type": "terminal"}}]}
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, script_json) VALUES (5, 'awaiting_approval', ?)", (json.dumps(script),))
    return w


def _reel():
    with dbmod.connect() as db:
        r = db.execute("SELECT status, script_json FROM reels WHERE id=5").fetchone()
        return r["status"], json.loads(r["script_json"]), hookpick._row(db, 5)


def test_card_shows_two_more_lines_and_asks_the_brain_once(monkeypatch):
    alts = hookpick.offer(5)
    assert hookpick.lines(alts)[1:] == ["2. Missed calls cost you bookings", "3. Stop answering the phone yourself"]
    assert hookpick.buttons(5, alts) == [[("🪝 Use line 2", "rl:hook:5.2"), ("🪝 Use line 3", "rl:hook:5.3")]]
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("asked twice"))
    assert hookpick.offer(5) == alts


def test_no_brain_means_a_normal_card(monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: 1 / 0)
    assert hookpick.offer(5) == [] and hookpick.lines([]) == [] and hookpick.buttons(5, []) == []


def test_lines_with_new_numbers_repeats_or_too_long_are_dropped():
    script = _reel()[1]
    base = {"narration": "x", "on_screen_text": "x"}
    assert hookpick.usable({**base, "hook": "It saves 90 hours"}, script, set()) is None  # the video never says 90
    assert hookpick.usable({**base, "hook": "24 calls, no staff"}, script, set())
    assert hookpick.usable({**base, "hook": "Same"}, script, {"same"}) is None
    assert hookpick.usable({**base, "hook": "word " * 15}, script, set()) is None
    assert hookpick.usable("nonsense", script, set()) is None


def test_a_tap_holds_the_old_cut_then_remakes_only_the_first_scene(world):
    hookpick.offer(5)
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status='approved' WHERE id=5")
    out = reel_desk.tap("hook:5.3")
    assert "Stop answering the phone yourself" in out and "comes back for your OK" in out
    assert _reel()[0] == "awaiting_approval"  # can't post meanwhile
    assert "already being remade" in reel_desk.tap("hook:5.2")
    assert hookpick.remake_next() and world["made"] == [5] and world["cards"] == [5]
    _, script, row = _reel()
    first = script["scenes"][0]
    assert script["hook"] == "Stop answering the phone yourself" and first["narration"].startswith("Stop answering")
    assert first["visual"] == {"type": "flow"} and first["delivery"] == "calm" and first["accent"] == ["answering"]
    assert script["scenes"][1]["narration"] == "It picks up at once." and row["state"] == "used"
    assert not hookpick.remake_next() and hookpick.offer(5) == []
    assert "already has a new first line" in reel_desk.tap("hook:5.2")


def test_a_failed_remake_leaves_everything_as_it_was(world, monkeypatch):
    before = _reel()[1]
    hookpick.offer(5)
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status='approved' WHERE id=5")
    hookpick.choose("5.2")
    monkeypatch.setattr(produce, "produce", lambda rid: 1 / 0)
    assert hookpick.remake_next()
    status, script, row = _reel()
    assert status == "approved" and script == before and row["state"] == "failed"
    assert "unchanged and still approved" in world["sent"][-1] and world["cards"] == []


def test_a_reel_that_went_out_meanwhile_is_not_sent_round_again(world, monkeypatch):
    def slow(rid):
        with dbmod.connect() as db:
            db.execute("UPDATE reels SET status='posted' WHERE id=5")

    hookpick.offer(5)
    hookpick.choose("5.2")
    monkeypatch.setattr(produce, "produce", slow)
    assert hookpick.remake_next() and world["cards"] == [] and _reel()[0] == "posted"


def test_a_run_that_died_is_picked_up_later(monkeypatch):
    hookpick.offer(5)
    hookpick.choose("5.2")
    with dbmod.connect() as db:
        row = {**hookpick._row(db, 5), "state": "making", "at": dbmod.now()}
        hookpick._put(db, 5, row)
    assert not hookpick.remake_next()
    assert hookpick.remake_next(datetime.now(timezone.utc) + timedelta(hours=3))


@pytest.mark.parametrize("status,says", [("posted", "can't be changed"), ("retired", "can't be changed")])
def test_too_late_to_change(status, says):
    hookpick.offer(5)
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status=? WHERE id=5", (status,))
    assert says in hookpick.choose("5.2")
    assert "don't know that line" in hookpick.choose("5.9") and "don't know" in hookpick.choose("x")
