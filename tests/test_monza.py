"""Monza: subscriptions memory, budget ask, spend plan, weekly section (offline, mocked LLM/Senna)."""
import json
from datetime import datetime, timedelta

import pytest
from zoneinfo import ZoneInfo

from diablo import bus, db as dbmod
from diablo.money import ledger, monza, senna

IST = ZoneInfo("Asia/Kolkata")
MONDAY = datetime(2026, 11, 30, 9, 0, tzinfo=IST)


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    clock = {"now": MONDAY}
    monkeypatch.setattr(senna, "_now", lambda: clock["now"])
    monkeypatch.setattr(senna, "settings", lambda: {"timezone": "Asia/Kolkata", "senna": {"usd_inr": 80}})
    monkeypatch.setattr(monza, "settings", lambda: {})
    calls = []

    def fake_ask_json(prompt, **kw):
        calls.append(prompt)
        return {"keep_alive": [{"name": "Claude", "amount_inr": 2000, "why": "essential, ₹2,000/month"}],
                "credits": [{"name": "Gemini API paid tier", "amount_inr": 800, "why": "7 Gemini 429s today"},
                            {"name": "No-reason credits", "amount_inr": 100, "why": ""}],
                "tools": [{"name": "Higgsfield Pro", "vendor": "Higgsfield", "price_inr": 1500, "period": "monthly",
                           "roi": "+2 reels/week", "stop_loss": "cancel if no +300 followers in 30 days",
                           "why": "Enzo: video quality is the top find"},
                          {"name": "Too pricey", "price_inr": 99999, "roi": "x", "stop_loss": "y", "why": "z"}],
                "summary": "cover Claude, fix Gemini quota, try Higgsfield"}
    monkeypatch.setattr(monza.llm, "ask_json", fake_ask_json)
    return {"clock": clock, "calls": calls}


def test_seed_and_sub_commands(env):
    out = monza.command("sub", "")
    assert "Claude — 2000 INR monthly" in out and "Higgsfield — amount ?" in out and "Gemini" in out
    assert "Fixed: ₹2,000/month" in out
    gem = next(s for s in monza._subs() if s["name"] == "Gemini")
    assert "FREE Gemini API" in gem["notes"]
    assert "Saved Higgsfield: 9 USD monthly, renews 2026-12-15 [active]" in monza.command(
        "sub", "add Higgsfield 9 USD monthly 2026-12-15 video ai")
    assert monza.fixed_costs()["total_inr"] == 2000 + 9 * 80
    assert {h["check"] for h in monza.health()} == {"monza.claude_currency", "monza.amounts"}
    monza.command("sub", "set Claude 2000 INR")
    assert "monza.claude_currency" not in {h["check"] for h in monza.health()}
    assert monza.command("sub", "cancel Gemini") == "Gemini: cancelled."
    assert monza.health()[0]["status"] == "green"
    assert "No subscription" in monza.command("sub", "cancel Nope")


def test_renewal_morning_and_roll(env):
    monza.command("sub", "set Claude renews 2026-12-03")
    assert "Claude renews in 3 days" in monza.morning()
    assert monza.morning().startswith("Monza: ₹2,000/month fixed (+2 unknown)")
    assert "no budget set" in monza.morning()
    assert "Renewals coming" in monza.weekly_section()
    env["clock"]["now"] = MONDAY + timedelta(days=5)  # Dec 5: past the date -> rolls to Jan 3
    monza.tick()
    assert next(s for s in monza._subs() if s["name"] == "Claude")["renews_on"] == "2027-01-03"


def test_monday_budget_ask_once(env):
    assert "Monza: asked the owner for this week's budget" in monza.tick()
    assert monza.tick() == []
    items = ledger.pending_approvals()
    assert len(items) == 1 and items[0]["title"] == "Budget for this week/month?" and "/budget" in items[0]["detail"]
    assert ledger.decide(items[0]["id"], True) == "done"  # approving is harmless


def test_budget_plan_and_purchase(env):
    monza.tick()
    reply = monza.command("budget", "5000 INR month")
    assert "never buys" in reply
    assert not [a for a in ledger.pending_approvals() if a["action"] == "monza.budget_ask"]
    lines = monza.tick()
    assert "asked Valkyrie and Enzo" in lines[0]
    asks = {m["recipient"]: m["subject"] for m in bus.recent()}
    assert asks == {"valkyrie": "budget/usage", "enzo": "paid tools worth it"}
    assert monza.tick() == []  # waiting for replies
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "valkyrie_last", json.dumps({"checks": [
            {"check": "Gemini free quota", "status": "amber", "detail": "7 rate-limited (429)"}]}))
    monza.on_message({"kind": "reply", "sender": "valkyrie", "subject": "Re: budget/usage", "body": "1200/2000 min", "payload": {}})
    monza.on_message({"kind": "reply", "sender": "enzo", "subject": "Re: paid tools", "body": "Higgsfield", "payload": {}})
    lines = monza.tick()
    assert "spend plan ready, 2 purchase(s)" in lines[0]
    assert "7 rate-limited" in env["calls"][0] and "1200/2000 min" in env["calls"][0]
    plan = monza.last_plan()
    assert plan["left_inr"] == 5000 - 2000 - 800 - 1500
    buys = [a for a in ledger.pending_approvals() if a["action"] == "monza.plan_purchase"]
    assert [b["title"].split(" ₹")[0] for b in buys] == ["Buy: Gemini API paid tier", "Buy: Higgsfield Pro"]
    assert "Buy it yourself" in buys[1]["detail"]
    ledger.decide(buys[1]["id"], True)
    hp = next(s for s in monza._subs() if s["name"] == "Higgsfield Pro")
    assert hp["status"] == "planned" and "Stop-loss" in hp["notes"]
    sec = monza.weekly_section()
    assert "<b>Recommended</b>" in sec and "stop: cancel if no +300" in sec and "Left: ₹700" in sec
    assert "planned ₹1,500" in sec
    monza.command("sub", "active Higgsfield Pro")
    assert monza.fixed_costs()["total_inr"] == 3500


