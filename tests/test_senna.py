import json
from datetime import datetime, timedelta

import pytest

from diablo import db as dbmod
from diablo.money import ledger, senna
from zoneinfo import ZoneInfo

IST = ZoneInfo("Asia/Kolkata")
SUNDAY = datetime(2026, 11, 29, 9, 0, tzinfo=IST)


class Resp:
    def __init__(self, data, code=200):
        self.data, self.status_code = data, code

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError("http %d" % self.status_code)

    def json(self):
        return self.data


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(senna, "settings", lambda: {"timezone": "Asia/Kolkata", "senna": {"usd_inr": 80}})
    monkeypatch.setattr(senna, "_now", lambda: SUNDAY)
    calls = []

    def fake_get(url, timeout=0):
        calls.append(url)
        return Resp({"result": "success", "rates": {"USD": 1, "INR": 85.0, "EUR": 0.5}})
    monkeypatch.setattr(senna.requests, "get", fake_get)
    return calls


def _reel(conn, rid, kw, title, views):
    conn.execute("INSERT INTO reels (id, keyword, status, script_json, insights_json) VALUES (?,?,?,?,?)",
                 (rid, kw, "posted", json.dumps({"title": title}), json.dumps({"views": views})))


def _seed():
    at = (SUNDAY - timedelta(days=2)).isoformat()
    with dbmod.connect() as conn:
        _reel(conn, 1, "email agent", "Email agent in 5 min", 1000)
        _reel(conn, 2, "notion", "Notion AI trick", 9000)
    ledger.record_revenue("ultima", "gumroad", "sale", 20, ref="o1", reel_id=1, at=at)            # 1700
    ledger.record_revenue("carrera", "affiliate:make", "commission", 10, ref="a1", reel_id=2, at=at)  # 850
    ledger.record_revenue("ultima", "gumroad", "payout", -20, ref="p1", at=at)
    ledger.record_revenue("ultima", "gumroad", "sale", 5, ref="old", at="2025-01-01T00:00:00+00:00")
    ledger.upsert_lead("testarossa", "offdefault", "f1", stage="call", value=500, reel_id=1)
    ledger.upsert_lead("testarossa", "offdefault", "f2", stage="lost", value=900, reel_id=1)


def test_no_money_says_so(env):
    assert senna.weekly_report().startswith("Senna weekly: No sales yet")
    assert senna.money_lessons() == []
    assert senna.morning() == "Senna: ₹0 so far this month · pipeline ₹0"
    assert "No revenue or pipeline" in senna.effort_advice()
    assert "no sales yet" in senna.command("money", "")


def test_summary_and_fx(env):
    assert senna.refresh_fx() and senna.rates()["INR"] == 85.0
    _seed()
    s = senna.summary("week")
    assert s["total_inr"] == 2550 and s["total_usd"] == 30
    assert s["by_agent"] == {"ultima": 1700, "carrera": 850}
    assert s["paid_out_inr"] == 1700 and s["count"] == 2
    assert s["lead_stages"]["call"] == 1 and s["pipeline_inr"] == 42500
    assert senna.summary("all")["total_inr"] == 2550 + 425
    assert senna.to_inr(1, "EUR") == 170


def test_fallback_rate_and_health(env, monkeypatch):
    monkeypatch.setattr(senna.requests, "get", lambda *a, **k: Resp({}, 500))
    assert not senna.refresh_fx()
    assert senna.rates()["INR"] == 80
    assert senna.health()[0]["status"] == "green"
    monkeypatch.setattr(senna, "_now", lambda: SUNDAY + timedelta(days=3))
    assert senna.health()[0]["status"] == "amber"


def test_per_reel_lessons_report(env):
    senna.refresh_fx()
    _seed()
    rows = senna.per_reel()
    assert rows[0]["reel_id"] == 1 and rows[0]["revenue_inr"] == 1700 and rows[0]["leads"] == 2
    assert rows[0]["inr_per_1k_views"] == 1700 and rows[1]["inr_per_1k_views"] == pytest.approx(94.44, 0.01)
    lessons = senna.money_lessons()
    assert any("'email agent' topics earn" in x for x in lessons)
    senna.money_lessons()  # no duplicates
    with dbmod.connect() as conn:
        stored = conn.execute("SELECT lesson, reel_id FROM lessons").fetchall()
    assert len(stored) == len(lessons) and all(r["reel_id"] == 1 for r in stored)
    rep = senna.weekly_report()
    assert "₹2,550" in rep and "gumroad ₹1,700" in rep and "affiliate ₹850" in rep and "Testarossa" in rep
    assert "Paid out" in rep
    assert senna.effort_advice().startswith("Give Testarossa")  # ₹42,500 pipeline beats ₹1,700 sales


def test_effort_revenue_only(env):
    senna.refresh_fx()
    ledger.record_revenue("ultima", "gumroad", "sale", 20, ref="o1", at=SUNDAY.isoformat())
    ledger.record_revenue("carrera", "affiliate:make", "commission", 1, ref="a1", at=SUNDAY.isoformat())
    assert senna.effort_advice() == "Give Ultima first look in the approvals: ₹1,700 earned + ₹0 pipeline in 30 days (next: Carrera ₹85)."


def test_tick_gate_sheets_command(env):
    senna.refresh_fx()
    _seed()
    lines = senna.tick()
    assert any("money lesson" in x for x in lines) and senna.tick() == []
    title, header, rows = senna.sheet_tab()
    assert title == "Money" and header[0] == "month" and rows[0][0] == "2026-11"
    tabs = senna.sheet_tabs()
    assert [t[0] for t in tabs] == ["Money", "Money by reel", "Pipeline"]
    assert len(tabs[0][2]) == 4 and tabs[0][2][-1][0] == "2025-01-01"
    assert len(tabs[2][2]) == 2
    assert "Last 7 days: ₹2,550" in senna.command("/money", "week")
    assert "All time" in senna.command("money", "all")
    assert senna.command("money", "year").startswith("Use")
    assert senna.command("other", "") == ""
