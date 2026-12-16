"""Self-healing daily pipeline: a stuck reel, a failed slot, a missing Wednesday reel, a spent speech quota,
a broken music bed or a forgotten pause never stops the day's work."""
import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from diablo import ceo, media, telegram
from diablo import db as dbmod
from diablo.agents import planner


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append(str(text)) or {})
    monkeypatch.setattr(telegram, "poll", lambda: [])
    monkeypatch.setattr(ceo, "_publish_guide", lambda rid: None)
    monkeypatch.setattr(ceo, "_guide_url", lambda rid: "u")
    monkeypatch.setattr(ceo, "_post_youtube", lambda *a, **k: None)
    monkeypatch.setattr(ceo, "run_departments", lambda: [])
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 12, 3, 20, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    return sent


def _reel(rid, status="approved", **cols):
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, keyword, status, script_json, video_path, posted_at, production_json) "
                   "VALUES (?,?,?,?,?,?,?)",
                   (rid, "GO", status, json.dumps({"caption": f"c{rid}", "hashtags": []}), f"v{rid}.mp4",
                    cols.get("posted_at"), cols.get("production_json")))


# ---------------------------------------------------------------- 1. a stuck reel stops blocking the queue
def test_rejected_reel_is_set_aside_after_three_tries(monkeypatch, setup):
    _reel(1)
    _reel(2)
    monkeypatch.setattr(ceo, "_reel_video", lambda r: f"v{r['id']}.mp4")
    from diablo import series
    from diablo.publish import instagram

    monkeypatch.setattr(series, "part_label", lambda rid: None)
    posted = []

    def publish(path, caption, **k):
        if path == "v1.mp4":
            raise RuntimeError("Instagram: media type invalid")
        posted.append(path)
        return "IG2"

    monkeypatch.setattr(instagram, "publish_reel", publish)
    for _ in range(2):
        with pytest.raises(RuntimeError):
            ceo._post_due_reel(force=True)
    assert posted == []
    assert ceo._post_due_reel(force=True) == "IG2"  # third failure: reel 1 set aside, reel 2 goes out
    with dbmod.connect() as db:
        st = dict(db.execute("SELECT id, status FROM reels").fetchall())
    assert st == {1: "post_failed", 2: "posted"}
    assert sum("Gave up posting" in s for s in setup) == 1
    assert ceo._post_due_reel(force=True) is None  # nothing approved left; reel 1 is never retried


# ---------------------------------------------------------------- 2. a failed slot gets one retry
def _slot(fmt="reel", series=None, reel_id=None):
    with dbmod.connect() as db:
        planner.ensure_tables(db)
        cur = db.execute("INSERT INTO calendar (date, slot_time, format, status, series, reel_id) VALUES (?,?,?,?,?,?)",
                         ("2026-12-03", "21:00", fmt, "planned", series, reel_id))
        return cur.lastrowid


def test_failed_slot_stays_planned_then_retries_then_fails_once(monkeypatch, setup):
    sid = _slot()
    calls = []

    def boom(**kw):
        calls.append(kw)
        raise RuntimeError("render crashed")

    monkeypatch.setattr(ceo, "daily", boom)
    monkeypatch.setattr(planner, "due_to_make", lambda at=None: [s for s in [planner.get(sid)] if s["status"] == "planned"])
    line = ceo._make_slot(planner.get(sid), {})
    assert "retry" in line and planner.get(sid)["status"] == "planned"
    assert not any("Gave up" in s for s in setup)

    assert ceo.retry_slots() == [f"slot_retry:{sid}:failed"]  # the hourly run's second try
    assert planner.get(sid)["status"] == "failed" and len(calls) == 2
    assert calls[1]["skip_research"] is True
    assert sum("Gave up on a calendar item" in s for s in setup) == 1
    assert ceo.retry_slots() == []  # failed slots aren't 'planned' any more


def test_hourly_never_makes_fresh_slots(monkeypatch):
    _slot()
    monkeypatch.setattr(planner, "due_to_make", lambda at=None: pytest.fail("no slot has failed yet"))
    assert ceo.retry_slots() == []


