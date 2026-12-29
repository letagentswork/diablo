"""Telugu versions stay asleep until the font file is there; then only our best reels, only after his tap, checked words."""
import json
import re
from datetime import datetime, timedelta, timezone

import numpy as np
import pytest

from diablo import ceo, digest, llm, telegram
from diablo import db as dbmod
from diablo.agents import hookpick, hooktest, reel_desk
from diablo.production import produce, telugu, tts_gemini, voice

AT = datetime.now(timezone.utc)
SCRIPT = {"title": "Missed calls", "hook": "Your shop misses 3 calls", "caption": "Comment GUIDE", "hashtags": ["#ai"],
          "scenes": [{"narration": "Your shop misses 3 calls.", "on_screen_text": "3 missed calls", "accent": ["calls"], "visual": {"type": "phone"}},
                     {"narration": "Comment GUIDE for the steps.", "on_screen_text": "GUIDE", "visual": {"type": "cta"}}]}
TE = {"title": "మిస్డ్ కాల్స్", "hook": "మీ షాప్ 3 కాల్స్ మిస్ అవుతోంది", "caption": "GUIDE అని కామెంట్ చేయండి",
      "scenes": [{"narration": "మీ షాప్ 3 కాల్స్ మిస్ అవుతోంది.", "on_screen_text": "3 మిస్డ్ కాల్స్"},
                 {"narration": "స్టెప్స్ కోసం GUIDE అని కామెంట్ చేయండి.", "on_screen_text": "GUIDE"}]}


@pytest.fixture
def awake(monkeypatch, tmp_path):
    monkeypatch.setattr(telugu, "FONT", tmp_path / "f.ttf")
    monkeypatch.setattr(telugu, "ROOT", tmp_path)
    (tmp_path / "f.ttf").write_bytes(b"x")
    monkeypatch.setenv("GEMINI_API_KEY", "test")


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(telegram, "send", lambda t, **k: out.append(str(t)))
    monkeypatch.setattr(ceo, "start_make_now", lambda: True)
    return out


def _reels(n=12):
    with dbmod.connect() as db:
        for i in range(1, n + 1):
            m = {"views": 500 if i == 5 else 10, "youtube": {"views": 900 if i == 7 else 30}, "fetched_at": AT.isoformat()}
            db.execute("INSERT INTO reels (id, keyword, status, posted_at, plan_json, script_json, guide_path, insights_json) VALUES (?,?,?,?,?,?,?,?)",
                       (i, "GUIDE", "posted", (AT - timedelta(days=5)).isoformat(), json.dumps({"topic": f"T{i}", "series": "repo"}),
                        json.dumps(SCRIPT), "g.md", json.dumps(m)))


def test_asleep_says_exactly_what_is_missing_and_offers_nothing(monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    _reels()
    ok, missing = telugu.ready()
    assert not ok and "remotion/public/fonts/NotoSansTelugu.ttf" in missing[0] and "Gemini key" in missing[1]
    assert telugu.offer(AT) is None and digest.take("task") == []
    assert "can't make Telugu reels yet" in reel_desk.tap("telugu:5")
    with pytest.raises(RuntimeError, match="not set up"):
        telugu.voice_scenes(SCRIPT["scenes"], None)


def test_only_the_best_reels_once_a_month(awake):
    _reels()
    assert telugu.offer(AT) == "2 reels offered in Telugu" and telugu.offer(AT) is None
    (t,) = digest.take("task")
    assert [b[1] for b in t["buttons"]] == ["rl:telugu:5", "rl:telugu:7"]
    assert "don't know" in reel_desk.tap("telugu:3")  # never offered: no version of just any reel


def _asked():
    _reels()
    telugu.offer(AT)
    reel_desk.tap("telugu:5")


def test_his_tap_makes_a_new_reel_that_waits_for_his_ok(awake, sent, monkeypatch):
    made, cards = [], []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: TE)
    monkeypatch.setattr(produce, "produce", made.append)
    monkeypatch.setattr(ceo, "send_for_approval", cards.append)
    _asked()
    assert reel_desk.make_next() is True and made == cards == [13]
    with dbmod.connect() as db:
        r = db.execute("SELECT * FROM reels WHERE id=13").fetchone()
    s, plan = json.loads(r["script_json"]), json.loads(r["plan_json"])
    assert plan == {"topic": "T5", "lang": "te", "telugu_of": 5} and r["posted_at"] is None  # no series part counted twice
    assert s["hook"] == TE["hook"] and s["scenes"][0]["visual"] == {"type": "phone"} and s["hashtags"] == ["#ai"]
    assert "already made: reel #13" in reel_desk.tap("telugu:5") and reel_desk.make_next() is False
    assert hookpick.offer(13) == []  # no English first lines on a Telugu reel


