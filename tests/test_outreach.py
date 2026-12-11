"""One lead at a time with a ready WhatsApp message, Sent/No WhatsApp/Skip buttons, and the client funnel.
Fake businesses only (public repo)."""
import json
from urllib.parse import unquote

import pytest

from diablo import db as dbmod
from diablo import outreach, telegram


@pytest.fixture
def sent(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    out = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: out.append((str(text), buttons)))
    with dbmod.connect() as c:
        leads = {f"https://maps.example/{i}": {"name": f"Test Biz {i}", "category": "Dentist", "phone": f"+91 9000000{i:03d}",
                                               "website": "", "rating": 3.1, "reviews": 50 + i, "link": f"https://maps.example/{i}",
                                               "score": 10 + i, "why": "rating 3.1: service gaps", "sell": "website"}
                 for i in range(3)}
        leads["https://maps.example/land"] = {**leads["https://maps.example/0"], "phone": "+91 40 2222 3333", "name": "Land Biz",
                                              "link": "https://maps.example/land", "score": 99}  # landline: no WhatsApp
        dbmod.kv_set(c, "leadlist:testcity", json.dumps({"done_types": [], "leads": leads}))
        dbmod.kv_set(c, "client_room_sent:stay", json.dumps(["test biz 1"]))  # already pitched by the client room
    return out


def _ids(buttons):
    return [d for row in buttons for _, d in row]


def test_serves_best_whatsapp_lead_with_ready_message(sent):
    assert outreach.serve("Testcity") == ""
    text, buttons = sent[-1]
    assert "Test Biz 2" in text and "Test Biz 1" not in text  # best score, skipping landline + already pitched
    wa = buttons[0][0][1]
    assert wa.startswith("https://wa.me/919000000002?text=")
    msg = unquote(wa.split("text=")[1])
    assert "Test Biz 2" in msg and "rating" not in msg.lower() and "review" not in msg.lower()
    assert any(d.startswith("lead:sent:") for d in _ids(buttons))


def test_untapped_lead_comes_back_then_sent_moves_on(sent):
    outreach.serve("Testcity")
    outreach.serve("Testcity")
    assert "Test Biz 2" in sent[-1][0]  # not lost because he didn't tap
    lid = next(d for d in _ids(sent[-1][1]) if d.startswith("lead:sent:")).split(":")[2]
    outreach.command(f"sent:{lid}")
    assert "Logged" in sent[-2][0] and "lead:replied:" in str(sent[-2][1])
    assert "Test Biz 0" in sent[-1][0]  # the next one at once
    assert "1 messaged by you" in outreach.funnel()


def test_skip_nowa_won_and_empty_pool(sent):
    outreach.serve("Testcity")
    first = next(d for d in _ids(sent[-1][1]) if d.startswith("lead:nowa:")).split(":")[2]
    outreach.command(f"nowa:{first}")
    second = next(d for d in _ids(sent[-1][1]) if d.startswith("lead:skip:")).split(":")[2]
    assert "No unsent WhatsApp leads" in outreach.command(f"skip:{second}")
    assert "won" in outreach.command(f"won:{first}").lower()
    assert "1 won" in outreach.funnel()


def test_funnel_nudges_when_nothing_sent(sent):
    assert "Nothing messaged in 3 days" in outreach.funnel() and "/lead" in outreach.funnel()


def test_leads_city_with_a_pool_serves_at_once(sent, monkeypatch):
    from diablo import leadlist

    monkeypatch.setattr(leadlist, "requests", None, raising=False)
    assert leadlist.start("Testcity") == ""
    assert "Test Biz 2" in sent[-1][0]


def test_brief_survives_a_calendar_slot_without_topic(sent, monkeypatch):
    from diablo import pa

    monkeypatch.setattr(pa, "office", lambda: {"calendar": [{"date": "2026-12-12", "time": "18:00", "format": "reel",
                                                             "topic": None, "status": "planned"}]})
    assert "open slot" in pa._facts()  # 11 Dec: this crashed every brief push, so the chat brain went stale
