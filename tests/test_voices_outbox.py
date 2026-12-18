"""Reel voice picker (/voices) and the sent-message memory that stops word-for-word repeats."""
import pytest

from diablo import ceo, telegram, voices
from diablo import db as dbmod
from diablo.production import voice as pvoice


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")
    monkeypatch.delenv("GITHUB_WORKFLOW", raising=False)
    sent = []
    monkeypatch.setattr(telegram, "_call", lambda method, data, files=None: sent.append((method, data)) or {"ok": True})
    return sent


def test_voices_sends_samples_with_buttons_and_pick_switches_the_reel_voice(monkeypatch, setup):
    calls = []
    from diablo.production import tts_gemini

    monkeypatch.setattr(tts_gemini, "speak", lambda text, style="", voice="Puck": ("pcm", 24000))
    monkeypatch.setattr(telegram, "send_voice", lambda text, caption="", voice=None, buttons=None, audio=None:
                        calls.append((voice, caption, buttons, audio)))
    out = voices.send_samples("")
    assert len(calls) == len(voices.CHOICES) and "Tap" in out
    assert calls[0][2] == [[("✅ Use this voice", "vo:am_michael")]]
    assert "(in use now)" in calls[0][1]
    assert pvoice.current_voice() == "am_michael"
    assert "bm_george" in voices.pick("bm_george")
    assert pvoice.current_voice() == "bm_george"
    assert calls[-1][0].startswith("gemini:") and calls[-1][3] == ("pcm", 24000)  # Gemini samples are really Gemini
    assert "gemini:Charon" in voices.pick("gemini:Charon")
    assert "don't know" in voices.pick("nope")
    calls.clear()
    voices.send_samples("af_heart, am_puck")
    assert [c[0] for c in calls] == ["am_puck", "af_heart"]


def test_gemini_voice_falls_back_to_kokoro(monkeypatch):
    from diablo.production import tts_gemini

    def down(*a, **k):
        raise RuntimeError("busy")

    monkeypatch.setattr(tts_gemini, "speak", down)
    used = []

    class K:
        def create(self, text, voice, speed, lang):
            used.append(voice)
            return "kokoro", 24000

    monkeypatch.setattr(pvoice, "_kokoro", K())
    assert pvoice.synthesize("hi", voice="gemini:Puck") == ("kokoro", 24000) and not used[0].startswith("gemini")


def test_voice_button_tap_is_routed(monkeypatch, setup):
    picked = []
    monkeypatch.setattr(voices, "pick", lambda v: picked.append(v) or "ok")
    ceo.handle_action({"type": "vo", "arg": "af_bella"}, [])
    assert picked == ["af_bella"]
    assert telegram.text_action("/voices")["type"] == "voices"


def test_automatic_repeat_is_skipped_but_a_tap_reply_is_not(monkeypatch, setup):
    telegram.send("Brains are tired: 3 of 5 failed.")
    telegram.send("Brains are tired: 4 of 5 failed.")  # same words, other number: a repeat
    assert len([s for s in setup if s[0] == "sendMessage"]) == 1
    telegram.send("Something new")
    assert len([s for s in setup if s[0] == "sendMessage"]) == 2
    monkeypatch.setenv("GITHUB_WORKFLOW", "Diablo tap")
    telegram.send("Something new")
    assert len([s for s in setup if s[0] == "sendMessage"]) == 3
    assert [m["text"] for m in telegram.recent_sent()][-1] == "Something new"
    telegram.send("Brains are tired: 3 of 5 failed.", buttons=[[("Ok", "x:1")]])  # buttons: always sent
    assert len([s for s in setup if s[0] == "sendMessage"]) == 4


