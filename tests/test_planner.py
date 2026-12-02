"""Planner + goal: calendar planning, pacing, statuses, self-correction and the month image (all offline)."""
import copy
import json
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

import pytest

from diablo import config
from diablo import db as dbmod
from diablo.agents import goal, planner

IST = ZoneInfo("Asia/Kolkata")
TODAY = date(2026, 11, 29)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    s = copy.deepcopy(config.settings())
    s["goal"] = {"followers": 1000, "deadline": "2027-01-01", "start_date": "2026-11-28", "start_followers": 2}
    s["extras"] = {"carousel_days": ["tue", "thu", "sat"], "carousel_time": "13:00", "stories": True, "story_delay_min": 30}
    s.pop("planner", None)
    for mod in (planner, goal):
        monkeypatch.setattr(mod, "settings", lambda s=s: s)
    monkeypatch.setattr(planner, "_today", lambda: TODAY)
    monkeypatch.setattr(goal, "_today", lambda: TODAY)
    calls = []

    def fake_llm(prompt, **kw):
        calls.append(prompt)
        n = sum(1 for line in prompt.splitlines() if line[:1].isdigit() and " | 2026-" in line)
        return {"reels": [{"n": i, "topic": f"Topic {i}", "angle": f"Angle {i}", "idea_id": 1 if i == 1 else 999}
                          for i in range(1, n + 1)] + [{"n": 2, "topic": "dupe"}, {"bad": True}]}

    monkeypatch.setattr(planner.llm, "ask_json", fake_llm)
    monkeypatch.setattr(planner.analytics, "topic_boosts", lambda: {"topics": [], "hook_types": {}, "words": []})
    with dbmod.connect() as db:
        db.execute("INSERT INTO content_map (id, topic, summary, score, status) VALUES (1,'Inbox agent','x',12,'idea')")
        db.execute("INSERT INTO content_map (id, topic, summary, score, status) VALUES (2,'Lead scraper','y',8,'idea')")
    return {"settings": s, "calls": calls}


def _hist(rows):
    with dbmod.connect() as db:
        goal.ensure_tables(db)
        for d, n in rows:
            db.execute("INSERT INTO follower_history (date, instagram, posts) VALUES (?,?,1)", (d, n))


# ---------------------------------------------------------------- goal

def test_snapshot_stores_row(env, monkeypatch):
    seen = {}

    def fake_get(path, params=None, token=None):
        seen.update(path=path, params=params)
        return {"followers_count": 7, "media_count": 3}

    monkeypatch.setattr(goal.meta, "get", fake_get)
    monkeypatch.setattr(goal, "env", lambda name, required=True: "123" if name == "IG_USER_ID" else None)
    row = goal.snapshot()
    assert seen == {"path": "123", "params": {"fields": "followers_count,media_count"}}
    assert row["instagram"] == 7 and row["posts"] == 3 and row["youtube"] is None
    goal.snapshot()  # same day: upsert, not a second row
    assert len(goal.history()) == 1


