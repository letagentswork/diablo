"""One strong reel a day: which waiting reel goes out, and when."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from diablo import db as dbmod
from diablo.agents import patterns, pick, planner

AT = datetime(2026, 12, 29, 12, 0, tzinfo=timezone.utc)
IST = ZoneInfo("Asia/Kolkata")


def _row(rid, hook="Stop typing every reply", topic="Replies on whatsapp", series=None, hook_type="how_to", days=1, **k):
    return {"id": rid, "plan_json": json.dumps({"topic": topic, "series": series, "preferred_hook_type": hook_type}),
            "script_json": json.dumps({"hook": hook}), "created_at": (AT - timedelta(days=days)).isoformat(), "posted_at": None, **k}


def _perf(rid, ig, yt, topic, hook_type="how_to", series=None):
    return {"id": rid, "topic": topic, "hook_type": hook_type, "series": series,
            "metrics": {"views": ig, "youtube": {"views": yt}}}


def test_a_stronger_opening_line_beats_an_older_reel():
    old, strong = _row(1, "In this video we look at a tool for many different things"), _row(2, "You lose 3 bookings a night")
    assert pick.best_waiting([old, strong], at=AT)["id"] == 2
    assert pick.best_waiting([], at=AT) is None


def test_same_points_oldest_first():
    assert [r["id"] for r in pick.ranked([_row(5), _row(3), _row(4)], at=AT)] == [3, 4, 5]


def test_what_did_well_for_us_counts_only_with_enough_reels():
    perf = [_perf(i, 10, 30, f"plain thing {i}", "list") for i in range(1, 6)]
    two = perf + [_perf(i, 100, 300, "invoice reminders", "question") for i in (6, 7)]
    assert "hook:question" not in pick.group_ratios(two)  # 2 reels prove nothing
    three = two + [_perf(8, 90, 310, "invoice reminders", "question")]
    ratios = pick.group_ratios(three)
    assert ratios["hook:question"] > 2 and ratios["topic:invoice"] > 2
    rows = [_row(20, hook_type="list", topic="something else"), _row(21, hook_type="question", topic="invoice chasing")]
    assert pick.best_waiting(rows, three, at=AT)["id"] == 21


def test_missing_youtube_numbers_are_not_zero():
    perf = [{**_perf(i, 10, None, "invoice", "question"), "metrics": {"views": 10}} for i in range(3)]
    assert pick.group_ratios(perf)["hook:question"] == 1.0


def test_fresh_and_different_beats_stale_and_the_same_again():
    assert pick.best_waiting([_row(1, days=40), _row(2, days=2)], at=AT)["id"] == 2
    recent = [_row(9, topic="Hotel booking calls", series="built", hook_type="question")]
    same = _row(1, topic="Hotel booking messages", series="built", hook_type="question")
    other = _row(2, topic="Shop stock lists", series="pipelines", hook_type="list")
    assert pick.best_waiting([same, other], recent=recent, at=AT)["id"] == 2


def test_reasons_are_plain_words():
    pts, why = pick.score(patterns.facts(_row(1, "You lose 3 bookings a night")), {}, [], AT)
    assert pts == 3 and why == ["short opening line", "a number in the opening line", "speaks to the viewer"]


def test_queue_reads_our_own_reels_and_never_blocks_posting(monkeypatch):
    rows = [_row(1, "In this video we test it"), _row(2, "You lose 3 bookings a night")]
    assert [r["id"] for r in pick.queue(rows)] == [2, 1]
    monkeypatch.setattr(pick.analytics, "performance", lambda **k: 1 / 0)
    assert [r["id"] for r in pick.queue(rows)] == [1, 2]


def _posted(rid, at, parent=None, status="posted"):
    with dbmod.connect() as db:
        if "parent_id" not in {r[1] for r in db.execute("PRAGMA table_info(reels)")}:
            db.execute("ALTER TABLE reels ADD COLUMN parent_id INTEGER")
        db.execute("INSERT INTO reels (id, status, posted_at, parent_id) VALUES (?,?,?,?)", (rid, status, at, parent))


def test_one_a_day_trials_not_counted_youtube_only_counted():
    local = datetime(2026, 12, 29, 20, 0, tzinfo=IST)
    assert pick.may_post(local)
    _posted(1, "2026-12-28T17:00:00+00:00")  # 22:30 the evening before
    _posted(2, "2026-12-29T09:00:00+00:00", parent=1, status="trial_posted")
    assert pick.posted_today(local) == 0 and pick.may_post(local)
    with dbmod.connect() as db:
        dbmod.kv_set(db, "elsewhere:7", "2026-12-29T09:00:00+00:00")  # Instagram paused: YouTube got it today
    assert pick.posted_today(local) == 1 and not pick.may_post(local)
    _posted(7, "2026-12-29T12:00:00+00:00")
    assert pick.posted_today(local) == 1  # the same reel, once


@pytest.mark.parametrize("hour,ok", [(0, False), (12, False), (13, True), (22, True), (23, False)])
def test_a_waiting_pile_only_moves_between_post_time_and_eleven(hour, ok):
    with dbmod.connect() as db:
        planner.ensure_tables(db)
        db.execute("INSERT INTO calendar (date, slot_time, format) VALUES ('2026-12-29', '13:00', 'reel')")
    assert pick.may_post(datetime(2026, 12, 29, hour, 30, tzinfo=IST)) is ok


def test_health_check_knows_a_pile_from_a_fault():
    from diablo.agents import valkyrie

    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (status, updated_at) VALUES ('approved', '2026-12-20T10:00:00+00:00')")
    assert valkyrie.check_posting(AT)[0]["status"] == "red"
    with dbmod.connect() as db:
        dbmod.kv_set(db, "last_post_at", (AT - timedelta(hours=20)).isoformat())
    c = valkyrie.check_posting(AT)[0]
    assert c["status"] == "green" and "1 more waiting" in c["detail"]