def test_merge_keeps_the_highest_telegram_offset(tmp_path):
    import shutil
    import sqlite3

    from diablo import dbmerge

    base = tmp_path / "o.db"
    with sqlite3.connect(base) as c:
        c.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
        c.execute("INSERT INTO kv VALUES ('telegram_offset', '100')")
    cur, other = tmp_path / "a.db", tmp_path / "b.db"
    shutil.copy(base, cur)
    shutil.copy(base, other)
    with sqlite3.connect(cur) as c:
        c.execute("UPDATE kv SET value='105' WHERE key='telegram_offset'")
    with sqlite3.connect(other) as c:  # a run that started from older memory saved a lower number
        c.execute("UPDATE kv SET value='103' WHERE key='telegram_offset'")
    dbmerge.merge(str(base), str(cur), str(other))
    with sqlite3.connect(cur) as c:
        assert c.execute("SELECT value FROM kv WHERE key='telegram_offset'").fetchone()[0] == "105"


def test_reel_lab_keeps_every_open_reel_and_builds_go_to_the_one_he_means(monkeypatch):
    import json

    from diablo import engineer, llm, reel_lab

    monkeypatch.setattr(engineer, "dispatch", lambda: False)
    reel_lab._save({"summary": "Kallaway viral hooks", "builds": [{"name": "a"}, {"name": "b"}], "status": "asking",
                    "at": "2099-01-01T10:00:00+00:00"})
    reel_lab._save({"summary": "VoiceStudio", "builds": [{"name": "x"}, {"name": "y"}, {"name": "z"}],
                    "status": "asking", "at": "2099-01-01T11:00:00+00:00"})
    monkeypatch.setattr(reel_lab, "_fresh", lambda lab: True)
    assert [lab["summary"] for lab in reel_lab.open_labs()] == ["Kallaway viral hooks", "VoiceStudio"]
    seen = {}
    monkeypatch.setattr(llm, "ask_json", lambda prompt, **kw: seen.setdefault("p", prompt) and {
        "lab": 1, "jobs": [{"what": "Viral-pattern skill for the research agent: compare hooks"}], "reply": "Done."})
    msg = reel_lab.build("Build all two")
    assert "REEL 1 (2 builds)" in seen["p"] and "REEL 2 (3 builds)" in seen["p"]
    assert "Viral-pattern skill for the research agent" in msg
    kall = [lab for lab in reel_lab.open_labs() if lab["summary"].startswith("Kallaway")][0]
    assert kall["status"] == "building" and kall["builds_done"][0]["jobs"]
    vs = [lab for lab in reel_lab.open_labs() if lab["summary"] == "VoiceStudio"][0]
    assert not vs.get("builds_done")
    seen.clear()
    reel_lab.build("Build all two")  # the queued job is shown as already with the engineer
    assert "already_with_engineer" in seen["p"] and "Viral-pattern skill" in seen["p"]


def test_merge_survives_the_same_row_added_on_both_sides_under_a_unique_rule(tmp_path):
    import shutil
    import sqlite3

    from diablo import dbmerge

    base = tmp_path / "o.db"
    with sqlite3.connect(base) as c:
        c.execute("CREATE TABLE crossposts (id INTEGER PRIMARY KEY, reel_id INT, platform TEXT, status TEXT, "
                  "UNIQUE(reel_id, platform))")
    cur, other = tmp_path / "a.db", tmp_path / "b.db"
    shutil.copy(base, cur)
    shutil.copy(base, other)
    with sqlite3.connect(cur) as c:
        c.execute("INSERT INTO crossposts VALUES (1, 9, 'threads', 'queued')")
    with sqlite3.connect(other) as c:
        c.execute("INSERT INTO crossposts VALUES (1, 9, 'threads', 'posted')")
    dbmerge.merge(str(base), str(cur), str(other))
    with sqlite3.connect(cur) as c:
        assert c.execute("SELECT status FROM crossposts").fetchall() == [("posted",)]


