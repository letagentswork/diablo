"""Weekly series, voice rotation, the GitHub-backed tools carousel, music fallbacks, Instagram size check."""
import json

import pytest

from diablo import db as dbmod
from diablo import series


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, keyword, status, plan_json, script_json) VALUES (1, 'GUIDE', 'approved', ?, '{}')",
                   (json.dumps({"series": "pipelines", "angle": "use Make.com"}),))
        db.execute("INSERT INTO reels (id, keyword, status, plan_json, script_json) VALUES (2, 'GUIDE', 'approved', '{}', '{}')")


def test_series_days_and_brief():
    assert series.for_day(0, "reel") == "pipelines" and series.for_day(3, "carousel") == "tools"
    assert series.for_day(5, "reel") is None  # weekends stay normal
    assert "Agent Pipelines" in series.angle("pipelines", "use Make.com") and series.angle(None, "x") == "x"


def test_part_is_counted_once_when_posted():
    assert series.part_label(1) == "Agent Pipelines · Part 1"
    assert series.part_label(1) == "Agent Pipelines · Part 1"  # YouTube / a retry: same number
    assert series.part_label(2) == ""  # not a series reel


def test_style_follows_the_series_else_the_owner_pick():
    from diablo.db import kv_set

    assert series.style_for("pipelines") is None  # -> the reel style the owner tapped
    with dbmod.connect() as db:
        kv_set(db, "style:repo", "explainer")
    assert series.style_for("repo") == "explainer"


def test_voices_rotate_reel_by_reel_and_rerenders_keep_theirs():
    from diablo.production import produce

    with dbmod.connect() as db:
        rows = [dict(id=i, parent_id=None) for i in (1, 2)]
        picks = [produce.pick_voice(db, r) for r in rows]
        assert picks == ["gemini:Charon", "gemini:Orus"]
        db.execute("UPDATE reels SET production_json=? WHERE id=1", (json.dumps({"voice": "gemini:Charon"}),))
        assert produce.pick_voice(db, {"id": 1, "parent_id": None}) == "gemini:Charon"  # re-render: same voice
        assert produce.pick_voice(db, {"id": 3, "parent_id": 1}) == "gemini:Charon"  # hook variant: its parent's


def test_tools_carousel_names_and_stars_come_from_github(monkeypatch):
    from diablo.production import carousel

    repos = [{"repo": f"org/tool{i}", "name": f"tool{i}", "stars": 1000 * i + 500, "about": f"does thing {i}"} for i in range(1, 11)]
    repos.append({"repo": "x/ban-bypass", "name": "ban-bypass", "stars": 99000, "about": "evade bans"})
    monkeypatch.setattr(carousel, "github_tools", lambda q, n=25: repos)
    monkeypatch.setattr(carousel, "_reel", lambda rid: {"keyword": "GUIDE", "theme": "dark"})
    answers = iter([{"job": "automate your inbox", "query": "email automation"},
                    {"pick": list(range(1, 11)) + [11, 99], "cover": "10 free tools to automate your inbox", "accent": ["free"],
                     "bodies": {"1": "Sorts mail for you", "2": "INVENTED 99K stars"}, "caption": "Save this"}])
    monkeypatch.setattr(carousel.llm, "ask_json", lambda *a, **k: next(answers))
    plan = carousel.plan_tools(1)
    pts = [s for s in plan["slides"] if s["kind"] == "point"]
    assert len(pts) == 10 and pts[0]["headline"].startswith("tool1 · 1.5K stars") and pts[0]["kicker"] == "org/tool1"
    assert pts[0]["visual"] == {"type": "stat", "value": "1.5K", "label": "GitHub stars"}
    assert plan["slides"][-1]["kind"] == "cta" and plan["series"] == "tools"
    assert not any("ban-bypass" in s["headline"] for s in pts)  # only the 10 picked; bad numbers ignored


def test_no_music_track_means_no_youtube_copy(tmp_path):
    from diablo.production import music

    assert music.tracks() == [] and music.with_bed(tmp_path / "reel.mp4", 1) is None


def test_small_long_video_goes_to_instagram_as_is(tmp_path):
    from diablo.growth import veyron

    v = tmp_path / "long.mp4"
    v.write_bytes(b"x" * 1000)
    assert veyron.fit_for_instagram(v) == v
