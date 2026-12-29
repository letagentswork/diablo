"""Every second We Built This reel shows the demo site being put together, always for a made-up business."""
import json

from diablo import series
from diablo.production import showcase


def test_every_second_one_is_a_build_and_the_business_is_a_sample():
    got = [showcase.pick() for _ in range(4)]
    assert [bool(b.get("build")) for b in got] == [False, True, False, True]
    assert all(b["name"] in {s["name"] for s in showcase.SAMPLES} for b in got)
    assert not any("build" in s for s in showcase.SAMPLES)  # the samples themselves are never changed


def test_the_build_brief_goes_section_by_section_and_claims_nothing():
    showcase.pick()
    b = showcase.pick()
    text = showcase.angle(b)
    assert "section by section" in text and "fictional, not a client" in text and "No invented clients" in text
    assert all(s in text for s in b["sections"]) and f"({len(b['sections'])} scenes)" in text
    assert "section by section" not in showcase.angle({**b, "build": False})


def test_the_flag_reaches_the_video(monkeypatch, tmp_path):
    monkeypatch.setattr(showcase, "site_html", lambda site, out: tmp_path / "site.html")
    showcase.pick()
    plan = series.prepare("built")
    assert series.render_extras({"id": 1, "plan_json": json.dumps(plan)})["extra"]["build"] is True