def test_reel_keeps_one_voice_when_gemini_drops_midway(monkeypatch, tmp_path):
    pytest.importorskip("soundfile")
    import numpy as np

    from diablo.production import tts_gemini

    n = {"calls": 0}

    def flaky(text, style="", voice="Puck"):
        n["calls"] += 1
        if n["calls"] == 2:
            raise RuntimeError("429")
        return np.zeros(2400, dtype=np.float32), 24000

    used = []

    class K:
        def create(self, text, voice, speed, lang):
            used.append(voice)
            return np.zeros(2400, dtype=np.float32), 24000

    monkeypatch.setattr(tts_gemini, "speak", flaky)
    monkeypatch.setattr(pvoice, "_kokoro", K())
    monkeypatch.setattr(pvoice, "whisper_words", lambda *a: None)
    out = pvoice.voice_scenes([{"narration": "one"}, {"narration": "two"}, {"narration": "three"}], tmp_path,
                              voice="gemini:Puck")
    assert len(used) == 3 and len(out["durations"]) == 3  # all three scenes in Kokoro, not a mix


def test_style_tap_only_switches_the_reel_style(monkeypatch):
    from diablo.production import motion, style_test

    assert motion.reel_style() == "explainer"  # default until the owner taps
    assert "Pipeline" in style_test.pick("pipeline")
    assert motion.reel_style() == "pipeline" and motion.STYLES["pipeline"] == "Pipeline"
    assert "don't know" in style_test.pick("nope")


def test_props_carry_title_and_node_labels():
    from diablo.production import motion

    script = {"title": "24/7 Content Factory", "scenes": [{"narration": "a b", "on_screen_text": "Make.com"},
                                                          {"narration": "c", "on_screen_text": "Done"}]}
    voiced = {"words": [{"word": "a", "start": 0, "end": .2, "scene": 0}, {"word": "b", "start": .2, "end": .4, "scene": 0},
                        {"word": "c", "start": .5, "end": .7, "scene": 1}], "durations": [.5, .5], "total": 1.5}
    p = motion.build_props(script, voiced, "WORKFLOW", "v.wav")
    assert p["title"] == "24/7 Content Factory" and p["beats"][0]["label"] == "Make.com"


def test_labels_are_cut_at_a_word_never_inside_one():
    from diablo.production import motion

    assert motion._whole_words("Stop paying stock screeners today", 26) == "Stop paying stock"
    assert motion._whole_words("Short one", 26) == "Short one"
    assert motion._whole_words("Supercalifragilisticexpialidocious", 10) == "Supercalif"


def test_style_test_takes_the_look_from_the_topic_and_reports_qc(monkeypatch, tmp_path):
    import json as _json

    from diablo import media, qc
    from diablo.production import motion, style_test, voice

    reel = {"id": 83, "keyword": "WORKFLOW", "plan_json": "{}", "status": "posted",
            "script_json": _json.dumps({"title": "T", "scenes": [{"narration": "a", "on_screen_text": "A"}]})}
    monkeypatch.setattr(style_test, "_reel", lambda rid: reel if rid == 83 else None)
    monkeypatch.setattr(style_test, "ROOT", tmp_path)
    monkeypatch.setattr(voice, "voice_scenes", lambda scenes, work, voice=None: {"total": 3.0, "durations": [3.0], "voice": voice})
    seen, sent = {}, {}
    monkeypatch.setattr(motion, "render", lambda *a, style=None, **k: (seen.setdefault("style", style), tmp_path / "r.mp4", tmp_path / "c.jpg", {})[1:])
    monkeypatch.setattr(media, "put", lambda p: None)
    monkeypatch.setattr(style_test.telegram, "send_video", lambda path, cap, buttons=None: sent.update(cap=cap, buttons=buttons))
    monkeypatch.setattr(qc, "grab_frames", lambda video, times, out: [tmp_path / "f.jpg"])
    monkeypatch.setattr(qc, "review_images", lambda *a, **k: [])
    out = style_test.run("83 glow")
    assert seen["style"] == "glow" and "QC: passed" in out and "QC: passed" in sent["cap"]
    assert "No music in this preview" in out and "No music" in sent["cap"]  # empty library, no "beat" word
    assert sent["buttons"] == [[("✅ Use this style", "style:glow"), ("Keep the current look", "style:keep")]]
    monkeypatch.setattr(qc, "review_images", lambda *a, **k: [{"item": 1, "problem": "text cut off"}])
    assert "text cut off" in style_test.run("83 glow")
    assert motion.STYLES["glow"] == "Glow" and "Glow" in style_test.pick("glow")
