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


def test_repo_cards_use_github_facts_never_the_script(monkeypatch):
    from diablo.production import motion

    known = {"repo": "org/tool", "stars": 4200, "about": "real", "lang": "Go", "license": "MIT", "topics": ["ai"]}
    v = motion.fill_repo({"type": "repo", "repo": "org/tool", "stars": 999999}, known)
    assert v["stars"] == 4200 and v["about"] == "real"
    monkeypatch.setattr(motion, "repo_facts", lambda name: None)  # GitHub unreachable / unknown repo
    assert motion.fill_repo({"type": "repo", "repo": "x/made-up"}, None)["type"] == "orbit"


def test_render_extras_and_series_scoped_style_tap(monkeypatch):
    from diablo.production import style_test

    with dbmod.connect() as db:
        db.execute("UPDATE reels SET plan_json=? WHERE id=2", (json.dumps({"series": "repo", "repo": {"repo": "a/b", "stars": 5}}),))
        r = db.execute("SELECT * FROM reels WHERE id=2").fetchone()
    assert series.render_extras(r) == {"eyebrow": "Free Repo Friday", "repo": {"repo": "a/b", "stars": 5}}
    assert "Free Repo Friday" in style_test.pick("info:repo")
    assert series.style_for("repo") == "info" and series.style_for("pipelines") is None  # only that series changed
    assert "keeps" in style_test.pick("keep:repo") and series.style_for("repo") == "info"


def test_pick_repo_skips_covered_and_small_repos(monkeypatch):
    from diablo.production import carousel

    monkeypatch.setattr(carousel, "github_tools", lambda q, n=25: [
        {"repo": "a/small", "name": "small", "stars": 400, "about": "x", "created": "2020-01-01"},
        {"repo": "a/big", "name": "big", "stars": 9000, "about": "y", "created": "2020-01-01"}])
    assert series.pick_repo()["repo"] == "a/big"
    assert series.pick_repo() is None  # covered already, the small one is too small


def test_repo_filter_drops_shady_new_or_bought_star_repos():
    ok = {"repo": "a/n8n", "name": "n8n", "about": "workflow automation", "stars": 150000, "created": "2019-06-22"}
    assert series.repo_ok(ok, "2026-12-02")
    assert not series.repo_ok({**ok, "about": "Reverse engineer anything"}, "2026-12-02")
    assert not series.repo_ok({**ok, "created": "2026-10-01"}, "2026-12-02")  # too new
    assert not series.repo_ok({**ok, "stars": 486740, "created": "2025-12-01"}, "2026-12-02")  # 1300+ stars a day
    assert series.mentions({"scenes": [{"narration": "Meet N8N, free."}]}, ok)
    assert not series.mentions({"scenes": [{"narration": "Browser use is great."}]}, ok)
