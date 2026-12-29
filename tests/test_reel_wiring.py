"""ceo.py uses the reel desk: taps, the approval card, one post a day (the best one), his own video."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import ceo, reel_lab, telegram
from diablo import db as dbmod
from diablo.agents import hookpick, pick, reel_desk
from diablo.production import camera

SCRIPT = {"title": "T", "hook": "Your shop misses calls", "caption": "c", "scenes": [{"narration": "n"}]}


@pytest.fixture
def out(monkeypatch):
    sent = []
    monkeypatch.setattr(telegram, "send", lambda t, **k: sent.append(str(t)))
    return sent


def _reel(i, status="approved"):
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, keyword, script_json, plan_json, updated_at, created_at) VALUES (?,?,?,?,'{}',?,?)",
                   (i, status, "GUIDE", json.dumps(SCRIPT), dbmod.now(), dbmod.now()))


@pytest.fixture
def posts(monkeypatch, out):
    done = []
    evening = ceo._local_now().replace(hour=20, minute=0)  # reels go out between the post time and 23:00
    monkeypatch.setattr(ceo, "_local_now", lambda: evening)
    monkeypatch.setattr(ceo, "_reel_is_due", lambda r, local, force: True)
    monkeypatch.setattr(ceo, "_publish_to_instagram", lambda r: done.append(r["id"]) or (f"IG{r['id']}", "v.mp4"))
    monkeypatch.setattr(ceo, "_post_youtube", lambda *a: None)
    return done


def test_the_best_waiting_reel_goes_first_and_then_nothing_until_tomorrow(posts, monkeypatch):
    for i in (1, 2, 3):
        _reel(i)
    monkeypatch.setattr(pick, "ranked", lambda rows, *a, **k: sorted(rows, key=lambda r: r["id"] != 2))
    ceo._post_due_reel()
    with dbmod.connect() as db:  # three hours later, same day
        dbmod.kv_set(db, "last_post_at", "2026-01-01T00:00:00+00:00")
    ceo._post_due_reel()
    assert posts == [2]


def test_approve_and_post_posts_that_reel(posts):
    for i in (1, 2, 3):
        _reel(i)
    assert ceo.approve_and_post(3)["posted_media_id"] == "IG3" and posts == [3]


def test_a_block_and_a_failing_reel_still_work_as_before(posts, monkeypatch, out):
    _reel(1), _reel(2)
    monkeypatch.setattr(pick, "ranked", lambda rows, *a, **k: list(rows))
    monkeypatch.setattr(ceo, "POST_TRIES", 1)
    monkeypatch.setattr(ceo, "_publish_to_instagram", lambda r: 1 / 0 if r["id"] == 1 else posts.append(2) or ("IG2", "v.mp4"))
    assert ceo._post_due_reel() == "IG2" and "Gave up posting" in out[0]


def test_the_card_shows_three_lines_and_their_buttons(monkeypatch):
    _reel(7, "rendered")
    alts = [{"hook": "A second line"}, {"hook": "A third <line>"}]
    monkeypatch.setattr(hookpick, "offer", lambda rid: alts)
    card = {}
    monkeypatch.setattr(telegram, "send_video", lambda p, cap, buttons=None: card.update(cap=str(cap), buttons=buttons) or "F")
    ceo.send_for_approval(7)
    assert "2. A second line" in card["cap"] and "A third &lt;line&gt;" in card["cap"] and len(card["cap"]) < 1024
    assert [b[1] for b in card["buttons"][1]] == ["rl:hook:7.2", "rl:hook:7.3"]


def test_reel_desk_taps_answer_in_the_studio_chat(monkeypatch, out):
    monkeypatch.setattr(reel_desk, "tap", lambda arg: f"got {arg}")
    a = {"type": "rl", "reel_id": None, "arg": "restore:all"}
    ceo._handle_action(a, [])
    assert out == ["got restore:all"] and ceo.chat_for(a) == "studio"


def test_my_video_is_his_own_reel_and_any_other_video_is_still_a_reference(monkeypatch, out):
    got = []
    monkeypatch.setattr(camera, "intake", lambda fid, cap: got.append(("mine", fid)))
    monkeypatch.setattr(reel_lab, "start", lambda **k: got.append(("lab", k["file_id"])))
    ceo._handle_action({"type": "reel_lab", "file_id": "A", "arg": "my video"}, [])
    ceo._handle_action({"type": "reel_lab", "file_id": "B", "arg": "nice one"}, [])
    assert got == [("mine", "A"), ("lab", "B")]


def test_waiting_reels_are_not_called_late_while_one_a_day_goes_out(monkeypatch, out):
    _reel(1)
    monkeypatch.setattr(ceo, "_slot_for_reel", lambda rid: {"date": "2026-01-01", "slot_time": "09:00"})
    monkeypatch.setattr(pick, "on_pace", lambda *a: True)
    ceo.overdue_alerts()
    assert out == []
    monkeypatch.setattr(pick, "on_pace", lambda *a: False)
    ceo.overdue_alerts()
    assert "over an hour late" in out[0]


def test_a_picked_line_is_made_before_the_make_queue(monkeypatch):
    monkeypatch.setattr(reel_desk, "make_next", lambda: True)
    monkeypatch.setattr(ceo, "daily", lambda **k: pytest.fail("the queue went first"))
    with dbmod.connect() as db:
        dbmod.kv_set(db, "queue", json.dumps(["x"]))
    assert ceo.make_next() is True
    with dbmod.connect() as db:
        assert json.loads(dbmod.kv_get(db, "queue")) == ["x"]
