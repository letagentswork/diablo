"""Offline tests for trial-reel hook testing and the Instagram publisher."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo import llm
from diablo.agents import hooktest
from diablo.publish import instagram


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    for k, v in {"IG_USER_ID": "1784", "META_USER_TOKEN": "tok"}.items():
        monkeypatch.setenv(k, v)
    with dbmod.connect() as db:
        db.execute(
            "INSERT INTO reels (id, topic_id, keyword, status, plan_json, script_json, created_at) VALUES (1,1,'BOOKIT','scripted',?,?,?)",
            (json.dumps({"topic": "AI agent books meetings", "preferred_hook_type": "result_first"}),
             json.dumps({"hook": "Steal my meeting agent", "caption": "Comment BOOKIT",
                         "scenes": [{"narration": "Steal my meeting agent", "visual": "calendar fills", "on_screen_text": "x"},
                                    {"narration": "Step one", "visual": "n8n canvas", "on_screen_text": "y"}]}),
             dbmod.now()),
        )


def test_plan_variants_replaces_only_first_scene(monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: [
        {"angle": "contrarian", "hook": "Stop booking calls yourself", "narration": "Stop booking calls yourself.",
         "visual": "phone ringing explodes", "on_screen_text": "Stop booking"},
        {"angle": "pain_first", "hook": "You lose leads every night", "narration": "You lose leads every night.",
         "visual": "inbox counter climbs", "on_screen_text": "Lost leads"},
    ])
    ids = hooktest.plan_variants(1, n=2)
    assert len(ids) == 2
    with dbmod.connect() as db:
        v = db.execute("SELECT * FROM reels WHERE id=?", (ids[0],)).fetchone()
        s = json.loads(v["script_json"])
        assert v["parent_id"] == 1 and v["variant_angle"] == "contrarian"
        assert s["scenes"][0]["narration"] == "Stop booking calls yourself."
        assert s["scenes"][1]["narration"] == "Step one"  # rest unchanged


def test_trial_container_uses_trial_params_and_no_feed_share(monkeypatch):
    sent = {}

    class R:
        status_code = 200
        def json(self): return {"id": "C1", "uri": "https://rupload.facebook.com/ig-api-upload/v27.0/C1"}

    monkeypatch.setattr(instagram.requests, "post", lambda url, data=None, timeout=0, **k: sent.update(url=url, data=data) or R())
    out = instagram.create_reel_container("hi", trial="MANUAL")
    assert out["id"] == "C1"
    assert sent["url"].endswith("/1784/media")
    assert json.loads(sent["data"]["trial_params"]) == {"graduation_strategy": "MANUAL"}
    assert "share_to_feed" not in sent["data"] and sent["data"]["upload_type"] == "resumable"
    with pytest.raises(ValueError):
        instagram.create_reel_container("hi", trial="AUTO")


def test_evaluate_picks_winner_and_records_lesson(monkeypatch):
    posted = (datetime.now(timezone.utc) - timedelta(hours=60)).isoformat()
    with dbmod.connect() as db:
        for vid, angle, media in [(2, "contrarian", "M2"), (3, "pain_first", "M3")]:
            db.execute(
                """INSERT INTO reels (id, topic_id, keyword, status, plan_json, script_json, parent_id, variant_hook,
                   variant_angle, ig_media_id, posted_at, created_at) VALUES (?,1,'BOOKIT','trial_posted',?,?,1,?,?,?,?,?)""",
                (vid, json.dumps({"topic": "AI agent books meetings"}), "{}", f"hook {angle}", angle, media, posted, dbmod.now()),
            )
    metrics = {"M2": {"views": 4000, "ig_reels_avg_watch_time": 9000, "shares": 30, "saved": 50},
               "M3": {"views": 1500, "ig_reels_avg_watch_time": 5000, "shares": 5, "saved": 10}}
    monkeypatch.setattr(instagram, "reel_insights", lambda m: metrics[m])

    report = hooktest.evaluate(1)
    assert report["status"] == "winner" and report["winner"]["id"] == 2
    assert "Share to followers" in report["action_for_you"]
    with dbmod.connect() as db:
        assert db.execute("SELECT is_winner FROM reels WHERE id=2").fetchone()[0] == 1
        assert "contrarian" in db.execute("SELECT lesson FROM lessons").fetchone()[0]
        assert db.execute("SELECT source FROM hooks").fetchone()[0] == "own_trial"


def test_evaluate_waits_for_the_window():
    with dbmod.connect() as db:
        for vid in (2, 3):
            db.execute("""INSERT INTO reels (id, topic_id, keyword, status, parent_id, ig_media_id, posted_at, created_at)
                          VALUES (?,1,'K','trial_posted',1,?,?,?)""", (vid, f"M{vid}", dbmod.now(), dbmod.now()))
    assert hooktest.evaluate(1)["status"] == "too_early"
