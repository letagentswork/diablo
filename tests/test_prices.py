"""/price: only what the owner typed, word for word, only when a lead asks. Made-up businesses and prices (public repo)."""
from urllib.parse import unquote

import pytest

from diablo import db as dbmod
from diablo import llm, outreach, prices, telegram


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: out.append((str(text), buttons)))
    monkeypatch.setattr(outreach, "_make_demo", lambda x: "")
    return out


def _lead(co="offdefault", **kw):
    lid = outreach.ledger.upsert_lead("outreach", co, f"r:{co}", name="Test Dental", contact="+91 90000 00001",
                                      company="Testcity", stage="replied", detail='{"co": "%s"}' % co, **kw)
    return outreach._get(lid)


def _brain(monkeypatch, message, asked=None):
    seen = []
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: seen.append(p) or {
        "declined": False, "message": message, **({} if asked is None else {"asked_price": asked})})
    return seen


def test_set_list_change_and_remove(sent):
    assert "No prices set yet" in prices.command("")
    assert "Saved" in prices.command("offdefault Website: Rs 11,111 one time")
    assert "• reels: 22k a month" in prices.command("Social House reels: 22k a month")  # the two-word company name
    prices.command("offdefault website: Rs 12,345 one time")  # the same item: changed, not a second one
    assert prices.lines("offdefault") == "• website: Rs 12,345 one time" and prices.lines("stay") == ""
    assert "Rs 12,345" in prices.command("") and "Social House" in prices.command("")
    assert "need the item and the price" in prices.command("offdefault website")
    assert "Which company" in prices.command("nosuchco website: 5")
    assert "removed" in prices.command("offdefault website off") and prices.approved("offdefault") == []
    assert "has no price" in prices.command("offdefault website: off")


GOOD = ("Thank you for asking! You get a *simple website* and a *WhatsApp button* so customers reach you in one tap.\n"
        "It costs 99,999 all in.\nShall we speak this week?")


def test_a_lead_who_asks_gets_only_his_approved_prices(sent, monkeypatch):
    prices.command("offdefault website: Rs 12,345 one time")
    prices.command("socialhouse reels: 22k a month")
    seen = _brain(monkeypatch, GOOD, asked=True)
    x = _lead()
    outreach.answer(x, "what does it cost?")
    msg = unquote(sent[-1][1][0][0][1])
    assert "• website: Rs 12,345 one time" in msg and "99,999" not in msg and "22k" not in msg
    assert "price list is added" in seen[0] and "12,345" not in seen[0]  # the model never handles the numbers


def test_no_price_when_they_did_not_ask_or_none_is_set(sent, monkeypatch):
    _brain(monkeypatch, GOOD, asked=True)
    outreach.answer(_lead(), "what does it cost?")
    assert "99,999" not in sent[-1][0] and "/price offdefault website" in sent[-1][0]
    assert "/price" not in unquote(sent[-1][1][0][0][1])  # the reminder is for him, not in the message
    prices.command("offdefault website: Rs 12,345 one time")
    _brain(monkeypatch, GOOD, asked=False)
    outreach.answer(_lead(), "we are open till nine")
    assert "12,345" not in sent[-1][0]


def test_brains_down_still_answers_the_price(sent, monkeypatch):
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("429")))
    prices.command("offdefault website: Rs 12,345 one time")
    outreach.answer(_lead(), "how much is it?")
    assert "Rs 12,345 one time" in sent[-1][0] and "share pricing" not in sent[-1][0]


def test_first_messages_never_carry_a_price(sent):
    prices.command("offdefault website: Rs 12,345 one time")
    assert "12,345" not in outreach.message({"name": "Test Dental", "website": ""})
    assert "12,345" not in outreach.follow_up_message("Test Dental", 1)


def test_a_morning_task_asks_him_to_set_the_price_once_a_day(sent, monkeypatch):
    from datetime import datetime, timedelta, timezone

    from diablo import digest

    _brain(monkeypatch, GOOD, asked=True)
    outreach.answer(_lead(), "what does it cost?")
    t = datetime(2026, 12, 30, 1, 0, tzinfo=timezone.utc)  # 06:30 IST
    assert outreach.morning_tasks(t) and outreach.morning_tasks(t) == ""
    task = next(x for x in digest.take("task") if x["key"] == "price:offdefault")
    assert "/price offdefault" in task["text"] and "Test Dental" in task["text"]
    prices.command("offdefault website: Rs 12,345 one time")
    outreach.morning_tasks(t + timedelta(days=1))
    assert not any(x["key"].startswith("price:") for x in digest.take("task"))
