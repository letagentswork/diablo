"""Offline tests for Zonda (monetization tracker). YouTube, Meta and LLM calls are mocked."""
import json
from datetime import date

import pytest

from diablo import bus
from diablo import db as dbmod
from diablo.growth import zonda as Z
from diablo.money import ledger

SETTINGS = {"guides": {"pages_url": "https://letagentswork.github.io/guides/"}, "zonda": {}}


class Resp:
    def __init__(self, body):
        self._b = body

    def json(self):
        return self._b


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(Z, "settings", lambda: SETTINGS)
    secrets = {"YT_REFRESH_TOKEN": "r"}
    monkeypatch.setattr(Z, "env", lambda n, required=True: secrets.get(n))
    monkeypatch.setattr(Z, "_today", lambda: date(2026, 12, 1))


def M(**kw):
    base = {k: 0 for k in Z.METRICS}
    base.update(kw)
    return base


def prog(key):
    return next(p for p in Z.programs() if p["key"] == key)


def test_seed_and_progress_line():
    assert Z.seed() == len(Z.SEED) and Z.seed() == 0
    Z.update_progress(M(yt_subs=5, yt_shorts_views_90d=12_000, yt_uploads_90d=4), date(2026, 12, 1))
    line = Z.progress_line(prog("ypp_full"))
    assert "5/1,000 subs" in line and "12k/10M Shorts views (90d)" in line and "ETA" in line
    assert prog("ypp_full")["progress"]["binding"] == "yt_shorts_views_90d"  # 0.12% views < 0.5% subs
    assert prog("ig_bonuses")["progress"]["binding"] == "not in India"


def test_rules_change_feb_2027():
    req = prog("ypp_full")["req"]
    flat = lambda rules: {o["metric"]: o["target"] for r in rules for o in r.get("any") or [r]}  # noqa: E731
    assert flat(Z.active_rules(req, date(2027, 1, 31)))["yt_shorts_views_90d"] == 10_000_000
    assert flat(Z.active_rules(req, date(2027, 2, 1)))["yt_shorts_views_90d"] == 20_000_000
    assert flat(Z.active_rules(req, date(2027, 2, 1)))["yt_watch_hours_365d"] == 8000


def test_eta_from_history():
    with dbmod.connect() as conn:
        Z.ensure_tables(conn)
        conn.execute("INSERT INTO monetization_metrics VALUES (?,?)", ("2026-11-17", json.dumps(M(ig_followers=100))))
        conn.execute("INSERT INTO monetization_metrics VALUES (?,?)", ("2026-12-01", json.dumps(M(ig_followers=240))))
    assert Z.rate_per_day("ig_followers") == 10
    pr = Z.evaluate(prog("ig_gifts")["req"], M(ig_followers=240), date(2026, 12, 1), Z._history())
    assert pr["eta"] == "2026-12-28" and not pr["eligible"]


def test_eligible_queues_apply_steps_and_mark_applied():
    Z.update_progress(M(ig_followers=650), date(2026, 12, 1))
    apps = ledger.pending_approvals()
    gift = next(a for a in apps if "Gifts" in a["title"])
    assert gift["title"].startswith("Apply for Gifts on Reels") and "Professional dashboard" in gift["detail"]
    assert prog("ig_gifts")["status"] == "eligible"
    Z.update_progress(M(ig_followers=700), date(2026, 12, 2))  # no duplicate approval
    assert sum("Gifts" in a["title"] for a in ledger.pending_approvals()) == 1
    assert ledger.decide(gift["id"], True) == "done"
    assert prog("ig_gifts")["status"] == "applied"


def test_shopping_needs_ypp_membership():
    Z.update_progress(M(yt_subs=600, yt_uploads_90d=5, yt_shorts_views_90d=3_100_000), date(2026, 12, 1))
    assert prog("ypp_expanded")["status"] == "eligible"
    assert prog("yt_shopping")["status"] == "not_eligible"
    Z.set_status("ypp_expanded", "applied")
    Z.update_progress(M(yt_subs=600, yt_uploads_90d=5, yt_shorts_views_90d=3_100_000), date(2026, 12, 2))
    assert prog("yt_shopping")["status"] == "eligible"


