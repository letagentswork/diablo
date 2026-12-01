"""Production tests: captions logic, plus a tiny end-to-end render (skipped without ffmpeg)."""
import json
import shutil

import numpy as np
import pytest

from diablo import db as dbmod
from diablo.production import captions, produce, voice


def test_ass_colors_and_keyword_only_in_last_scene():
    assert captions.ass_color("#3DFFB3") == "&H00B3FF3D&"
    words = [
        {"word": "Your", "start": 0.0, "end": 0.3, "scene": 0},
        {"word": "inbox", "start": 0.3, "end": 0.7, "scene": 0},
        {"word": "Comment", "start": 2.0, "end": 2.4, "scene": 1},
        {"word": "INBOX", "start": 2.4, "end": 2.9, "scene": 1},
    ]
    scenes = [{"on_screen_text": "Your inbox"}, {"on_screen_text": "Comment INBOX"}]
    ass = captions.build_ass(words, scenes, [1.5, 1.5], keyword="INBOX")
    pink = captions.ass_color("#FF3D7F")
    lines = [l for l in ass.splitlines() if l.startswith("Dialogue: 2")]
    assert pink not in lines[0] and pink not in lines[1]  # "inbox" in the hook stays mint/white
    assert any(pink in l for l in lines[2:])               # the CTA keyword is pink


def test_spread_words_covers_the_span():
    out = voice.spread_words(["one", "two", "three"], 1.0, 2.5)
    assert out[0]["start"] == 1.0 and abs(out[-1]["end"] - 2.5) < 1e-6


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg not installed")
def test_tiny_render(tmp_path, monkeypatch):
    from PIL import Image

    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(produce, "RENDERS", tmp_path / "renders")
    script = {"hook": "Hi", "scenes": [{"narration": "Hello there.", "visual": "a", "on_screen_text": "Hello"},
                                       {"narration": "Comment GO.", "visual": "b", "on_screen_text": "Comment GO"}]}
    with dbmod.connect() as c:
        c.execute("INSERT INTO reels (id, topic_id, keyword, status, script_json, created_at) VALUES (7,1,'GO','scripted',?,?)",
                  (json.dumps(script), dbmod.now()))

    def fake_frame(visual, seed, path):
        Image.new("RGB", (256, 256), "#224433").save(path)
        return {"path": str(path), "attempts": 1, "problems": []}

    def fake_voice(scenes, work):
        import soundfile as sf
        sf.write(work / "voice.wav", np.zeros(24000 * 2, dtype=np.float32), 24000)
        words = voice.spread_words(["Hello", "there.", "Comment", "GO."], 0.0, 1.8)
        for w in words:
            w["scene"] = 0 if w["word"] in ("Hello", "there.") else 1
        return {"path": str(work / "voice.wav"), "durations": [0.8, 0.8], "words": words, "total": 2.0}

    out = produce.produce(7, make_frame=fake_frame, voice_fn=fake_voice)
    assert out["status"] == "rendered"
    assert (tmp_path / "renders" / "reel-0007" / "reel.mp4").stat().st_size > 1000
    assert (tmp_path / "renders" / "reel-0007" / "cover.jpg").exists()