def test_yt_subscribers(env, monkeypatch):
    from diablo.publish import youtube

    monkeypatch.setattr(goal, "env", lambda name, required=True: "tok")
    monkeypatch.setattr(youtube, "api", lambda m, p, params=None: {"items": [{"statistics": {"subscriberCount": "41"}}]})
    assert goal._yt_subscribers() == 41
    monkeypatch.setattr(youtube, "api", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quota")))
    assert goal._yt_subscribers() is None


def test_pace_without_data_is_honest(env):
    p = goal.pace()
    assert p["current"] == 2 and p["days_left"] == 33 and p["measured"] is False
    assert p["needed_per_day"] == 30.2 and p["status"] == "far_behind" and p["level"] == 3
    line = goal.daily_line(p)
    assert "2/1000" in line and "need 30/day" in line and "measuring" in line and "2 reels/day" in line


def test_pace_with_history(env):
    _hist([("2026-11-20", 100), ("2026-11-22", 160), ("2026-11-29", 300)])
    p = goal.pace()
    assert p["actual_per_day"] == 20.0 and p["window_days"] == 7  # base = the latest row 7+ days back
    assert p["needed_per_day"] == round(700 / 33, 1) and p["projected"] == 300 + 20 * 33
    assert p["status"] == "on_track" and p["level"] == 0  # 20 / 21.2 = 0.94
    assert goal.level_for(1.2) == ("ahead", 0) and goal.level_for(0.95) == ("on_track", 0)
    assert goal.level_for(0.7) == ("behind", 1) and goal.level_for(0.4) == ("behind", 2) and goal.level_for(None)[1] == 3
    assert "last 7d +20/day" in goal.daily_line(p)


def test_goal_reached_and_escalation(env):
    _hist([("2026-11-29", 1200)])
    p = goal.pace()
    assert p["remaining"] == 0 and p["level"] == 0 and "goal reached" in goal.daily_line(p)
    assert goal.escalation(9)["reels_per_day"] == 2 and goal.escalation(-1)["level"] == 0
    env["settings"]["goal"]["max_level"] = 1
    _hist([("2026-11-30", 1)])
    assert goal.pace(date(2026, 11, 30))["level"] == 1


# ---------------------------------------------------------------- planning

def test_plan_month_default_cadence(env):
    slots = planner.plan_month(2026, 12, level=0)
    reels = [s for s in slots if s["format"] == "reel"]
    stories = [s for s in slots if s["format"] == "story"]
    cars = [s for s in slots if s["format"] == "carousel"]
    assert len(reels) == 31 and all(r["slot_time"] == "19:00" and r["platforms"] == "instagram,youtube" for r in reels)
    assert len(stories) == 31 and all(s["slot_time"] == "19:30" and s["platforms"] == "instagram" for s in stories)
    # carousels post the day after tue/thu/sat -> wed/fri/sun at 13:00, sourced from the previous day's reel
    tools = [c for c in cars if c.get("series") == "tools"]
    cars = [c for c in cars if not c.get("series")]
    assert {date.fromisoformat(c["date"]).strftime("%a") for c in cars} == {"Wed", "Fri", "Sun"}
    assert {date.fromisoformat(c["date"]).strftime("%a") for c in tools} == {"Thu"} and tools[0]["source_id"]  # anchored to Wednesday's reel (posting time only)
    # weekly series: Monday's reel is Agent Pipelines, Friday's is Free Repo Friday, weekends none
    series = {date.fromisoformat(r["date"]).strftime("%a"): r.get("series") for r in reels}
    assert series["Mon"] == "pipelines" and series["Fri"] == "repo" and series["Sun"] is None
    by_id = {s["id"]: s for s in slots}
    c = cars[0]
    assert by_id[c["source_id"]]["date"] == "2026-12-01" and c["topic"] == by_id[c["source_id"]]["topic"]
    assert [r["theme"] for r in reels[:4]] == ["light", "dark", "light", "dark"]
    assert reels[0]["topic"] == "Topic 1" and reels[0]["idea_id"] == 1 and reels[1]["idea_id"] is None  # 999 invalid
    assert all(by_id[s["source_id"]]["format"] == "reel" for s in stories)
    assert len(env["calls"]) == 1 and "Inbox agent" in env["calls"][0]


def test_plan_month_escalated_and_capped(env):
    env["settings"]["planner"] = {"max_items_per_day": 4}
    slots = planner.plan_month(2026, 12, level=3)
    day = [s for s in slots if s["date"] == "2026-12-01"]
    assert len(day) == 4  # 2 reels + daily carousel + 1 story, second story dropped by the cap
    assert sorted(s["slot_time"] for s in day if s["format"] == "reel") == ["13:00", "19:00"]
    assert [s["slot_time"] for s in day if s["format"] == "carousel"] == ["10:00"]  # 13:00 collides with a reel
    tests = [s for s in slots if s["format"] == "reel" and s["notes"] == "posting-time test"]
    assert tests and all(s["slot_time"] in ("09:00", "21:00") for s in tests)


def test_llm_failure_falls_back_to_ideas(env, monkeypatch):
    monkeypatch.setattr(planner.llm, "ask_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("quota")))
    reels = [s for s in planner.plan_month(2026, 12, level=0) if s["format"] == "reel"]
    assert [r["topic"] for r in reels[:3]] == ["Inbox agent", "Lead scraper", None]
    assert planner.topic_for(reels[2]) is None and planner.topic_for(reels[0]) == "Inbox agent"


def test_replan_keeps_progress(env):
    slots = planner.plan_month(2026, 12, level=0)
    r1 = next(s for s in slots if s["date"] == "2026-12-01" and s["format"] == "reel")
    planner.link_slot(r1["id"], status="approved")
    out = planner.replan(today=date(2026, 11, 30), level=3)
    assert planner.get(r1["id"])["status"] == "approved"
    dec1 = [s for s in planner.month_slots(2026, 12) if s["date"] == "2026-12-01"]
    assert sum(s["format"] == "reel" for s in dec1) == 2 and len(dec1) <= 5
    st = next(s for s in dec1 if s["format"] == "story" and s["slot_time"] == "19:30")
    assert st["source_id"] == r1["id"]  # story re-attached to the kept reel
    assert all(s["date"] >= "2026-12-01" for s in out)


def test_due_to_make_batch(env):
    planner.plan_month(2026, 12, level=0)
    at = datetime(2026, 12, 1, 6, 0, tzinfo=IST)
    due = planner.due_to_make(at)
    assert [(d["format"], d["date"]) for d in due] == [("reel", "2026-12-01"), ("carousel", "2026-12-02"), ("story", "2026-12-01")]
    assert due[1]["make_date"] == "2026-12-01"
    late = planner.due_to_make(datetime(2026, 12, 1, 20, 0, tzinfo=IST))  # today's reel/story time has passed
    assert [(d["format"], d["date"]) for d in late] == [("carousel", "2026-12-02")]
    assert planner.slot_due_utc(due[0]) == datetime(2026, 12, 1, 13, 30, tzinfo=timezone.utc)


def test_link_and_sync(env):
    slots = planner.plan_month(2026, 12, level=0)
    reel = next(s for s in slots if s["date"] == "2026-12-01" and s["format"] == "reel")
    story = next(s for s in slots if s["source_id"] == reel["id"] and s["format"] == "story")
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, status, created_at) VALUES (5, 'scripted', 'x')")
        from diablo.production import carousel
        carousel.ensure_tables(db)
        db.execute("INSERT INTO extras (id, reel_id, kind, status) VALUES (9, 5, 'story', 'awaiting_approval')")
    out = planner.link_slot(reel["id"], reel_id=5)
    assert out["status"] == "making"
    with dbmod.connect() as db:
        assert json.loads(db.execute("SELECT production_json FROM reels WHERE id=5").fetchone()[0]) == {"theme": "light"}
        assert db.execute("SELECT status FROM content_map WHERE id=1").fetchone()[0] == "planned"
        db.execute("UPDATE reels SET status='posted' WHERE id=5")
    changes = planner.sync_statuses(at=datetime(2026, 12, 1, 8, 0, tzinfo=IST))
    assert {"id": reel["id"], "from": "making", "to": "posted"} in changes
    assert planner.get(story["id"])["extra_id"] == 9 and planner.get(story["id"])["status"] == "awaiting_approval"
    # a day later, slots that passed without content are marked skipped (missed)
    planner.sync_statuses(at=datetime(2026, 12, 3, 8, 0, tzinfo=IST))
    r2 = next(s for s in slots if s["date"] == "2026-12-02" and s["format"] == "reel")
    assert planner.get(r2["id"])["status"] == "skipped"
    with pytest.raises(ValueError):
        planner.link_slot(reel["id"], status="bogus")


# ---------------------------------------------------------------- self-correction

def _perf(n, theme_scores=None, hours=None, visuals=None, ratios=None):
    out = []
    for i in range(n):
        theme = "dark" if i % 2 else "light"
        out.append({"id": i + 1, "theme": theme, "score": (theme_scores or {}).get(theme, 100),
                    "ratio": (ratios[i] if ratios else 1.0), "hour_ist": (hours[i] if hours else 19),
                    "visuals": (visuals[i] if visuals else []), "hook_type": "question", "totals": {"views": 100}, "watch_s": 5,
                    "posted_at": f"2026-12-{i + 1:02d}T13:30:00+00:00", "topic": f"t{i}"})
    return out


def test_corrections_need_enough_data(env, monkeypatch):
    monkeypatch.setattr(planner.analytics, "performance", lambda min_hours=0: _perf(5, {"dark": 900}))
    assert planner.corrections() == [] and planner.prefs() == {}


def test_corrections_theme_hour_visuals(env, monkeypatch):
    planner.plan_month(2026, 12, level=0)
    hours = [13, 13, 19, 19, 13, 19, 13, 19]
    ratios = [2.0, 1.8, 0.6, 0.7, 2.2, 0.5, 1.9, 0.6]
    visuals = [["stat"], ["stat"], ["flow"], ["flow"], ["stat"], ["flow"], [], []]
    perf = _perf(8, {"light": 100, "dark": 140}, hours, visuals, ratios)
    monkeypatch.setattr(planner.analytics, "performance", lambda min_hours=0: perf)
    monkeypatch.setattr(planner.analytics, "topic_boosts", lambda: {"words": ["inbox", "leads"]})
    lines = planner.corrections()
    text = "\n".join(lines)
    assert "dark theme (2 dark : 1 light)" in text
    assert "Moving reels to 13:00: 4 of the last 4 top reels" in text
    assert "fewer 'flow'" in text and "more 'stat'" in text and "inbox, leads" in text
    p = planner.prefs()
    assert p["theme_pattern"] == ["dark", "dark", "light"] and p["reel_time"] == "13:00"
    assert "Avoid these visual types: flow." in planner.prompt_notes()
    fut = [s for s in planner.month_slots(2026, 12) if s["format"] == "reel"]
    assert all(s["slot_time"] == "13:00" for s in fut)
    assert [s["theme"] for s in fut[:3]].count("dark") == 2
    st = [s for s in planner.month_slots(2026, 12) if s["format"] == "story"]
    assert all(s["slot_time"] == "13:30" for s in st)
    assert planner.corrections() == []  # nothing new -> no repeated messages


def test_hour_never_leaves_allowed_window(env, monkeypatch):
    perf = _perf(8, hours=[3, 3, 19, 19, 3, 19, 3, 19], ratios=[3, 3, 1, 1, 3, 1, 3, 1])
    monkeypatch.setattr(planner.analytics, "performance", lambda min_hours=0: perf)
    planner.corrections()
    assert "reel_time" not in planner.prefs()


# ---------------------------------------------------------------- views

def test_week_text_and_image(env, tmp_path):
    assert "Nothing planned" in planner.week_text(date(2026, 12, 1))
    slots = planner.plan_month(2026, 12, level=0)
    planner.link_slot(slots[0]["id"], status="posted")
    text = planner.week_text(date(2026, 12, 1))
    assert "Tue 01 Dec" in text and "19:00 🎬 Reel ☀️ IG+YT · Topic 1" in text and "✅ posted" in text
    from PIL import Image

    path = planner.month_image(2026, 12, tmp_path / "cal.png")
    with Image.open(path) as im:
        assert im.size == (1080, 1350)
