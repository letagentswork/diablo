"""Him on camera: one script a week, and his own video back as a reel waiting for his approval."""
import json
import shutil
import sqlite3
import subprocess
from datetime import datetime, timedelta, timezone

import pytest

from diablo import ceo, digest, llm, media, telegram
from diablo import db as dbmod
from diablo.agents import hooktest, reel_desk
from diablo.production import camera, produce, render, voice

AT = datetime(2026, 12, 28, 3, 0, tzinfo=timezone.utc)
LINES = ["Your shop is losing messages after eight at night.", "People ask a price, hear nothing, and go next door.",
         "An AI agent can answer those questions the moment they arrive.", "It knows your opening hours, your prices and your address.",
         "And it hands the hard ones to you in the morning.", "What do people ask your shop most?"]


@pytest.fixture(autouse=True)
def world(monkeypatch, tmp_path):
    w = {"told": [], "cards": []}
    monkeypatch.setattr(camera, "ROOT", tmp_path)
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None, **k: w["told"].append(str(text)) or {})
    monkeypatch.setattr(ceo, "send_for_approval", lambda rid: w["cards"].append(rid))
    monkeypatch.setattr(media, "put", lambda p: pytest.fail("his face went to the public store before his approval"))
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"title": "Night messages", "lines": LINES})
    return w


def _posted(rid, views, days, topic):
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, posted_at, plan_json, script_json, insights_json) VALUES (?,?,?,?,?,?)",
                   (rid, "posted", (AT - timedelta(days=days)).isoformat(), json.dumps({"topic": topic}),
                    json.dumps({"scenes": [{"narration": "Shops miss messages at night."}]}),
                    json.dumps({"views": views, "fetched_at": AT.isoformat()})))


def test_one_script_a_week_from_the_weeks_best_reel(monkeypatch):
    _posted(1, 500, 30, "Old hit")
    _posted(2, 20, 3, "Weak one")
    _posted(3, 90, 4, "Shop replies at night. Angle: whatsapp")
    seen = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: seen.append(p) or {"title": "Night messages", "lines": LINES})
    assert camera.weekly(AT) == "camera script ready" and camera.weekly(AT + timedelta(days=2)) is None
    assert "Topic: Shop replies at night\n" in seen[0] and len(seen) == 1
    (t,) = digest.take("task")
    text = reel_desk.tap(t["buttons"][0][1].split(":", 1)[1])
    assert "1. Your shop is losing" in text and text.count("\n📱") + text.count("\n🎙") == 2 and "my video" in text and "(#3)" in text


def test_a_script_with_an_invented_number_is_never_shown(monkeypatch):
    _posted(3, 90, 4, "Shop replies")
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"title": "x", "lines": LINES[:-1] + ["It won 40 more orders."]})
    assert camera.weekly(AT) is None and digest.take("task") == []
    assert camera.check({"lines": ["Too short."]}, "") == [] and camera.check("junk", "") == []


def test_nothing_to_talk_about_means_no_task():
    assert camera.weekly(AT) is None and digest.take("task") == []


@pytest.mark.parametrize("caption,ok", [("my video", True), ("Here is My Video for this week", True), ("", False), (None, False),
                                        ("learn from this hook", False), ("my videos folder", False)])
def test_only_his_words_make_it_his_video(caption, ok):
    assert camera.is_mine(caption) is ok


