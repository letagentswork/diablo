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


def _sent_lead(sent):
    outreach.serve("Testcity")
    lid = next(d for d in _ids(sent[-1][1]) if d.startswith("lead:sent:")).split(":")[2]
    outreach.command(f"sent:{lid}")
    return int(lid)


def test_follow_ups_day_3_and_7_then_closed(sent):
    from datetime import datetime, timedelta, timezone

    lid = _sent_lead(sent)
    t0 = datetime.now(timezone.utc).replace(hour=6) + timedelta(days=1)  # 11:30 IST, after the Sent tap
    assert outreach.tick(t0 + timedelta(days=1)) == ""  # too early
    assert "1 reminders" in outreach.tick(t0 + timedelta(days=3, hours=1))
    text, buttons = sent[-1]
    assert "Follow-up 1/2" in text and buttons[0][0][1].startswith("https://wa.me/91") and f"lead:fu:{lid}" in _ids(buttons)
    assert outreach.tick(t0 + timedelta(days=3, hours=2)) == ""  # once a day
    assert outreach.tick(t0 + timedelta(days=4, hours=1)) == ""  # nothing new until day 7
    assert "Logged your follow-up" in outreach.command(f"fu:{lid}")
    assert "1 reminders" in outreach.tick(t0 + timedelta(days=7, hours=1)) and "last note" in sent[-1][0]
    assert outreach.tick(t0 + timedelta(days=8, hours=1)) == ""  # no third
    assert "1 closed" in outreach.tick(t0 + timedelta(days=14, hours=1))
    assert outreach._get(lid)["stage"] == "no_reply" and "1 messaged by you" in outreach.funnel(30)


def test_no_follow_up_once_they_replied(sent):
    from datetime import datetime, timedelta, timezone

    lid = _sent_lead(sent)
    outreach.command(f"replied:{lid}")
    assert outreach.tick(datetime.now(timezone.utc).replace(hour=6) + timedelta(days=4, hours=1)) == ""


def test_client_room_leads_of_any_company_come_one_by_one(sent):
    """Owner, 12 Dec: client-room picks for every company get the same cards; one with no phone shows where it was found."""
    outreach.add_room_lead({"id": "snout", "name": "SnoutSync"},
                           {"name": "Paws Test Clinic", "need": "new clinic, no booking page", "votes": 9,
                            "message": "Hi Paws Test Clinic! Get *verified* on SnoutSync. Only Rs 999 a month. "
                                       "Pet parents find you and *book on WhatsApp*, free to try. Shall I add you?",
                            "contact": "", "proof": "https://example.org/paws-opening", "where": "Chennai"})
    assert outreach.serve("snout") == ""
    text, buttons = sent[-1]
    assert "SnoutSync · Chennai" in text and "Paws Test Clinic" in text
    assert "Rs 999" not in text and "example.org/paws-opening" in text  # no price; the proof instead of WhatsApp
    assert not any(str(u).startswith("https://wa.me") for row in buttons for _, u in row)
    lid = next(d for d in _ids(buttons) if d.startswith("lead:sent:")).split(":")[2]
    outreach.command(f"sent:{lid}")
    assert "No unsent WhatsApp leads" in sent[-1][0] or "snout" not in sent[-1][0].lower()


def test_website_lead_gets_its_own_demo_site_in_the_message(sent, monkeypatch):
    made = []
    monkeypatch.setattr(outreach, "_make_demo", lambda x: made.append(x["name"]) or "https://example.github.io/demo/x.html")
    outreach.serve("Testcity")
    text, buttons = sent[-1]
    msg = unquote(buttons[0][0][1].split("text=")[1])
    assert made == ["Test Biz 2"] and "https://example.github.io/demo/x.html" in msg and "free sample website" in msg
    assert ("👀 See the demo", "https://example.github.io/demo/x.html") in [b for row in buttons for b in row]
    outreach.serve("Testcity")  # shown again (untapped): the same demo, not a new one
    assert made == ["Test Biz 2"]
