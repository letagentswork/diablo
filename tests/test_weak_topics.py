"""Kinds of topics that never got 20 views are no longer planned; he is told, and one tap brings them back."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo import digest, llm
from diablo.agents import planner, reel_desk, strategy, weak_topics

AT = datetime.now(timezone.utc)


def _posted(rid, topic, ig, yt, series=None, days=5):
    m = {"views": ig, "fetched_at": AT.isoformat(), **({"youtube": {"views": yt}} if yt is not None else {})}
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, posted_at, plan_json, script_json, insights_json) VALUES (?,?,?,?,?,?)",
                   (rid, "posted", (AT - timedelta(days=days)).isoformat(), json.dumps({"topic": topic, "series": series}), "{}", json.dumps(m)))


def _others():
    for i, w in enumerate(("hotel", "clinic", "salon", "gym", "bakery", "florist", "garage", "school", "dentist"), 50):
        _posted(i, f"Calls for a {w}", 40, 90)


def _dropped():
    with dbmod.connect() as db:
        return weak_topics.dropped(db)


@pytest.mark.parametrize("rows,out", [
    ([(1, 5, 9), (2, 3, 19)], False),              # two reels prove nothing
    ([(1, 5, 9), (2, 3, 19), (3, 0, 4)], True),
    ([(1, 5, 9), (2, 3, 20), (3, 0, 4)], False),   # one reached 20 on YouTube
    ([(1, 5, 9), (2, 3, None), (3, 0, 4)], False), # a missing number is not a low number
])
def test_three_reels_all_under_twenty_on_both(rows, out):
    _others()
    for rid, ig, yt in rows:
        _posted(rid, f"Invoice idea {rid}", ig, yt)
    weak_topics.review(AT)
    assert ("topic:invoice" in _dropped()) is out


def test_too_fresh_reels_are_not_judged():
    _others()
    for rid in (1, 2, 3):
        _posted(rid, "Invoice idea", 1, 1, days=1)
    assert weak_topics.review(AT) is None


def test_what_the_whole_channel_is_about_is_never_dropped():
    for rid in range(1, 7):
        _posted(rid, f"Chatbot number {'abcdefg'[rid]}", 1, 1)
    weak_topics.review(AT)
    assert "topic:chatbot" not in _dropped()


def test_he_is_told_and_one_tap_brings_it_back_for_good():
    _others()
    for rid in (1, 2, 3):
        _posted(rid, "Invoice reminder", 2, 7, series="repo")
    with dbmod.connect() as db:
        planner.ensure_tables(db)
        db.execute("INSERT INTO calendar (date, slot_time, format, status, topic, series) VALUES ('2099-01-02','19:00','reel','planned','Chase an invoice','repo')")
    assert weak_topics.review(AT) == "1 weak topics dropped" and weak_topics.review(AT) is None
    assert _dropped() == {"topic:invoice", "topic:reminder", "series:repo"}
    note = digest.take("evening")[0]["text"]
    assert "(3 reels)" in note and "under 20 views" in note and "Free Repo Friday" in note
    with dbmod.connect() as db:
        r = db.execute("SELECT topic, series FROM calendar").fetchone()
        assert (r["topic"], r["series"]) == (None, None)
        planner.ensure_tables(db)  # tags series on untagged days: not this one again
        assert db.execute("SELECT series FROM calendar").fetchone()[0] is None
    (t,) = digest.take("task")
    assert "can be planned again" in reel_desk.tap(t["buttons"][0][1].split(":", 1)[1])
    assert _dropped() == set() and "already back" in reel_desk.tap(t["buttons"][0][1].split(":", 1)[1])
    assert weak_topics.review(AT + timedelta(days=1)) is None and _dropped() == set()


def _drop(group):
    with dbmod.connect() as db:
        dbmod.kv_set(db, f"topic_drop:{group}", json.dumps({"state": "dropped", "reels": [1, 2, 3], "at": "x"}))


def test_the_planner_skips_them_everywhere(monkeypatch):
    _drop("topic:invoice")
    with dbmod.connect() as db:
        for t, s in (("Invoice chaser", 9), ("Hotel desk", 5)):
            db.execute("INSERT INTO content_map (topic, score, status) VALUES (?,?,'idea')", (t, s))
    seen = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: seen.append(p) or {"reels": [{"n": 1, "topic": "Invoices that chase themselves", "angle": "x"}]})
    slots = [{"date": "2099-01-05", "slot_time": "19:00", "theme": "dark"}, {"date": "2099-01-06", "slot_time": "19:00", "theme": "dark"}]
    planner._fill_topics(slots, 0)
    assert [s.get("topic") for s in slots] == ["Hotel desk", None]
    assert "Never plan topics about: invoice." in seen[0] and "Invoice chaser" not in seen[0]


def test_a_dropped_series_leaves_the_new_month():
    friday = date(2099, 1, 2)
    assert planner._skeleton([friday], 0, [], {})[0].get("series") == "repo"
    _drop("series:repo")
    assert not planner._skeleton([friday], 0, [], {})[0].get("series")


def test_strategy_skips_them_but_his_own_topic_is_always_made(monkeypatch):
    _drop("topic:invoice")
    with dbmod.connect() as db:
        db.execute("INSERT INTO content_map (topic, score, status) VALUES ('Invoice chaser', 9, 'idea')")
        db.execute("INSERT INTO content_map (topic, score, status) VALUES ('Hotel desk', 5, 'idea')")
    seen = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: seen.append(p) or {"topic": "t", "keyword": "GUIDE"})
    strategy.run()
    strategy.run(manual_topic="Invoice reminders for my shop")
    assert "Invoice chaser" not in seen[0] and "Hotel desk" in seen[0] and "Invoice reminders for my shop" in seen[1]