def _download(monkeypatch, seconds=24.0):
    def fake(fid, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x")
        return dest

    monkeypatch.setattr(telegram, "download", fake)
    monkeypatch.setattr(camera, "_seconds", lambda p: seconds)


def test_his_video_becomes_a_reel_waiting_for_approval(world, monkeypatch):
    _download(monkeypatch)
    monkeypatch.setattr(camera, "finish", lambda src, out, s: [{"word": w, "start": 0, "end": 1} for w in "Shops miss messages. Yours too?".split()])
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: {"title": "Missed messages", "caption": "Shops miss messages.", "hashtags": ["#shop owners", "ai"]})
    rid = camera.intake("F1", "my video")
    assert world["cards"] == [rid]
    with dbmod.connect() as db:
        r = db.execute("SELECT * FROM reels WHERE id=?", (rid,)).fetchone()
    s = json.loads(r["script_json"])
    assert r["status"] == "rendered" and s["hook"] == "Shops miss messages." and s["hashtags"] == ["#shopowners", "#ai"]
    assert s["scenes"][0]["narration"].endswith("Yours too?")
    monkeypatch.setattr(render, "require_ffmpeg", lambda: None)
    with pytest.raises(ValueError, match="own video"):  # never replaced by a robot-voiced render
        produce.produce(rid)
    with dbmod.connect() as db:
        db.execute("UPDATE reels SET status='posted', ig_media_id='M', posted_at=? WHERE id=?", (dbmod.now(), rid))
    assert hooktest.pick() is None


def test_no_brain_and_no_words_still_gives_a_reel(world, monkeypatch):
    _download(monkeypatch)
    monkeypatch.setattr(camera, "finish", lambda *a: [])
    rid = camera.intake("F1", "my video")
    assert world["cards"] == [rid] and "no captions" in world["told"][-1]


@pytest.mark.parametrize("case,says", [("big", "20 MB"), ("long", "Keep it under 90"), ("broken", "send it once more")])
def test_problems_are_told_in_plain_words(world, monkeypatch, case, says):
    _download(monkeypatch, 240.0 if case == "long" else 20.0)
    if case == "big":
        monkeypatch.setattr(telegram, "download", lambda *a: (_ for _ in ()).throw(RuntimeError("file is too big")))
    monkeypatch.setattr(camera, "finish", lambda *a: 1 / 0)
    assert camera.intake("F1", "my video") is None
    assert says in world["told"][-1] and world["cards"] == []


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="no ffmpeg here")
def test_the_real_ffmpeg_command(tmp_path, monkeypatch):
    src, out = tmp_path / "raw.mp4", tmp_path / "reel-0001" / "camera.mp4"
    out.parent.mkdir()
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=s=1280x720:r=25:d=2", "-f", "lavfi",
                    "-i", "sine=d=2", "-shortest", str(src)], check=True)
    monkeypatch.setattr(camera, "ROOT", render.ROOT)
    monkeypatch.setattr(voice, "whisper_words", lambda p, o: [{"word": "Hello,", "start": 0.1, "end": 0.6}, {"word": "you", "start": 0.7, "end": 1.5}])
    assert camera.finish(src, out, 2.0) and out.stat().st_size > 10_000
    info = subprocess.run(["ffmpeg", "-i", str(out)], capture_output=True, text=True).stderr
    assert "1080x1920" in info and "30 fps" in info and "48000 Hz, stereo" in info


def test_his_video_and_a_make_run_at_the_same_time_keep_their_own_numbers(monkeypatch, tmp_path, world):
    """Both runs start from the same memory; a renumbered reel would leave an Approve button for the wrong one."""
    from diablo import dbmerge

    _posted(7, 5, 5, "Old")
    base, made = tmp_path / "base.db", tmp_path / "made.db"
    for copy in (base, made):
        shutil.copy(dbmod.DB_PATH, copy)
    db = sqlite3.connect(made)
    db.execute("INSERT INTO reels (status, plan_json) VALUES ('awaiting_approval', '{\"topic\": \"made\"}')")
    db.commit(), db.close()
    monkeypatch.setattr(telegram, "download", lambda f, d: d)
    monkeypatch.setattr(camera, "_seconds", lambda p: 20.0)
    monkeypatch.setattr(camera, "finish", lambda *a: [{"word": "Hello", "start": 0, "end": 1}])
    rid = camera.intake("F1", "my video")
    assert world["cards"] == [rid]
    assert dbmerge.merge(str(base), str(made), str(dbmod.DB_PATH))["renumbered"] == 0
    db = sqlite3.connect(made)
    got = dict(db.execute("SELECT id, plan_json FROM reels WHERE id > 7"))
    db.close()
    assert "made" in got[8] and "on camera" in got[rid] and len(got) == 2