def test_retry_that_works_links_the_reel(monkeypatch):
    sid = _slot()
    with dbmod.connect() as db:
        dbmod.kv_set(db, f"slot_tries:{sid}", "1")
    _reel(7, status="rendered")
    monkeypatch.setattr(planner, "due_to_make", lambda at=None: [planner.get(sid)])
    monkeypatch.setattr(ceo, "daily", lambda **kw: {"reel_id": 7})
    monkeypatch.setattr(ceo, "send_for_approval", lambda rid: None)
    assert ceo.retry_slots() == [f"slot_retry:{sid}:made"]
    assert planner.get(sid)["reel_id"] == 7


def test_daily_done_marker():
    assert ceo.daily_done("2026-12-03") is False
    with dbmod.connect() as db:
        dbmod.kv_set(db, "daily_done:2026-12-03", dbmod.now())
    assert ceo.daily_done("2026-12-03") is True


# ---------------------------------------------------------------- 4. Thursday tools carousel without Wednesday's reel
def test_tools_carousel_anchors_to_latest_posted_reel(monkeypatch):
    _reel(3, status="posted", posted_at="2026-12-01T10:00:00+00:00")
    _reel(4, status="posted", posted_at="2026-12-02T10:00:00+00:00")
    _reel(5, status="rendered")
    sid = _slot(fmt="carousel", series="tools")
    from diablo.production import carousel

    made = []
    monkeypatch.setattr(carousel, "make", lambda rid, kind, series=None: made.append((rid, kind, series)) or 11)
    monkeypatch.setattr(ceo, "_store_extra", lambda xid: None)
    assert ceo._make_slot(planner.get(sid), {}) == "made"
    assert made == [(4, "carousel", "tools")]
    assert planner.get(sid)["extra_id"] == 11


def test_tools_carousel_falls_back_to_latest_rendered_and_others_still_wait(monkeypatch):
    _reel(5, status="rendered")
    from diablo.production import carousel

    made = []
    monkeypatch.setattr(carousel, "make", lambda rid, kind, series=None: made.append(rid) or 12)
    monkeypatch.setattr(ceo, "_store_extra", lambda xid: None)
    assert ceo._make_slot(planner.get(_slot(fmt="carousel", series="tools")), {}) == "made"
    assert made == [5]
    assert ceo._make_slot(planner.get(_slot(fmt="carousel")), {}) is None  # a normal carousel waits for its reel
    assert made == [5]


# ---------------------------------------------------------------- 5. spent Gemini speech quota
class _Resp:
    def __init__(self, code, text):
        self.status_code, self.text = code, text


def test_daily_quota_429_marks_spent_and_skips_gemini(monkeypatch):
    from diablo.production import tts_gemini

    sleeps, posts = [], []
    monkeypatch.setattr(tts_gemini.time, "sleep", lambda s: sleeps.append(s))
    body = '{"error": {"status": "RESOURCE_EXHAUSTED", "details": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}}'
    monkeypatch.setattr(tts_gemini.requests, "post", lambda *a, **k: posts.append(1) or _Resp(429, body))
    with pytest.raises(RuntimeError):
        tts_gemini.speak("hi", models=["m1", "m2"])
    assert 20 not in sleeps and len(posts) == 2  # no 20 s waits on a spent day
    assert tts_gemini.spent_today()
    with pytest.raises(RuntimeError, match="daily quota"):
        tts_gemini.speak("again", models=["m1"])
    assert len(posts) == 2  # not even tried


def test_per_minute_429_still_waits_and_does_not_mark_spent(monkeypatch):
    from diablo.production import tts_gemini

    sleeps = []
    monkeypatch.setattr(tts_gemini.time, "sleep", lambda s: sleeps.append(s))
    body = '{"error": {"status": "RESOURCE_EXHAUSTED", "details": [{"quotaId": "GenerateRequestsPerMinutePerProjectPerModel"}]}}'
    monkeypatch.setattr(tts_gemini.requests, "post", lambda *a, **k: _Resp(429, body))
    with pytest.raises(RuntimeError):
        tts_gemini.speak("hi", models=["m1"])
    assert 20 in sleeps and not tts_gemini.spent_today()


