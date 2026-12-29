"""Offline tests for Diablo's Telegram loop and scheduled routines."""
import json
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from diablo import ceo, telegram
from diablo import db as dbmod

REAL_RUN_DEPARTMENTS = ceo.run_departments


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append(text) or {})
    monkeypatch.setattr(ceo, "_publish_guide", lambda rid: None)
    monkeypatch.setattr(ceo, "_guide_url", lambda rid: None)
    monkeypatch.setattr(ceo, "_post_youtube", lambda *a, **k: None)
    monkeypatch.setattr(ceo, "run_departments", lambda: [])
    return sent


def updates(*items):
    return [{"update_id": i + 1, **u} for i, u in enumerate(items)]


def test_poll_obeys_only_the_owner(monkeypatch):
    ups = updates(
        {"message": {"chat": {"id": 111}, "text": "/make AI agent that books meetings"}},
        {"message": {"chat": {"id": 999}, "text": "/pause"}},  # stranger: ignored
        {"callback_query": {"id": "c1", "from": {"id": 111}, "data": "approve:5"}},
        {"callback_query": {"id": "c2", "from": {"id": 999}, "data": "approve:6"}},  # stranger: ignored
    )
    calls = []

    def fake_call(method, data=None, files=None):
        calls.append((method, data))
        return ups if method == "getUpdates" else True

    monkeypatch.setattr(telegram, "_call", fake_call)
    actions = telegram.poll()
    assert actions == [{"type": "make", "arg": "AI agent that books meetings"}, {"type": "approve", "reel_id": 5, "arg": "5"}]
    with dbmod.connect() as db:
        assert dbmod.kv_get(db, "telegram_offset") == "5"


def _approved_reel():
    with dbmod.connect() as db:
        db.execute("""INSERT INTO reels (id, topic_id, keyword, status, script_json, telegram_file_id, created_at)
                      VALUES (3,1,'GO','approved',?,'FILE123',?)""",
                   (json.dumps({"caption": "Comment GO", "hashtags": ["#ai"], "scenes": []}), dbmod.now()))


def test_hourly_posts_approved_reel_after_peak_time(monkeypatch, tmp_path, setup):
    _approved_reel()
    monkeypatch.setattr(telegram, "poll", lambda: [])
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 12, 1, 19, 7, tzinfo=ZoneInfo("Asia/Kolkata")))
    monkeypatch.setattr(telegram, "download", lambda fid, dest: dest)
    from diablo.publish import instagram
    posted = []
    monkeypatch.setattr(instagram, "publish_reel", lambda path, caption, **k: posted.append(caption) or "IG1")

    assert "posted" in ceo.hourly()["handled"]
    assert posted == ["Comment GO\n\n#ai"]
    with dbmod.connect() as db:
        assert db.execute("SELECT status, ig_media_id FROM reels WHERE id=3").fetchone()[:] == ("posted", "IG1")
    assert "posted" not in ceo.hourly()["handled"]  # only once a day


def test_hourly_waits_for_peak_time(monkeypatch):
    _approved_reel()
    monkeypatch.setattr(telegram, "poll", lambda: [])
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 12, 1, 15, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    from diablo import website_agency
    monkeypatch.setattr(website_agency, "due", lambda now=None: False)  # its Monday run reads the real clock
    from diablo import results, selftest, slim
    monkeypatch.setattr(selftest, "tick", lambda: [])
    monkeypatch.setattr(results, "tick", lambda: [])  # monthly and weekly upkeep: not what this is about
    monkeypatch.setattr(slim, "tick", lambda: [])
    assert ceo.hourly()["handled"] == []


def test_pause_stops_making_and_posting(monkeypatch, setup):
    _approved_reel()
    monkeypatch.setattr(telegram, "poll", lambda: [{"type": "pause", "arg": ""}])
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 12, 1, 20, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    out = ceo.hourly()
    assert out["paused"] is True and "posted" not in out["handled"]
    assert any("Paused" in s for s in setup)
    assert ceo.run_daily() == {"status": "paused"}


def test_approve_tap_updates_reel(monkeypatch, setup):
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, topic_id, keyword, status, created_at) VALUES (9,1,'K','awaiting_approval',?)", (dbmod.now(),))
    monkeypatch.setattr(telegram, "poll", lambda: [{"type": "approve", "reel_id": 9}])
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 12, 1, 9, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    ceo.hourly()
    with dbmod.connect() as db:
        assert db.execute("SELECT status FROM reels WHERE id=9").fetchone()[0] == "approved"
    assert any("<b>Approved</b> · Reel #9" in s for s in setup)


def test_departments_governed_by_diablo(monkeypatch, setup):
    """Engagement hourly once something is posted; analytics once a day; weekly report on Sunday 10:00+."""
    import sys
    import types

    calls = []
    fake_engage = types.SimpleNamespace(run=lambda guide_url_for=None: calls.append("engage") or {"comments": 2, "errors": []},
                                        summary_text=lambda r: "💬 2 new comments")
    fake_analytics = types.SimpleNamespace(collect=lambda: calls.append("collect"), learn=lambda: ["Lesson A"],
                                           weekly_report=lambda: "📊 weekly")
    fake_guides = types.SimpleNamespace(publish_pending=lambda: [])
    fake_extras = types.SimpleNamespace(post_due=lambda: [])
    import diablo.agents
    import diablo.engage
    import diablo.production
    import diablo.publish
    for mod, name, fake in [(diablo.engage, "comments", fake_engage), (diablo.agents, "analytics", fake_analytics),
                            (diablo.publish, "guides", fake_guides), (diablo.production, "carousel", fake_extras)]:
        monkeypatch.setitem(sys.modules, f"{mod.__name__}.{name}", fake)
        monkeypatch.setattr(mod, name, fake, raising=False)
    _approved_reel()
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status='posted' WHERE id=3")
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 11, 29, 10, 30, tzinfo=ZoneInfo("Asia/Kolkata")))  # Sunday
    from diablo.config import settings
    monkeypatch.setitem(settings()["engage"], "enabled", True)
    from diablo import team
    monkeypatch.setattr(team, "tick_all", lambda: [])
    first = REAL_RUN_DEPARTMENTS()
    second = REAL_RUN_DEPARTMENTS()
    assert first == ["engage", "analytics", "weekly_report", "team"]
    assert second == ["engage", "team"]  # daily and weekly jobs run once
    assert "💬 2 new comments" in setup and "📊 weekly" in setup and any("Lesson A" in m for m in setup)
