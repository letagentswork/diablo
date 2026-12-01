"""Offline tests for the analytics agent and learning loop."""
import json
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo import llm, meta
from diablo import publish as publish_pkg
from diablo.agents import analytics
from diablo.publish import instagram


def _ago(**kw) -> str:
    return (datetime.now(timezone.utc) - timedelta(**kw)).isoformat(timespec="seconds")


def _reel(db, rid, posted_at, theme="light", hook_type="result_first", insights=None, yt=None, topic=None):
    db.execute(
        """INSERT INTO reels (id, keyword, status, plan_json, script_json, production_json, ig_media_id,
                              yt_video_id, posted_at, insights_json, created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
        (rid, "KW", "posted",
         json.dumps({"topic": topic or f"AI agent topic {rid}", "angle": "build", "preferred_hook_type": hook_type}),
         json.dumps({"hook": f"Hook {rid}", "scenes": [{"narration": "one two three"}, {"narration": "four five"}]}),
         json.dumps({"theme": theme, "visuals": ["terminal", "flow"], "duration": 44.2}),
         f"IG{rid}", yt, posted_at, json.dumps(insights) if insights else None, dbmod.now()),
    )


def _m(views, watch_ms=5000, shares=0, saved=0, comments=0):
    return {"views": views, "reach": views // 2, "saved": saved, "shares": shares, "comments": comments,
            "likes": 1, "ig_reels_avg_watch_time": watch_ms, "fetched_at": _ago(hours=1)}


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("META_USER_TOKEN", "tok")
    monkeypatch.setitem(sys.modules, "diablo.publish.youtube", None)  # YouTube module absent by default
    monkeypatch.delattr(publish_pkg, "youtube", raising=False)
    monkeypatch.setattr(meta, "get", lambda path, params=None, **k: {"permalink": f"https://instagram.com/reel/{path}/"})


def test_score_aligns_with_hooktest_plus_comments():
    m = {"views": 1000, "ig_reels_avg_watch_time": 5000, "shares": 2, "saved": 3, "comments": 4}
    assert analytics.score(m) == 1000 * 1.5 + 40 + 30 + 20
    assert analytics.score({**m, "youtube": {"views": 100, "comments": 1}}) == 1100 * 1.5 + 40 + 30 + 25
    assert analytics.score({}) == 0


def test_collect_fetches_due_reels_and_merges_youtube(monkeypatch):
    with dbmod.connect() as db:
        _reel(db, 1, _ago(hours=30), yt="yt1")                      # never fetched -> fetch
        _reel(db, 2, _ago(hours=1))                                 # too young -> skip
        _reel(db, 3, _ago(days=3), insights={**_m(10), "fetched_at": _ago(hours=2), "permalink": "P"})  # fresh -> skip
        _reel(db, 4, _ago(days=3), insights={**_m(10), "fetched_at": _ago(hours=25), "permalink": "P4"})  # stale -> fetch
        _reel(db, 5, _ago(days=20), insights={**_m(10), "fetched_at": _ago(days=12)})  # past window, final done -> skip
    monkeypatch.setattr(instagram, "reel_insights", lambda mid: {"views": 500, "reach": 300, "ig_reels_avg_watch_time": 4000})
    yt = types.ModuleType("diablo.publish.youtube")
    yt.video_stats = lambda ids: {i: {"viewCount": "70", "likeCount": "5", "commentCount": "2"} for i in ids}
    monkeypatch.setitem(sys.modules, "diablo.publish.youtube", yt)
    monkeypatch.setattr(publish_pkg, "youtube", yt, raising=False)

    out = analytics.collect()
    assert sorted(u["reel_id"] for u in out) == [1, 4]
    with dbmod.connect() as db:
        m1 = json.loads(db.execute("SELECT insights_json FROM reels WHERE id=1").fetchone()[0])
        m4 = json.loads(db.execute("SELECT insights_json FROM reels WHERE id=4").fetchone()[0])
        hist = db.execute("SELECT reel_id, platform FROM metrics_history ORDER BY id").fetchall()
    assert m1["youtube"] == {"views": 70, "likes": 5, "comments": 2} and m1["fetched_at"]
    assert m4["permalink"] == "P4"  # cached permalink survives a refresh
    assert [tuple(h) for h in hist] == [(1, "instagram"), (1, "youtube"), (4, "instagram")]


def test_collect_survives_missing_youtube_and_failures(monkeypatch):
    with dbmod.connect() as db:
        _reel(db, 1, _ago(hours=30), yt="yt1")
        _reel(db, 2, _ago(hours=30))

    def ins(mid):
        if mid == "IG2":
            raise meta.GraphError(400, {"error": {"message": "gone"}})
        return {"views": 5}
    monkeypatch.setattr(instagram, "reel_insights", ins)
    out = analytics.collect()
    assert [u["reel_id"] for u in out] == [1] and "youtube" not in out[0]["metrics"]


def test_no_llm_call_with_fewer_than_three_reels(monkeypatch):
    with dbmod.connect() as db:
        _reel(db, 1, _ago(days=3), insights=_m(100))
        _reel(db, 2, _ago(days=3), insights=_m(200))
        _reel(db, 3, _ago(hours=5), insights=_m(900))  # not 48h old yet
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("LLM must not be called"))
    assert analytics.learn() == []


def test_learn_passes_real_numbers_dedupes_and_stores(monkeypatch):
    with dbmod.connect() as db:
        _reel(db, 1, _ago(days=5), theme="light", insights=_m(5000, shares=30))
        _reel(db, 2, _ago(days=4), theme="dark", hook_type="pain_first", insights=_m(800))
        _reel(db, 3, _ago(days=3), theme="dark", insights=_m(1200))
        db.execute("INSERT INTO lessons (lesson, created_at) VALUES (?,?)",
                   ("Result-first hooks beat pain-first hooks.", dbmod.now()))
    seen = {}

    def fake(prompt, **k):
        seen["prompt"], seen["tier"] = prompt, k.get("tier")
        return {"lessons": [
            {"lesson": "Result first hooks beat pain first hooks!", "evidence": "dup", "example_reel_id": 1},
            {"lesson": "Light theme reels get more shares; post the next two in light.", "evidence": "reel 1: 30 shares vs 0",
             "example_reel_id": 99},
            {"lesson": "Keep reels near 44 seconds.", "evidence": "all 44s", "example_reel_id": 3},
            {"lesson": "Fourth lesson is dropped.", "evidence": "x", "example_reel_id": 1},
        ]}
    monkeypatch.setattr(llm, "ask_json", fake)
    added = analytics.learn()
    assert seen["tier"] == "smart"
    assert "views 5000" in seen["prompt"] and "[TOP] reel 1" in seen["prompt"] and "[BOTTOM] reel 2" in seen["prompt"]
    assert '"light"' in seen["prompt"] and '"dark"' in seen["prompt"]
    assert len(added) == 2 and "evidence: reel 1" in added[0]
    with dbmod.connect() as db:
        rows = db.execute("SELECT lesson, reel_id FROM lessons WHERE reel_id IS NOT NULL ORDER BY id").fetchall()
    assert [r["reel_id"] for r in rows] == [1, 3]  # unknown id 99 falls back to the best reel
    # Same reels again: no second LLM call.
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: pytest.fail("no new data"))
    assert analytics.learn() == []


def test_ratio_and_topic_boosts():
    with dbmod.connect() as db:
        _reel(db, 1, _ago(days=6), insights=_m(1000), topic="Gmail inbox agent")
        _reel(db, 2, _ago(days=5), insights=_m(1000), topic="Calendar agent")
        _reel(db, 3, _ago(days=4), hook_type="contrarian", insights=_m(5000), topic="Gmail invoice agent")
    perf = {r["id"]: r for r in analytics.performance()}
    assert perf[2]["ratio"] == 1.0 and perf[3]["ratio"] == 5.0
    b = analytics.topic_boosts()
    assert b["topics"][0]["reel_id"] == 3 and b["hook_types"]["contrarian"] == 5.0
    assert b["reels_judged"] == 3


def test_weekly_report_empty_account():
    text = analytics.weekly_report()
    assert "0 reel(s) posted" in text and "Nothing posted" in text and "Suggestion" in text
    assert "*" not in text and "_" not in text  # Markdown-free


def test_weekly_report_with_data_and_cached_permalink(monkeypatch):
    calls = []
    monkeypatch.setattr(meta, "get", lambda path, params=None, **k: calls.append(path) or {"permalink": f"https://ig/{path}"})
    with dbmod.connect() as db:
        _reel(db, 1, _ago(days=2), theme="light", insights=_m(4000, shares=10, saved=5, comments=3))
        _reel(db, 2, _ago(days=3), theme="dark", insights=_m(300))
        _reel(db, 3, _ago(days=30), theme="dark", insights=_m(900))  # older: only in theme averages
        db.execute("INSERT INTO lessons (lesson, created_at) VALUES (?,?)", ("Light wins (evidence: reel 1)", dbmod.now()))
    text = analytics.weekly_report()
    assert "2 reel(s) posted" in text and "Views 4,300" in text and "Shares 10" in text
    assert "https://ig/IG1" in text and "https://ig/IG2" in text
    assert "light: 1 reel(s)" in text and "dark: 2 reel(s)" in text and "Light wins" in text
    analytics.weekly_report()
    assert sorted(calls) == ["IG1", "IG2"]  # permalinks cached after first fetch