def test_voice_goes_straight_to_kokoro_when_spent(monkeypatch, tmp_path):
    from diablo.production import tts_gemini, voice

    with dbmod.connect() as db:
        dbmod.kv_set(db, f"tts_spent:{datetime.now(timezone.utc).date().isoformat()}", "1")
    monkeypatch.setattr(tts_gemini, "speak", lambda *a, **k: pytest.fail("Gemini must not be called"))
    used = []
    monkeypatch.setattr(voice, "synthesize", lambda text, voice=None, style="": used.append(voice) or (np.zeros(2400, dtype=np.float32), 24000))
    monkeypatch.setattr(voice, "whisper_words", lambda *a: None)
    out = voice.voice_scenes([{"narration": "hello there"}], tmp_path, voice="gemini:Puck")
    assert not out["voice"].startswith("gemini:") and used and not used[0].startswith("gemini:")


# ---------------------------------------------------------------- 6. music bed failure never fails the reel
def test_music_bed_error_posts_without_music(monkeypatch, tmp_path, setup):
    from diablo import series as _series
    from diablo.production import motion, music, produce

    _reel(8, status="planned")
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET script_json=? WHERE id=8", (json.dumps({"scenes": [{"narration": "x"}]}),))
    monkeypatch.setattr(produce, "RENDERS", tmp_path)
    monkeypatch.setattr(_series, "of_reel", lambda r: None)
    monkeypatch.setattr(_series, "render_extras", lambda r: {})
    monkeypatch.setattr(_series, "style_for", lambda sid: None)
    monkeypatch.setattr(motion, "render", lambda *a, **k: (tmp_path / "reel.mp4", tmp_path / "cover.jpg", {"beats": []}))

    def bad_bed(video, seed):
        raise FileNotFoundError("ffprobe")

    monkeypatch.setattr(music, "with_bed", bad_bed)
    stored = []
    monkeypatch.setattr(media, "put", lambda p: stored.append(str(p)))
    out = produce.produce_motion(8, voice_fn=lambda scenes, work, voice=None: {"words": [], "durations": [1], "total": 1.0, "path": "v.wav"})
    assert out["status"] == "rendered"
    with dbmod.connect() as db:
        row = db.execute("SELECT status, production_json FROM reels WHERE id=8").fetchone()
    assert row["status"] == "rendered" and json.loads(row["production_json"])["yt_video"] is None
    assert stored == [str(tmp_path / "reel.mp4")]
    assert any("music bed failed" in s for s in setup)


# ---------------------------------------------------------------- 7. media store prune (only old posted reels)
def test_prune_deletes_only_old_posted_reel_assets(monkeypatch):
    from diablo.config import ROOT

    monkeypatch.setenv("GITHUB_TOKEN", "t")
    monkeypatch.setenv("GITHUB_REPOSITORY", "o/r")
    old = (datetime.now(timezone.utc) - timedelta(days=40)).isoformat(timespec="seconds")
    new = (datetime.now(timezone.utc) - timedelta(days=2)).isoformat(timespec="seconds")
    v = lambda n: str(ROOT / "renders" / f"reel-{n:04d}" / "reel.mp4")  # noqa: E731
    with dbmod.connect() as db:
        for rid, st, at in ((1, "posted", old), (2, "posted", new), (3, "approved", None)):
            db.execute("INSERT INTO reels (id, status, video_path, posted_at, production_json) VALUES (?,?,?,?,?)",
                       (rid, st, v(rid), at, json.dumps({"yt_video": v(rid).replace("reel.mp4", "reel-yt.mp4")})))
    names = [media.name_for(v(n)) for n in (1, 2, 3)] + [media.name_for(v(1).replace("reel.mp4", "reel-yt.mp4")),
                                                         "renders__music__track.mp3.enc"]
    monkeypatch.setattr(media, "_assets", lambda: {n: {"id": i, "name": n} for i, n in enumerate(names)})
    deleted = []
    monkeypatch.setattr(media.requests, "delete", lambda url, **k: deleted.append(url.rsplit("/", 1)[1]) or _Resp(204, ""))
    assert media.prune() == 2
    assert sorted(deleted) == ["0", "3"]  # reel 1's video + YouTube copy; never reel 2, 3 or the music


