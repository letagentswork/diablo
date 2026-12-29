"""Two reels a week for owners of small Indian businesses: a problem they have today, no invented results."""
import re
from datetime import date, timedelta

from diablo import series
from diablo.agents import planner


def test_two_fixed_days_a_week():
    monday = date(2099, 1, 5)
    slots = planner._skeleton([monday + timedelta(days=i) for i in range(7)], 0, [], {})
    reels = [s for s in slots if s["format"] == "reel"]
    assert [i for i, s in enumerate(reels) if s.get("series") == "owners"] == [3, 5] and len(reels) == 7
    assert any(s["format"] == "carousel" and s.get("series") == "tools" for s in slots)  # Free Tools Thursday is still there


def test_the_four_trades_take_turns_and_a_style_test_uses_none_up():
    first = series.prepare("owners", record=False)
    got = [series.prepare("owners") for _ in range(4)]
    assert first["topic"] == got[0]["topic"]
    assert [re.match(r"For (.+?) owners", p["topic"]).group(1) for p in got] == ["clinic", "small hotel", "shop", "restaurant"]
    assert all(p["series"] == "owners" and "never invent a business, a result" in p["angle"] for p in got)


def test_no_case_carries_a_number_or_a_claim():
    for who, problem, agent in series.OWNER_CASES:
        text = f"{problem} {agent}"
        assert not re.search(r"\d|%|₹|saved|increased|doubled", text), text
    assert {c[0] for c in series.OWNER_CASES} == {"clinic", "small hotel", "shop", "restaurant"}


def test_the_reel_says_the_series_name():
    import json

    assert series.render_extras({"id": 1, "plan_json": json.dumps({"series": "owners"})}) == {"eyebrow": "For Business Owners"}
