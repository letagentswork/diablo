"""Every Instagram upload attempt is written down, and the comparison never claims more than the numbers show."""
import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from diablo import db as dbmod
from diablo import digest, media, meta
from diablo.publish import instagram, uploads

PROBE = {"format": {"duration": "31.4"}, "streams": [
    {"codec_type": "video", "codec_name": "h264", "profile": "High", "pix_fmt": "yuv420p", "width": 1080, "height": 1920,
     "r_frame_rate": "30/1", "bit_rate": "3900000"},
    {"codec_type": "audio", "codec_name": "aac", "sample_rate": "48000"}]}


@pytest.fixture
def ig(monkeypatch, tmp_path):
    monkeypatch.setenv("IG_USER_ID", "1")
    monkeypatch.setenv("META_USER_TOKEN", "tok")
    folder = tmp_path / "reel-0007"
    folder.mkdir()
    video = folder / "reel.mp4"
    video.write_bytes(b"x" * 2_000_000)
    monkeypatch.setattr(instagram, "conform", lambda p: p)
    monkeypatch.setattr(uploads.subprocess, "run", lambda *a, **k: SimpleNamespace(stdout=json.dumps(PROBE)))
    monkeypatch.setattr(instagram, "create_reel_container", lambda *a, **k: {"id": "c2" if k.get("video_url") else "c1", "uri": "u"})
    monkeypatch.setattr(instagram, "wait_until_ready", lambda *a, **k: None)
    monkeypatch.setattr(instagram, "publish_container", lambda cid, cap="": f"IG-{cid}")
    monkeypatch.setattr(media, "public_put", lambda v: ("https://example.com/v.mp4", "h"))
    monkeypatch.setattr(media, "public_delete", lambda h: None)
    return str(video)


def test_an_accepted_upload_is_recorded(ig, monkeypatch):
    monkeypatch.setattr(instagram, "upload_video", lambda *a: None)
    assert instagram.publish_reel(ig, "Hello @someone #ai #tools") == "IG-c1"
    (t,) = uploads.tries()
    assert t["ok"] and t["reel"] == 7 and t["route"] == "direct" and t["seconds"] == 31.4 and t["mb"] == 2.0
    assert (t["codec"], t["fps"], t["kbps"], t["audio_hz"]) == ("h264", 30.0, 3900, 48000)
    assert (t["hashtags"], t["mentions"], t["conformed"]) == (2, 1, False)
    assert "Hello" not in json.dumps(t)


def test_each_route_is_its_own_attempt(ig, monkeypatch):
    def refuse(*a):
        raise meta.GraphError(400, {"debug_info": {"type": "ProcessingFailedError", "message": "Request processing failed"}})

    monkeypatch.setattr(instagram, "upload_video", refuse)
    assert instagram.publish_reel(ig, "c") == "IG-c2"
    a, b = uploads.tries()
    assert (a["ok"], a["route"], a["error"]["kind"], a["error"]["http"]) == (False, "direct", "ProcessingFailedError", 400)
    assert (b["ok"], b["route"]) == (True, "hosted")


def test_instagrams_own_words_are_kept_without_tokens(ig, monkeypatch):
    monkeypatch.setattr(instagram, "upload_video", lambda *a: None)
    monkeypatch.setattr(instagram, "wait_until_ready", lambda *a, **k: (_ for _ in ()).throw(
        RuntimeError("Instagram could not process the video (status ERROR). Error: 2207026 access_token=EAAsecretsecret&x=1")))
    with pytest.raises(RuntimeError):
        instagram.publish_reel(ig, "c")
    says = uploads.tries()[0]["error"]["says"]
    assert "2207026" in says and "secret" not in says


def test_processing_error_text_reaches_the_error(monkeypatch):
    monkeypatch.setenv("META_USER_TOKEN", "tok")
    monkeypatch.setattr(meta, "get", lambda *a, **k: {"status_code": "ERROR", "status": "Error: unsupported format 2207026"})
    with pytest.raises(RuntimeError, match="2207026"):
        instagram.wait_until_ready("c")


def test_writing_it_down_never_breaks_a_post(ig, monkeypatch):
    monkeypatch.setattr(instagram, "upload_video", lambda *a: None)
    monkeypatch.setattr(uploads, "kv_set", lambda *a: 1 / 0)
    assert instagram.publish_reel(ig, "c") == "IG-c1"


def test_no_ffprobe_still_gives_the_size(tmp_path, monkeypatch):
    f = tmp_path / "a.mp4"
    f.write_bytes(b"x" * 1_000_000)
    monkeypatch.setattr(uploads.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(FileNotFoundError()))
    assert uploads.probe(f) == {"mb": 1.0} and uploads.probe(tmp_path / "none.mp4") == {}


def _rows(bad, good):
    return [{"ok": False, **r} for r in bad] + [{"ok": True, **r} for r in good]


def test_small_samples_are_not_proven():
    out = uploads.compare(_rows([{"seconds": 90}] * 3, [{"seconds": 20}] * 30))
    assert out == ["Not proven: not enough data yet (3 refused, 30 accepted; 8 of each needed)."]


def test_differences_are_named_but_not_called_a_cause():
    bad = [{"seconds": 80 + i, "mb": 10, "route": "direct"} for i in range(8)]
    good = [{"seconds": 25 + i, "mb": 10, "route": "hosted" if i < 6 else "direct"} for i in range(10)]
    out = uploads.compare(_rows(bad, good))
    assert any("length (seconds): refused 83.5, accepted 29.5" in x for x in out)
    assert any('how it was sent "direct": 100% of refused, 40% of accepted' in x for x in out)
    assert not any("file size" in x for x in out) and out[-1] == "These are differences, not a proven cause."
    same = uploads.compare(_rows([{"seconds": 30}] * 8, [{"seconds": 30}] * 8))
    assert same == ["Nothing we measure is clearly different (8 refused, 8 accepted)."]


def test_older_reels_and_the_report():
    with dbmod.connect() as db:
        for i in range(1, 21):
            ok = i > 8
            db.execute("INSERT INTO reels (id, status, ig_media_id, script_json, production_json) VALUES (?,?,?,?,?)",
                       (i, "posted" if ok else "post_failed", "x" if ok else None,
                        json.dumps({"caption": "word " * (20 if ok else 400), "hashtags": ["#a"], "scenes": [{"narration": "a b"}]}),
                        json.dumps({"duration": 30, "engine": "motion"})))
    text = uploads.report()
    assert "0 refused, 0 accepted" in text and "caption length: refused" in text


def test_one_evening_line_a_week_only_when_something_was_refused():
    at = datetime.now(timezone.utc)
    uploads.record("renders/reel-0003/reel.mp4", {"route": "direct"})
    assert uploads.weekly(at) is None
    uploads.record("renders/reel-0003/reel.mp4", {"route": "direct"}, RuntimeError("no"))
    assert uploads.weekly(at) is None  # this week was already looked at
    with dbmod.connect() as db:
        db.execute("DELETE FROM kv WHERE key='ig_try_week'")
    assert uploads.weekly(at) == "upload report"
    assert "refused 1 upload this week. Not proven" in digest.take("evening")[0]["text"]
