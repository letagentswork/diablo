"""The "10 Free Tools" ToolsDeck: repo card facts from GitHub only, deck selection, and the fallbacks."""
import json

import pytest

from diablo import db as dbmod
from diablo.production import carousel


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect() as db:
        db.execute("INSERT INTO reels (id, keyword, status, plan_json, script_json) VALUES (1, 'GUIDE', 'approved', '{}', '{}')")


def _plan(monkeypatch):
    repos = [{"repo": f"org/tool{i}", "name": f"tool{i}", "stars": 1000 * i + 500, "about": f"does thing {i}",
              "lang": "Go", "license": "MIT", "topics": ["ai", "mail", "x", "y", "z"]} for i in range(1, 11)]
    monkeypatch.setattr(carousel, "github_tools", lambda q, n=25: repos)
    monkeypatch.setattr(carousel, "_reel", lambda rid: {"keyword": "GUIDE", "theme": "dark"})
    answers = iter([{"job": "automate your inbox", "query": "email automation"},
                    {"pick": list(range(1, 11)), "cover": "10 free tools to automate your inbox", "accent": ["free"],
                     "bodies": {"1": "Sorts mail for you, replaces Superhuman", "2": "INVENTED 99K stars"}, "caption": "Save this"}])
    monkeypatch.setattr(carousel.llm, "ask_json", lambda *a, **k: next(answers))
    return carousel.plan_tools(1)


def test_tool_slides_carry_github_repo_facts(monkeypatch):
    plan = _plan(monkeypatch)
    pts = [s for s in plan["slides"] if s["kind"] == "point"]
    assert plan["deck"] == "ToolsDeck" and plan["slides"][0]["issue"] == 1
    assert pts[0]["repo"] == {"repo": "org/tool1", "about": "does thing 1", "stars": 1500, "lang": "Go", "license": "MIT",
                              "topics": ["ai", "mail", "x", "y"]}
    assert pts[1]["repo"]["stars"] == 2500  # the model's "99K" never reaches the card
    assert pts[0]["replaces"] == "Superhuman" and pts[0]["body"] == "Sorts mail for you"
    assert "replaces" not in pts[1]
    assert _plan(monkeypatch)["slides"][0]["issue"] == 2  # issue number counts up week by week


def test_render_uses_the_plan_deck_and_falls_back_to_classic(monkeypatch, tmp_path):
    calls = []

    def fake(comp, slides, theme, out, prefix):
        calls.append(comp)
        if comp == "ToolsDeck":
            raise RuntimeError("remotion broke")
        return [tmp_path / "slide-01.jpg"]

    monkeypatch.setattr(carousel, "_render_deck", fake)
    assert carousel.render_carousel({"slides": [], "deck": "ToolsDeck"}, "dark", tmp_path) == [tmp_path / "slide-01.jpg"]
    assert calls == ["ToolsDeck", "CarouselDeck"]
    calls.clear()
    carousel.render_carousel({"slides": []}, None, tmp_path)  # other carousels: classic deck only
    assert calls == ["CarouselDeck"]


def test_tools_day_falls_back_to_the_normal_carousel(monkeypatch, tmp_path):
    def boom(rid):
        raise RuntimeError("GitHub down")

    monkeypatch.setattr(carousel, "plan_tools", boom)
    monkeypatch.setattr(carousel, "plan_carousel", lambda rid: {"extra_id": 7, "theme": "light", "slides": []})
    monkeypatch.setattr(carousel, "RENDERS", tmp_path)
    rendered = []
    monkeypatch.setattr(carousel, "render_carousel", lambda plan, theme, out: rendered.append(plan) or [])
    monkeypatch.setattr(carousel, "_set", lambda *a, **k: None)
    assert carousel.make(1, "carousel", preview=False, series="tools") == 7
    assert rendered and "deck" not in rendered[0]
    assert json.dumps(rendered[0])  # plain plan, renders as the classic deck
