"""We Built This: fictional sample businesses rotate, the concept site never hits the network, never raises."""
import json

import pytest

from diablo import db as dbmod
from diablo import llm
from diablo.production import showcase


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")


def test_pick_rotates_through_fictional_samples():
    names = {s["name"] for s in showcase.SAMPLES}
    a, b = showcase.pick(), showcase.pick()
    assert a["name"] != b["name"] and {a["name"], b["name"]} <= names
    assert a["sample"] is True and a["domain"].endswith(".offdefault.site")
    json.dumps(a)  # JSON-able
    with dbmod.connect() as db:
        assert dbmod.kv_get(db, "showcase_turn") == "2"
    seen = {showcase.pick()["name"] for _ in range(len(showcase.SAMPLES))}
    assert seen == names


def test_angle_is_about_this_sample():
    biz = showcase.pick()
    text = showcase.angle(biz)
    assert biz["name"] in text and "SAMPLE" in text and biz["cost"] in text and all(s in text for s in biz["sections"])


def test_site_falls_back_to_template_when_llm_fails(tmp_path, monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("no brain")

    monkeypatch.setattr(llm, "ask", boom)
    biz = showcase.pick()
    p = showcase.site_html(biz, tmp_path / "out")
    html = p.read_text(encoding="utf-8")
    assert p.exists() and biz["name"].replace("&", "&amp;") in html
    assert "http" not in html.lower() and "<script" not in html.lower()
    assert html.count("<section") == len(biz["sections"])


def test_bad_llm_output_uses_template(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "ask", lambda *a, **k: "Sorry, I can't.")
    p = showcase.site_html(showcase.pick(), tmp_path)
    assert "Concept site by Offdefault" in p.read_text(encoding="utf-8")


def test_llm_output_is_sanitised(tmp_path, monkeypatch):
    raw = ("Here you go:\n<!doctype html><html><head><meta charset='utf-8'>"
           "<link rel='stylesheet' href='https://fonts.googleapis.com/css?family=X'>"
           "<style>@import url('https://evil.example/a.css'); .h{background:url(https://img.example/a.jpg)} "
           ".k{background:url(//cdn.example/b.png)}</style>"
           "<script src='https://cdn.example/x.js'></script><script>alert(1)</script></head>"
           "<body onload='go()'><section><img src='https://img.example/p.png'><a href='//x.example'>x</a>"
           "<svg xmlns='http://www.w3.org/2000/svg'></svg>" + "<p>Lovely cafe.</p>" * 120 +
           "</section><section>Menu</section></body></html> trailing")
    monkeypatch.setattr(llm, "ask", lambda *a, **k: raw)
    html = showcase.site_html(showcase.pick(), tmp_path).read_text(encoding="utf-8")
    low = html.lower()
    assert "lovely cafe" in low and "concept site by offdefault" not in low  # the model's page, not the template
    for bad in ("http", "<script", "<link", "@import", "onload", "//cdn", "//x.example", "trailing"):
        assert bad not in low, bad
    assert "section{height:1000px" in html  # the reel's scroll maths is enforced