# ---------------------------------------------------------------- 8. pause reminder
def test_pause_reminder_once_a_day_not_on_pause_day(monkeypatch, setup):
    _reel(1)
    monkeypatch.setattr(telegram, "poll", lambda: [{"type": "pause", "arg": ""}])
    assert ceo.hourly()["paused"] is True
    assert not any("I'm paused" in s for s in setup)  # just paused: no nag

    monkeypatch.setattr(telegram, "poll", lambda: [])
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 12, 4, 9, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    ceo.hourly()
    ceo.hourly()
    msgs = [s for s in setup if "I'm paused" in s]
    assert len(msgs) == 1
    assert "since Thu 03 Dec" in msgs[0] or "since" in msgs[0]
    assert "/resume" in msgs[0] and "1 approved reel waiting" in msgs[0]


def test_instagram_blocked_reel_still_goes_to_other_socials_once(monkeypatch, setup):
    """Owner, 12 Dec: Instagram's block must not stop YouTube/Facebook/Threads/Bluesky. Instagram gets it later."""
    from diablo.growth import chiron
    from diablo.publish import instagram

    _reel(1)
    _reel(2)
    with dbmod.connect() as db:
        dbmod.kv_set(db, "ig_blocked_until", (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat())
    yt, queued = [], []
    monkeypatch.setattr(ceo, "_post_youtube", lambda rid, *a: yt.append(rid) or "YT")
    monkeypatch.setattr(chiron, "_queue", lambda r: queued.append(r["id"]) or ["queued"])
    monkeypatch.setattr(instagram, "publish_reel", lambda *a, **k: pytest.fail("posted while blocked"))
    assert ceo._post_due_reel(force=True) is None
    assert ceo._post_due_reel(force=True) is None  # next call: the next reel, never the same one twice
    assert ceo._post_due_reel(force=True) is None
    assert yt == [1, 2] and queued == [1, 2]
    assert "goes to YouTube and Facebook" in setup[-1]
    with dbmod.connect() as db:
        assert dbmod.kv_get(db, "chiron:queued:1")  # Chiron won't cross-post it again after Instagram
        st = dict(db.execute("SELECT id, status FROM reels").fetchall())
    assert st == {1: "approved", 2: "approved"}  # still waiting for Instagram


def test_blocked_backlog_keeps_the_3_hour_pace(monkeypatch, setup):
    from diablo.growth import chiron

    _reel(1)
    _reel(2)
    with dbmod.connect() as db:
        dbmod.kv_set(db, "ig_blocked_until", (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat())
    yt = []
    monkeypatch.setattr(ceo, "_post_youtube", lambda rid, *a: yt.append(rid) or "YT")
    monkeypatch.setattr(chiron, "_queue", lambda r: [])
    monkeypatch.setattr(ceo, "_reel_is_due", lambda r, local, force: True)  # both slots long past
    ceo._post_due_reel()
    ceo._post_due_reel()
    assert yt == [1]  # the second waits 3 hours


def test_overdue_reels_go_out_slowly_after_a_block(monkeypatch, setup):
    """14 Dec: 7 overdue reels in 7 hours, then Instagram blocked us again."""
    for i in range(1, 7):
        _reel(i)
    posted = []
    monkeypatch.setattr(ceo, "_reel_is_due", lambda r, local, force: True)
    monkeypatch.setattr(ceo, "_publish_to_instagram", lambda r: posted.append(r["id"]) or (f"IG{r['id']}", "v.mp4"))
    monkeypatch.setattr(ceo, "_post_youtube", lambda *a: None)
    ceo._post_due_reel()
    ceo._post_due_reel()
    assert posted == [1]  # 3 hours between any two reels
    for _ in range(6):
        with dbmod.connect() as db:
            dbmod.kv_set(db, "last_post_at", "2026-01-01T00:00:00+00:00")
        ceo._post_due_reel()
    assert posted == [1, 2, 3, 4]  # and no more than 4 in 24 hours


def test_a_quota_error_is_never_the_summary_he_approves():
    from diablo import engineer

    assert engineer.BROKEN_SUMMARY.search("eeded your current quota ... You exceeded your current quota (Status: 429)")
    assert not engineer.BROKEN_SUMMARY.search("Added quota tracking and rate limit retries")