@pytest.mark.parametrize("change,why", [
    ({"scenes": TE["scenes"][:1]}, "scenes"), ({"hook": "Your shop"}, "not in Telugu"),
    ({"hook": TE["hook"] + " 40%"}, "number"),
    ({"scenes": [TE["scenes"][0], {"narration": "కామెంట్ చేయండి"}]}, "comment word"),
])
def test_a_bad_translation_is_never_made(monkeypatch, change, why):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {**TE, **change})
    with pytest.raises(ValueError, match=why):
        telugu.translate(SCRIPT, "GUIDE")


def test_a_failure_leaves_the_original_alone_and_can_be_retried(awake, sent, monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: TE)
    monkeypatch.setattr(produce, "produce", lambda rid: 1 / 0)
    _asked()
    assert telugu.make_next() is True and "couldn't make reel #5" in sent[-1]
    with dbmod.connect() as db:
        assert db.execute("SELECT status FROM reels WHERE id=13").fetchone()[0] == "rejected"
        assert db.execute("SELECT status FROM reels WHERE id=5").fetchone()[0] == "posted"
    assert "Making reel #5" in reel_desk.tap("telugu:5")


def test_the_voice_keeps_whole_telugu_words_and_uses_the_telugu_models(awake, monkeypatch, tmp_path):
    used = []
    monkeypatch.setattr(tts_gemini, "speak", lambda t, s, v, models=None, mark_spent=True: used.append((v, models, mark_spent)) or (np.zeros(24000, "float32"), 24000))
    v = telugu.voice_scenes(TE["scenes"], tmp_path / "o", voice="gemini:Orus")
    assert [w["word"] for w in v["words"] if w["scene"] == 0] == TE["scenes"][0]["narration"].split()
    assert used[0] == ("Orus", telugu.MODELS, False) and len(v["durations"]) == 2 and (tmp_path / "o" / "voice.wav").is_file()


def test_a_rerender_of_a_telugu_reel_never_uses_the_english_voice(monkeypatch, tmp_path):
    monkeypatch.setattr(produce, "RENDERS", tmp_path)
    monkeypatch.setattr(voice, "voice_scenes", lambda *a, **k: pytest.fail("English voice"))
    monkeypatch.setattr(telugu, "voice_scenes", lambda *a, **k: 1 / 0)
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, plan_json, script_json) VALUES (1,'approved',?,?)", (json.dumps({"lang": "te"}), json.dumps(SCRIPT)))
    with pytest.raises(ZeroDivisionError):
        produce.produce_motion(1)


def test_telugu_running_out_does_not_take_the_english_voice_away(monkeypatch):
    class R:
        status_code, text = 429, "quota per day"
    monkeypatch.setattr(tts_gemini.requests, "post", lambda *a, **k: R())
    with pytest.raises(RuntimeError):
        tts_gemini.speak("x", models=telugu.MODELS, mark_spent=False)
    assert not tts_gemini.spent_today()


def test_no_telugu_reel_in_the_english_first_line_tests():
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, posted_at, ig_media_id, plan_json, script_json) VALUES (1,'posted',?,'m',?,'{}')",
                   (AT.isoformat(), dbmod.to_json({"lang": "te"})))
    assert hooktest.pick() is None


def test_the_font_faces_match_the_faces_they_extend():
    css = (telugu.ROOT / "remotion/src/components/Fonts.tsx").read_text(encoding="utf-8")
    face = lambda part: re.findall(r'font-family: "([^"]+)".*?\); (font-[^;]+);', part)  # noqa: E731
    lines = [x for x in css.splitlines() if x.startswith("@font-face")]
    assert face("\n".join(x for x in lines if "unicode-range" in x)) == face("\n".join(x for x in lines if "unicode-range" not in x))
