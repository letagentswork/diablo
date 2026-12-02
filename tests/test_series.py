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
    assert len(pts) == 8 and len(plan["slides"]) == 10  # Instagram takes at most 10 images
    assert plan["slides"][0]["headline"].startswith("8 free tools")  # the cover says the real count
    assert pts[0]["headline"].startswith("tool1 · 1.5K stars") and pts[0]["kicker"] == "org/tool1"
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


def test_series_test_buttons_only_touch_that_series():
    from diablo.production import style_test

    assert style_test.buttons("info", "repo") == [[("✅ Use this style", "style:info:repo"),
                                                   ("Keep the current look", "style:keep:repo")]]
    assert style_test.buttons("pipeline", None)[0][1][1] == "style:keep"
    assert "reels keep" in style_test.pick("keep") and series.style_for("repo") is None
    assert "Free Repo Friday reels only" in style_test.caption({"id": 1}, {}, "info", "gemini:Charon", "repo")


def test_prepare_drops_the_series_when_no_repo_and_tests_dont_use_one_up(monkeypatch):
    from diablo.production import carousel

    monkeypatch.setattr(carousel, "github_tools", lambda q, n=25: [])
    assert series.prepare("repo") is None  # -> a normal reel, no "Free Repo Friday" label on unrelated content
    monkeypatch.setattr(carousel, "github_tools", lambda q, n=25: [
        {"repo": "a/big", "name": "big", "stars": 9000, "about": "y", "created": "2020-01-01"}])
    assert series.prepare("repo", record=False)["repo"]["repo"] == "a/big"
    assert series.pick_repo()["repo"] == "a/big"  # the test didn't mark it covered
    assert series.prepare("pipelines", "use Make")["series"] == "pipelines"


def test_a_failing_new_look_falls_back_to_the_classic_reel(monkeypatch, tmp_path):
    import subprocess

    from diablo.production import motion

    drawn = []

    def draw(comp, *a):
        drawn.append(comp)
        if comp != "Reel":
            raise RuntimeError("Remotion failed")

    monkeypatch.setattr(motion, "_draw", draw)
    monkeypatch.setattr(motion, "ensure_deps", lambda: None)
    monkeypatch.setattr(motion, "write_sfx", lambda f: None)
    monkeypatch.setattr(motion, "build_props", lambda *a: {"beats": []})
    monkeypatch.setattr(motion, "REMOTION", tmp_path)
    (tmp_path / "public").mkdir()
    wav = tmp_path / "v.wav"
    wav.write_bytes(b"x")
    motion.render({}, {"path": str(wav)}, "K", tmp_path, "t", style="info")
    assert drawn == ["Info", "Reel"]

    def stuck(comp, *a):
        raise subprocess.TimeoutExpired("npx", 1200)

    monkeypatch.setattr(motion, "_draw", stuck)
    import pytest as _p

    with _p.raises(subprocess.TimeoutExpired):  # a stuck render isn't re-run in another look
        motion.render({}, {"path": str(wav)}, "K", tmp_path, "t", style="info")


def test_old_calendar_days_get_their_series_without_a_replan():
    from datetime import date

    from diablo.agents import planner

    with dbmod.connect() as db:
        planner.ensure_tables(db)
        for d, t, f in [("2026-12-03", "10:00", "carousel"), ("2026-12-04", "09:00", "reel"), ("2026-12-04", "18:00", "reel"),
                        ("2026-12-05", "09:00", "reel")]:
            db.execute("INSERT INTO calendar (date, slot_time, format, status, source_id) VALUES (?,?,?,'planned',7)", (d, t, f))
        assert planner.tag_series(db, date(2026, 12, 3)) == 2
        got = {(r[0], r[1]): r[2] for r in db.execute("SELECT date, slot_time, series FROM calendar")}
        assert got[("2026-12-03", "10:00")] == "tools" and got[("2026-12-04", "09:00")] == "repo"
        assert got[("2026-12-04", "18:00")] is None and got[("2026-12-05", "09:00")] is None  # Saturday: none
        assert planner.tag_series(db, date(2026, 12, 3)) == 0  # done once


def test_fact_check_answer_in_any_shape_never_crashes_the_script():
    from diablo.agents.script import _as_check

    assert _as_check([{"claim": "x", "problem": "y", "fix": "z"}]) == {"passed": False, "issues": [{"claim": "x", "problem": "y", "fix": "z"}]}
    assert _as_check([{"passed": True, "issues": []}])["passed"] is True
    assert _as_check(None) == {"passed": False, "issues": []} and _as_check({"passed": "yes"})["passed"] is False
