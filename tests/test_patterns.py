"""The script writer is told what our best reel on each platform did, only once there is enough to go by."""
import json
from datetime import datetime, timedelta, timezone

from diablo import db as dbmod
from diablo.agents import patterns, script


def _p(i, ig, yt, hook="A plain line about a tool that we like", seconds=50.0, visuals=("terminal",), hook_type="list", hour=9):
    return {"id": i, "topic": f"Thing {i}", "hook": hook, "hook_type": hook_type, "seconds": seconds, "visuals": list(visuals),
            "hour_ist": hour, "metrics": {"views": ig, **({"youtube": {"views": yt}} if yt is not None else {})}}


def _set():
    rest = [_p(i, 10, 30) for i in range(1, 11)]
    return rest + [_p(90 + k, 100 + k, 35, f"Why do you lose {k} calls?", 24.0, ("flow", "stat"), "question", 19) for k in range(5)]


def test_not_enough_reels_says_nothing():
    assert patterns.guidance(_set()[-9:]) == "" and patterns.guidance([]) == ""


def test_nothing_stands_out_says_nothing():
    assert patterns.guidance([_p(i, 10 + i % 3, 30) for i in range(20)]) == ""


def test_the_best_reel_is_named_concretely_per_platform():
    text = patterns.guidance(_set())
    assert 'Instagram: our best reel (#94, 104 views; our middle reel gets 10) opened with "Why do you lose 4 calls?"' in text
    assert "asks a question" in text and "ran 24 seconds" in text and "showed flow, stat" in text and "19:00" in text
    assert "YouTube" not in text  # there every reel did about the same
    assert "never reuse the line" in text


def test_shared_traits_are_what_the_others_lack():
    b = patterns.best(_set(), 0)
    assert "hook type question" in b["shared"] and not any("terminal" in t for t in b["shared"]) and len(b["shared"]) <= 4


def test_missing_youtube_numbers_are_left_out():
    assert patterns.best([_p(i, 10, None) for i in range(20)], 1) is None


def test_it_reaches_the_script_prompt():
    at = datetime.now(timezone.utc) - timedelta(days=5)
    with dbmod.connect() as db:
        for p in _set():
            db.execute("INSERT INTO reels (id, status, posted_at, plan_json, script_json, production_json, insights_json) VALUES (?,?,?,?,?,?,?)",
                       (p["id"], "posted", at.isoformat(), json.dumps({"topic": p["topic"], "preferred_hook_type": p["hook_type"]}),
                        json.dumps({"hook": p["hook"]}), json.dumps({"duration": p["seconds"], "visuals": p["visuals"]}),
                        json.dumps({**p["metrics"], "fetched_at": at.isoformat()})))
    assert "our best reel (#94" in script._planner_notes()


def test_no_numbers_no_notes():
    assert script._planner_notes() == ""


def test_topic_words_drop_what_every_topic_has():
    assert patterns.topic_words("AI agents for hotel bookings. Angle: whatsapp") == {"hotel", "booking"}