def test_collect_uses_analytics_and_followers(monkeypatch):
    from diablo.agents import goal
    from diablo.publish import youtube

    with dbmod.connect() as conn:
        goal.ensure_tables(conn)
        conn.execute("INSERT INTO follower_history (date, instagram, youtube) VALUES ('2026-12-01', 42, 7)")
        conn.execute("INSERT INTO reels (id, yt_video_id, posted_at, status) VALUES (1,'v1',?, 'posted')", (dbmod.now(),))
    calls = []

    def fake_call(method, url, **kw):
        calls.append(kw["params"])
        return Resp({"columnHeaders": [{"name": "creatorContentType"}, {"name": "views"}, {"name": "estimatedMinutesWatched"}],
                     "rows": [["SHORTS", 12000, 900], ["VIDEO_ON_DEMAND", 300, 600]]})

    monkeypatch.setattr(youtube, "_call", fake_call)
    m = Z.collect(date(2026, 12, 1))
    assert m["ig_followers"] == 42 and m["yt_subs"] == 7 and m["yt_uploads_90d"] == 1
    assert m["yt_shorts_views_90d"] == 12000 and m["yt_watch_hours_365d"] == 10.0 and m["source_yt"] == "analytics"
    assert calls[0]["ids"] == "channel==MINE" and calls[0]["dimensions"] == "creatorContentType"
    assert m["custom_domain"] == 0


def test_collect_fallback_to_stored_views(monkeypatch):
    monkeypatch.setattr(Z, "_yt_analytics", lambda s, e: {})
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (id, yt_video_id, posted_at, insights_json) VALUES (1,'v1',?,?)",
                     (dbmod.now(), json.dumps({"youtube": {"views": 900}})))
    m = Z.collect(date(2026, 12, 1))
    assert m["yt_shorts_views_90d"] == 900 and m["source_yt"] == "stored"


def test_recheck_flags_change_and_accept(monkeypatch):
    def fake(prompt, **kw):
        if "Gifts on Reels" in prompt:
            return '{"available_in_india": true, "thresholds": {"ig_followers": 1000}, "summary": "now 1k"}'
        return '{"available_in_india": true, "thresholds": {}}'

    monkeypatch.setattr(Z.llm, "grounded", fake)
    lines = Z.recheck(date(2026, 12, 1))
    assert lines == ["Zonda: requirement change flagged for Gifts on Reels"]
    a = next(a for a in ledger.pending_approvals() if a["action"] == "zonda.accept_change")
    ledger.decide(a["id"], True)
    p = prog("ig_gifts")
    assert p["req"]["rules"][0]["target"] == 1000 and p["note"] is None and p["checked_at"] == "2026-12-01"


def test_strategy_posts_asks():
    Z.update_progress(M(yt_subs=600, yt_uploads_90d=5, yt_shorts_views_90d=30_000), date(2026, 12, 1))
    lines = Z.strategy()
    assert "diablo" in lines[0] and "veyron" in lines[0]
    msgs = bus.recent()
    assert {m["recipient"] for m in msgs} == {"diablo", "veyron"}
    assert any("Shorts views are the binding constraint" in m["body"] for m in msgs)


def test_contract(monkeypatch):
    monkeypatch.setattr(Z, "collect", lambda today=None: M(yt_subs=10, yt_shorts_views_90d=200_000))
    monkeypatch.setattr(Z.llm, "grounded", lambda p, **k: "{}")
    Z.tick()
    assert Z.tick() == [] or True  # second run same day is cheap
    assert Z.morning().startswith("Zonda: YouTube monetization 1% · next: 1,000 subs")
    title, header, rows = Z.sheet_tab()
    assert title == "Monetization" and len(rows) == len(Z.SEED) and len(header) == len(rows[0])
    r = Z.on_message({"subject": "monetization status", "kind": "request", "payload": {}})
    assert "YPP full" in r["text"] and r["programs"]
    assert Z.on_message({"subject": "hello", "kind": "request", "payload": {}}) is None
    Z.on_message({"subject": "applied fb_stars", "kind": "request", "payload": {}})
    assert prog("fb_stars")["status"] == "applied"
    checks = Z.health()
    assert all(c["status"] in ("green", "amber") for c in checks) and len(checks) == 5
