"""Out-of-date waiting reels: proposed once a week, retired only on his tap, and every one can come back."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo import digest, telegram
from diablo.agents import pick, planner, reel_desk, retire
from diablo.production import carousel

AT = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)
DAY = date(2026, 12, 29)


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None, **k: out.append((str(text), buttons)) or {})
    return out


def _row(text="A plain topic", days=3, rid=1, status="approved"):
    return {"id": rid, "status": status, "plan_json": json.dumps({"topic": text}),
            "script_json": json.dumps({"title": f"Title {rid}", "hook": "Hook", "scenes": [{"narration": "One line."}]}),
            "created_at": (AT - timedelta(days=days)).isoformat(timespec="seconds")}


def _add(**k):
    r = _row(**k)
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, plan_json, script_json, created_at) VALUES (:id,:status,:plan_json,:script_json,:created_at)", r)


@pytest.mark.parametrize("text,days,why", [
    ("Replies that send themselves", 3, None),
    ("Your Christmas orders on autopilot", 10, "Christmas"),
    ("New Year bookings for your salon", 3, None),          # still to come
    ("A holiday reply for your shop", 3, None),             # not the festival Holi
    ("The offer that ends 12 Dec", 20, "12 Dec"),
    ("The offer that ends January 5", 5, None),
    ("The 2026 way to answer calls", 5, None),               # still this year
    ("The one tool you need this week", 9, "this week"),
    ("The one tool you need this week", 3, None),
    ("A lab just released a free model", 10, None),
    ("A lab just released a free model", 25, "news from 25 days"),
    ("A plain topic", 31, "made 31 days ago"),
])
def test_what_counts_as_out_of_date(text, days, why):
    got = retire.dated(_row(text, days), DAY)
    assert (why in got) if why else got is None


def test_last_years_trends():
    assert "2026" in retire.dated(_row("Top 2026 trends", 10), date(2027, 1, 4))
    assert retire.dated(_row("A clinic open since 2019", 10), date(2027, 1, 4)) is None


def test_proposed_once_a_week_and_nothing_changes_without_a_tap():
    _add(rid=1, days=40)
    _add(rid=2, text="Christmas orders", days=8, status="awaiting_approval")
    _add(rid=3)
    _add(rid=4, days=60, status="posted")
    assert retire.propose(AT) == "2 out-of-date reels proposed"
    assert retire.propose(AT) is None
    t = digest.take("task")
    assert len(t) == 1 and t[0]["text"].startswith("2 waiting reels are out of date") and t[0]["buttons"][0][0] == "Retire these 2"
    assert all(len(d.encode()) <= 64 for _, d in t[0]["buttons"])
    with dbmod.connect() as db:
        assert {r[0] for r in db.execute("SELECT status FROM reels")} == {"approved", "awaiting_approval", "posted"}


def test_nothing_old_means_silence():
    _add(rid=1)
    assert retire.propose(AT) is None and digest.take("task") == []


def test_retire_then_undo_restores_everything(sent):
    _add(rid=1, days=40)
    _add(rid=2, days=40, status="awaiting_approval")
    _add(rid=3, days=40)
    with dbmod.connect() as db:
        carousel.ensure_tables(db)
        planner.ensure_tables(db)
        db.execute("INSERT INTO extras (id, reel_id, kind, status) VALUES (7, 1, 'story', 'approved')")
        db.execute("INSERT INTO extras (id, reel_id, kind, status) VALUES (8, 1, 'carousel', 'posted')")
        db.execute("INSERT INTO calendar (date, slot_time, format, status, reel_id) VALUES ('2026-12-10','19:00','reel','approved',1)")
    retire.propose(AT)
    batch = digest.take("task")[0]["buttons"][0][1].split(":", 1)[1]
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status='posted' WHERE id=3")  # went out before he tapped
    assert planner.reels_waiting() == 2
    assert reel_desk.tap(batch) is None
    assert "Retired 2 reels" in sent[-1][0] and planner.reels_waiting() == 0
    planner.sync_statuses(AT)
    with dbmod.connect() as db:
        assert dict(db.execute("SELECT id, status FROM reels").fetchall()) == {1: "retired", 2: "retired", 3: "posted"}
        assert dict(db.execute("SELECT id, status FROM extras").fetchall()) == {7: "retired", 8: "posted"}
        assert db.execute("SELECT status FROM calendar").fetchone()[0] == "skipped"
    undo = sent[-1][1][0][0][1]
    assert "2 reels are back" in reel_desk.tap(undo.split(":", 1)[1])
    with dbmod.connect() as db:
        assert dict(db.execute("SELECT id, status FROM reels").fetchall()) == {1: "approved", 2: "awaiting_approval", 3: "posted"}
        assert dict(db.execute("SELECT id, status FROM extras").fetchall()) == {7: "approved", 8: "posted"}
        assert db.execute("SELECT status FROM calendar").fetchone()[0] == "approved"
    assert retire.propose(AT + timedelta(days=7)) is None  # brought back = not suggested again
    assert reel_desk.tap(batch) == "Nothing left to retire on that list."


def test_keep_one_from_the_list(sent):
    _add(rid=1, days=40)
    _add(rid=2, days=40)
    retire.propose(AT)
    batch = f"{AT:%G%V}"
    assert retire.show(batch) is None
    text, buttons = sent[-1]
    assert "#1 Title 1: made 40 days ago" in text and buttons[1][0] == ("Keep #1", "rl:keep:1")
    assert "stays" in reel_desk.tap("keep:1")
    retire.retire(batch)
    with dbmod.connect() as db:
        assert dict(db.execute("SELECT id, status FROM reels").fetchall()) == {1: "approved", 2: "retired"}
    assert retire.propose(AT + timedelta(days=7)) is None  # 1 was kept, 2 is retired


def test_an_out_of_date_reel_goes_to_the_back_of_the_queue():
    rows = [_row("Christmas orders", 6, 1), _row("Plain topic", 6, 2)]
    assert pick.best_waiting(rows, at=AT)["id"] == 2


def test_unknown_button_and_a_failing_part(monkeypatch):
    assert "older version" in reel_desk.tap("nope:1")
    monkeypatch.setattr(reel_desk, "TICKS", [("retire", "missing"), ("retire", "propose")])
    _add(rid=1, days=400)
    assert reel_desk.tick() == ["1 out-of-date reels proposed"]
