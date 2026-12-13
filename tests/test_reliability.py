"""8 Dec 2026 health check: one bad tap can't drop the others, Telegram blips are retried, test rows never reach
the live watchdog, reels are conformed for Instagram (and never crash without ffmpeg), failed reels can be retried."""
import json

import pytest
import requests

from diablo import ceo, db as dbmod, telegram


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect():
        pass
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append((str(text), buttons)))
    return sent


def test_one_failing_tap_does_not_lose_the_rest(mem, monkeypatch):
    ran = []

    def fake(a, done):
        if a["type"] == "boom":
            raise ConnectionError("reset")
        ran.append(a["type"])

    monkeypatch.setattr(ceo, "_handle_action", fake)
    done = []
    for a in ({"type": "a"}, {"type": "boom"}, {"type": "c"}):
        ceo.handle_action(a, done)
    assert ran == ["a", "c"]
    assert any("didn't work" in t for t, _ in mem)


def test_telegram_retries_a_dropped_connection(monkeypatch):
    calls = []

    class R:
        status_code = 200

        @staticmethod
        def json():
            return {"ok": True, "result": {"message_id": 1}}

    def post(url, **k):
        calls.append(1)
        if len(calls) < 3:
            raise requests.ConnectionError("Connection reset by peer")
        return R()

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.setattr(telegram.requests, "post", post)
    monkeypatch.setattr("time.sleep", lambda s: None)
    assert telegram._call("sendMessage", {"text": "hi"}) == {"message_id": 1}
    assert len(calls) == 3


def test_watchdog_drops_agents_not_on_the_team(monkeypatch):
    from diablo import team

    monkeypatch.setattr(team, "enabled", lambda: ["senna"])
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "agent_vitals", json.dumps({"senna": {"fails": 0}, "slow": {"fails": 14, "error": "x"}}))
    team.watchdog()
    with dbmod.connect() as conn:
        assert set(json.loads(dbmod.kv_get(conn, "agent_vitals"))) == {"senna"}


def test_conform_falls_back_without_ffmpeg(tmp_path, monkeypatch):
    from diablo.publish import instagram

    def missing(*a, **k):
        raise FileNotFoundError("ffmpeg")

    monkeypatch.setattr("subprocess.run", missing)
    v = tmp_path / "r.mp4"
    v.write_bytes(b"x")
    assert instagram.conform(str(v)) == str(v)


def test_retry_newest_three_failed_reels(mem):
    with dbmod.connect() as conn:
        for i in range(1, 6):
            conn.execute("INSERT INTO reels (id, status, created_at, updated_at) VALUES (?, 'post_failed', ?, ?)",
                         (i, "2026-12-01", "2026-12-01"))
    ceo.handle_action({"type": "repost", "arg": "new3"}, [])
    with dbmod.connect() as conn:
        st = dict(conn.execute("SELECT id, status FROM reels").fetchall())
    assert [i for i, s in st.items() if s == "approved"] == [3, 4, 5]
    assert st[1] == "post_failed"


def test_repost_offer_is_sent_once(mem):
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, status, created_at, updated_at) VALUES (7, 'post_failed', 'x', 'x')")
    ceo._offer_repost()
    ceo._offer_repost()
    assert sum("Retry newest 3" in str(b) for _, b in mem) == 1


def test_stale_brain_status_files_no_engineer_job(monkeypatch):
    from datetime import datetime, timezone

    from diablo import engineer

    monkeypatch.setattr(engineer, "_now", lambda: datetime(2026, 12, 8, 10, tzinfo=timezone.utc))
    monkeypatch.setattr(engineer, "_gh", lambda *a, **k: type("R", (), {"ok": False, "status_code": 500, "text": "", "json": lambda self: {}})())
    filed = []
    monkeypatch.setattr(engineer, "add", lambda what, *a, **k: filed.append(what) or {"id": 1}, raising=False)

    def run(at):
        filed.clear()
        with dbmod.connect() as conn:
            dbmod.kv_set(conn, "brain_status", json.dumps({"at": at, "direct:groq": "FAILED: 500"}))
        out = engineer.audit()
        return " ".join(map(str, out or [])) + " ".join(map(str, filed))

    assert "free AI brains fail" not in run("2026-12-01 14:36 UTC")  # a week old: says nothing about today
    assert "free AI brains fail" in run("2026-12-08 08:00 UTC")


def _block_error():
    from diablo import meta

    return meta.GraphError(403, {"error": {"message": "Application request limit reached", "code": 4,
                                           "error_subcode": 2207051, "error_user_title": "Action is blocked"}})


def test_publish_errors_but_post_is_live_counts_once_and_pauses(mem, monkeypatch):
    from diablo.publish import instagram as ig

    calls = []

    def post(path, params):
        calls.append(path)
        raise _block_error()

    monkeypatch.setenv("IG_USER_ID", "1")
    monkeypatch.setattr(ig, "_post", post)
    monkeypatch.setattr(ig.time, "sleep", lambda s: None)
    monkeypatch.setattr(ig, "recent_post", lambda caption, since: "IG123")
    assert ig.publish_container("c1", "Stop paying monthly AI fees") == "IG123"
    assert len(calls) == 1 and ig.blocked_until() is not None
    assert any("Action is blocked" in t for t, _ in mem)
    with pytest.raises(ig.Blocked):
        ig.publish_container("c2", "anything")
    assert len(calls) == 1  # paused: nothing else sent to Instagram