def test_budget_zero(env):
    monza.command("budget", "0")
    assert monza.tick()[-1] == "Monza: budget 0 — no purchases planned"
    assert env["calls"] == []


def test_weekly_section_profit_and_usd(env):
    ledger.record_revenue("ultima", "gumroad", "sale", 3400, "INR", ref="o1", at=MONDAY.isoformat())
    monza.command("sub", "set Higgsfield 10 USD")
    sec = monza.weekly_section()
    assert "In this month: ₹3,400" in sec
    assert "Higgsfield: ₹800 (10 USD)" in sec and "confirm ₹ or $?" in sec
    assert "<b>Profit</b> ₹3,400 in − ₹2,800 subscriptions = ₹600" in sec
    assert "Budget</b> not set" in sec


def test_on_message_afford_and_costs(env):
    ledger.record_revenue("ultima", "gumroad", "sale", 3400, "INR", ref="o1", at=MONDAY.isoformat())
    r = monza.on_message({"kind": "request", "sender": "carrera", "subject": "can we afford X?",
                          "payload": {"amount": 10, "currency": "USD"}})
    assert r["ok"] and r["text"].startswith("yes")
    r = monza.on_message({"kind": "request", "sender": "carrera", "subject": "can we afford X?",
                          "payload": {"amount": 5000, "currency": "INR"}})
    assert not r["ok"]
    r = monza.on_message({"kind": "request", "sender": "diablo", "subject": "costs", "payload": {}})
    assert r["monthly_inr"] == 2000 and "Higgsfield" in r["unknown"]
    assert monza.on_message({"kind": "fyi", "sender": "x", "subject": "hello", "payload": {}}) is None


def test_sheet_tabs(env):
    monza.command("budget", "5000 INR month")
    tabs = dict((t, (h, r)) for t, h, r in monza.sheet_tabs())
    assert set(tabs) == {"Subscriptions", "Budget", "API Credits"}
    h, rows = tabs["Subscriptions"]
    assert h[-1] == "monthly_inr" and len(rows) == 3
    assert tabs["Budget"][1][0][1:5] == ["month", 5000.0, "INR", 5000.0]


def test_api_credits_commands(env):
    """Test /credit command for managing API credits."""
    # Add a credit
    out = monza.command("credit", "add anthropic 500 promotional 2027-01-08 10 main")
    assert "Added anthropic credit $500.00" in out
    # List credits
    out = monza.command("credit", "list")
    assert "anthropic" in out and "$500.00" in out and "2027-01-08" in out
    assert "main" in out and "active" in out
    # Add another credit for same provider+account (should add to existing)
    out = monza.command("credit", "add anthropic 300 purchased 2027-06-01 5 main")
    assert "Added anthropic credit $300.00" in out
    out = monza.command("credit", "list")
    assert "$800.00" in out  # total should be 500+300
    # Cancel credits
    out = monza.command("credit", "cancel anthropic main")
    assert "Cancelled anthropic credits" in out
    out = monza.command("credit", "list")
    assert "cancelled" in out.lower() or "🔴" in out or "⚫" in out


def test_api_credits_health_check(env):
    """Test health check for API credits."""
    # Add a credit that's 80% used
    monza.add_api_credit("anthropic", 1000, "promotional", "2027-01-08", 50, "main")
    # Manually update used amount to 80%
    with dbmod.connect() as conn:
        conn.execute("UPDATE api_credits SET used_usd=800 WHERE provider='anthropic'")
    health = monza.health()
    # Should have amber warning for 80% usage
    assert any(h["check"] == "monza.credit.anthropic" and h["status"] == "amber" for h in health)
    # Update to 95% - should be red
    with dbmod.connect() as conn:
        conn.execute("UPDATE api_credits SET used_usd=950 WHERE provider='anthropic'")
    health = monza.health()
    assert any(h["check"] == "monza.credit.anthropic" and h["status"] == "red" for h in health)
    # Test expiry warning - set to 5 days from now (Nov 30 + 5 = Dec 5)
    with dbmod.connect() as conn:
        conn.execute("UPDATE api_credits SET used_usd=500, expires_on='2026-12-05' WHERE provider='anthropic'")
    health = monza.health()
    # Should warn about expiry (within 7 days)
    assert any(h["check"] == "monza.credit.anthropic.expiry" and h["status"] == "amber" for h in health)
    # Test expired
    with dbmod.connect() as conn:
        conn.execute("UPDATE api_credits SET expires_on='2026-11-01' WHERE provider='anthropic'")
    health = monza.health()
    assert any(h["check"] == "monza.credit.anthropic.expiry" and h["status"] == "red" for h in health)


def test_api_credits_sheet_tab(env):
    """Test that API credits appear in sheet tabs."""
    monza.command("credit", "add anthropic 500 promotional 2027-01-08 10 main")
    tabs = dict((t, (h, r)) for t, h, r in monza.sheet_tabs())
    assert "API Credits" in tabs
    h, rows = tabs["API Credits"]
    assert h == ["provider", "account_id", "credit_type", "total_usd", "used_usd", "remaining_usd",
                 "pct_used", "expires_on", "daily_cap_usd", "status", "last_checked", "notes"]
    assert len(rows) == 1
    assert rows[0][0] == "anthropic" and rows[0][1] == "main" and rows[0][3] == 500
