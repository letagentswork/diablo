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


def test_regular_reels_invite_collaborators_and_survive_a_refusal(monkeypatch):
    calls = []

    class R:
        def __init__(self, bad): self.status_code, self.bad = (400 if bad else 200), bad
        def json(self): return {"error": {"message": "invalid collaborator"}} if self.bad else {"id": "C2"}

    monkeypatch.setattr(instagram, "collaborators", lambda: ["offdefault"])
    monkeypatch.setattr(instagram.requests, "post",
                        lambda url, data=None, timeout=0, **k: calls.append(dict(data)) or R(False))
    assert instagram.create_reel_container("hi")["id"] == "C2"
    assert json.loads(calls[-1]["collaborators"]) == ["offdefault"]
    calls.clear()
    instagram.create_reel_container("hi", trial="MANUAL")
    assert "collaborators" not in calls[-1]  # trial reels go to non-followers only: no invite
    calls.clear()
    monkeypatch.setattr(instagram.requests, "post",
                        lambda url, data=None, timeout=0, **k: calls.append(dict(data)) or R("collaborators" in data))
    assert instagram.create_reel_container("hi")["id"] == "C2" and "collaborators" not in calls[-1]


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


def _posted(views=900, shares=27, reach=600):
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status='posted', ig_media_id='M1', posted_at=?, insights_json=? WHERE id=1",
                   (datetime.now(timezone.utc).isoformat(), json.dumps({"views": views, "shares": shares, "reach": reach})))


def test_weekly_offer_asks_first_then_the_run_posts_trial_reels(monkeypatch):
    """13 Dec: 'hook tests are on' was said every morning but nothing ever started one."""
    from diablo import telegram
    from diablo.money import ledger
    from diablo.production import produce as prod

    _posted()
    sent = []
    monkeypatch.setattr(telegram, "send", lambda t, buttons=None: sent.append(str(t)))
    monkeypatch.setattr(instagram, "blocked_until", lambda: None)
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: [
        {"angle": "contrarian", "hook": "Stop booking calls", "narration": "Stop.", "visual": "v", "on_screen_text": "s"},
        {"angle": "pain_first", "hook": "You lose leads", "narration": "Lose.", "visual": "v", "on_screen_text": "s"}])
    assert hooktest.tick(force=True) == "hook test offered for reel #1"
    assert "4.5 sends per 100 reached" in sent[0]
    ap = ledger.pending_approvals()[-1]
    assert ap["action"] == "hooktest.run" and "Stop booking calls" in ap["detail"]
    posts = []
    monkeypatch.setattr(prod, "produce", lambda vid: {"video": f"v{vid}.mp4"})
    monkeypatch.setattr(instagram, "check_not_blocked", lambda: None)
    monkeypatch.setattr(instagram, "publish_reel", lambda path, cap, trial=None: posts.append((path, trial)) or f"T{len(posts)}")
    out = hooktest.run(1)
    assert len(out["posted"]) == 2 and not out["failed"] and all(t == "MANUAL" for _, t in posts) and "2 trial reels posted" in sent[-1]
    assert hooktest.pick() is None  # tested reels aren't offered again


def test_no_offer_while_instagram_is_blocked(monkeypatch):
    from diablo import telegram

    _posted()
    monkeypatch.setattr(telegram, "send", lambda t, buttons=None: None)
    monkeypatch.setattr(instagram, "blocked_until", lambda: "2026-12-14T10:00:00+00:00")
    assert hooktest.tick(force=True) == "spr only"


def test_trial_reels_always_go_by_hosted_link(monkeypatch):
    from diablo import media

    calls = []
    monkeypatch.setattr(instagram, "check_not_blocked", lambda: None)
    monkeypatch.setattr(instagram, "conform", lambda p: p)
    monkeypatch.setattr(media, "public_put", lambda p: ("https://example.org/v.mp4", "asset1"))
    monkeypatch.setattr(media, "public_delete", lambda a: calls.append(("deleted", a)))
    monkeypatch.setattr(instagram, "_post", lambda path, params: calls.append(params) or {"id": "C1", "uri": "u"})
    monkeypatch.setattr(instagram, "upload_video", lambda *a: calls.append("rupload"))
    monkeypatch.setattr(instagram, "wait_until_ready", lambda cid: None)
    monkeypatch.setattr(instagram, "publish_container", lambda cid, cap: "MEDIA1")
    assert instagram.publish_reel("v.mp4", "cap", trial="MANUAL") == "MEDIA1"
    assert "rupload" not in calls and calls[0]["video_url"] == "https://example.org/v.mp4"
    assert "trial_params" in calls[0] and ("deleted", "asset1") in calls


def test_no_hook_test_within_a_day_of_a_block(monkeypatch):
    from datetime import datetime, timedelta, timezone

    from diablo import telegram
    from diablo.db import connect, kv_get, kv_set

    class Wed(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 16, 6, 30, tzinfo=timezone.utc).astimezone(tz or timezone.utc)  # 12:00 IST

    monkeypatch.setattr(hooktest, "datetime", Wed)
    monkeypatch.setattr(telegram, "send", lambda t, buttons=None: None)
    with connect() as db:
        kv_set(db, "ig_blocked_until", "2026-12-16T04:32:00+00:00")  # lifted two hours ago
    assert hooktest.tick() is None
    with connect() as db:
        assert kv_get(db, "hooktest:week") is None  # still to come this week