def test_carousel_already_live_is_recorded_not_reposted(monkeypatch):
    from diablo.production import carousel
    from diablo.publish import ig_images, instagram as ig

    monkeypatch.setattr(carousel, "_reel", lambda rid: {"posted_at": "2026-12-07T10:00:00+00:00"})
    with dbmod.connect() as conn:
        carousel.ensure_tables(conn)
        conn.execute("INSERT INTO extras (id, reel_id, kind, status, due_at, paths_json, plan_json) VALUES "
                     "(9, 1, 'carousel', 'approved', '2026-12-07T05:00:00+00:00', '[\"a\",\"b\"]', ?)",
                     (json.dumps({"caption": "Stop paying monthly AI fees"}),))
    monkeypatch.setattr(ig, "recent_post", lambda caption, since: "IG9")
    monkeypatch.setattr(ig_images, "publish_carousel", lambda *a, **k: pytest.fail("posted twice"))
    assert carousel.post_due() == [9]
    assert carousel.get(9)["status"] == "posted"


def test_blocked_instagram_posts_nothing_and_counts_no_try(monkeypatch):
    from datetime import datetime, timedelta, timezone

    from diablo.production import carousel
    from diablo.publish import ig_images

    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "ig_blocked_until", (datetime.now(timezone.utc) + timedelta(hours=5)).isoformat())
        carousel.ensure_tables(conn)
        conn.execute("INSERT INTO extras (id, reel_id, kind, status, due_at, paths_json, plan_json) VALUES "
                     "(12, 1, 'carousel', 'approved', '2026-12-07T05:00:00+00:00', '[\"a\",\"b\"]', '{}')")
    monkeypatch.setattr(carousel, "_reel", lambda rid: {"posted_at": "2026-12-07T10:00:00+00:00"})
    monkeypatch.setattr(ig_images, "publish_carousel", lambda *a, **k: pytest.fail("posted while blocked"))
    assert carousel.post_due() == []
    with dbmod.connect() as conn:
        assert dbmod.kv_get(conn, "extra_attempts:12") is None
    assert carousel.get(12)["status"] == "approved"


def test_block_errors_are_recognised():
    from diablo.publish import instagram as ig

    assert ig.is_block(_block_error())
    assert not ig.is_block(RuntimeError("ProcessingFailedError"))


def test_plain_call_limit_pauses_an_hour_quietly(mem):
    from datetime import datetime, timedelta, timezone

    from diablo import meta
    from diablo.publish import instagram as ig

    ig.block(meta.GraphError(403, {"error": {"message": "Application request limit reached", "code": 4}}))
    until = ig.blocked_until()
    assert until and until < datetime.now(timezone.utc) + timedelta(hours=2)
    assert not mem  # resets by itself: no Telegram


def test_spam_block_pauses_a_day():
    from datetime import datetime, timedelta, timezone

    from diablo.publish import instagram as ig

    ig.block(_block_error())
    assert ig.blocked_until() > datetime.now(timezone.utc) + timedelta(hours=20)
    assert "subcode=2207051" in ig.err_brief(_block_error())


def test_one_extra_per_run(monkeypatch):
    from diablo.production import carousel
    from diablo.publish import ig_images, instagram as ig

    monkeypatch.setattr(carousel, "_reel", lambda rid: {"posted_at": "2026-12-07T10:00:00+00:00"})
    monkeypatch.setattr(ig, "recent_post", lambda caption, since: None)
    monkeypatch.setattr(ig_images, "publish_story", lambda p: "S" + p)
    with dbmod.connect() as conn:
        carousel.ensure_tables(conn)
        for i in (13, 14, 15):
            conn.execute("INSERT INTO extras (id, reel_id, kind, status, due_at, paths_json, plan_json) VALUES "
                         "(?, 1, 'story', 'approved', '2026-12-07T05:00:00+00:00', '[\"a\",\"b\"]', '{}')", (i,))
    assert carousel.post_due() == [13]
    assert carousel.get(14)["status"] == "approved"


def test_reel_upload_refused_falls_back_to_hosted_copy(mem, monkeypatch):
    from diablo import media, meta
    from diablo.publish import instagram as ig

    monkeypatch.setenv("IG_USER_ID", "1")
    made, deleted = [], []
    monkeypatch.setattr(ig, "conform", lambda p: p)
    monkeypatch.setattr(ig, "_post", lambda path, params: made.append(params) or {"id": f"c{len(made)}", "uri": "u"})

    def refuse(uri, video):
        raise meta.GraphError(400, {"debug_info": {"retriable": False, "type": "ProcessingFailedError"}})

    monkeypatch.setattr(ig, "upload_video", refuse)
    monkeypatch.setattr(ig, "wait_until_ready", lambda cid, **k: None)
    monkeypatch.setattr(ig, "publish_container", lambda cid, caption="": f"IG-{cid}")
    monkeypatch.setattr(media, "public_put", lambda p: ("https://example.org/reel.mp4", 77))
    monkeypatch.setattr(media, "public_delete", lambda aid: deleted.append(aid))
    assert ig.publish_reel("reel.mp4", "caption") == "IG-c2"
    assert made[0]["upload_type"] == "resumable" and made[1]["video_url"] == "https://example.org/reel.mp4"
    assert deleted == [77]  # the public copy never stays up
