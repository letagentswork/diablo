"""A lead who answered is not forgotten: told again every 3 hours, 09:00-21:00 IST, until he answered or closed it.
Made-up businesses (public repo)."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo import llm, outreach, telegram

DAY = datetime(2026, 12, 30, 4, 0, tzinfo=timezone.utc)  # 09:30 IST


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: out.append((str(text), buttons)))
    monkeypatch.setattr(outreach, "_make_demo", lambda x: "")
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"declined": False, "message": "word " * 15})
    return out


def lead(name="Test Dental", stage="replied", at=DAY - timedelta(hours=4), **d):
    lid = outreach.ledger.upsert_lead("outreach", "offdefault", f"r:{name}", name=name, contact="+91 90000 00001",
                                      stage=stage, detail=json.dumps({"co": "offdefault", **d}))
    with dbmod.connect() as c:
        c.execute("UPDATE leads SET updated_at=? WHERE id=?", (at.isoformat(timespec="seconds"), lid))
    return lid


def test_alert_has_name_company_words_and_buttons_then_repeats_every_3_hours(sent):
    lid = lead(said="Can you send me details <today>?")
    assert outreach.alert_tick(DAY).startswith("Lead alerts: 1") and "Test Dental" not in outreach.alert_tick(DAY)
    text, buttons = sent[-1]
    assert "Test Dental" in text and "Offdefault" in text and "details &lt;today&gt;?" in text and len(sent) == 1
    ids = [d for row in buttons for _, d in row]
    assert {f"lead:details:{lid}", f"lead:answered:{lid}"} <= set(ids)
    assert outreach.alert_tick(DAY + timedelta(hours=2, minutes=30)) == ""
    assert outreach.alert_tick(DAY + timedelta(hours=3)) and len(sent) == 2


def test_many_waiting_leads_make_one_message_every_3_hours(sent):
    for i in range(12):
        lead(f"Biz {i}", at=DAY - timedelta(hours=4, minutes=20 * i))
    late = lead("Late Biz", at=DAY + timedelta(hours=1, minutes=30))
    told = [t for t in range(13) if outreach.alert_tick(DAY + timedelta(minutes=30 * t))]
    assert told == [0, 6, 12] and "12 leads are waiting" in sent[0][0] and "+7 more" in sent[0][0]
    assert "13 leads are waiting" in sent[1][0] and outreach._get(late)  # the newer one joins the next message


def test_quiet_at_night_and_right_after_the_first_card(sent):
    lead(at=DAY - timedelta(minutes=30))  # the "they replied" card just went out: no second one in the same half hour
    assert outreach.alert_tick(DAY) == ""
    assert outreach.alert_tick(datetime(2026, 12, 30, 15, 45, tzinfo=timezone.utc)) == ""  # 21:15 IST
    assert outreach.alert_tick(datetime(2026, 12, 31, 3, 0, tzinfo=timezone.utc)) == ""  # 08:30 IST
    assert outreach.alert_tick(datetime(2026, 12, 31, 3, 30, tzinfo=timezone.utc))  # 09:00 IST


def test_his_tap_stops_it_a_written_draft_does_not(sent):
    lid = lead()
    outreach.command(f"details:{lid}")
    assert f"lead:answered:{lid}" in str(sent[-1][1])
    later = datetime.now(timezone.utc).replace(hour=6) + timedelta(days=1)
    assert outreach.alert_tick(later)  # drafted, not sent
    assert outreach.command(f"answered:{lid}") == "" and "Logged: you answered" in sent[-1][0]
    assert "Already logged" in outreach.command(f"answered:{lid}")
    assert outreach.alert_tick(later + timedelta(days=1)) == "" and outreach._get(lid)["stage"] == "replied"
    assert "Waiting for your answer" not in outreach.funnel()


def test_new_words_start_it_again(sent):
    lid = lead(answered_at="2026-12-29T10:00:00+00:00", said="old", answer="old answer")
    assert outreach.alert_tick(DAY) == ""
    outreach.command(f"replied:{lid}")
    d = json.loads(outreach._get(lid)["detail"])
    assert outreach.unanswered(outreach._get(lid)) and not d["answer"] and not d["said"]
    outreach.command(f"answered:{lid}")
    outreach.command("reply:Test Dental said: ok, when can we talk?")
    assert outreach.unanswered(outreach._get(lid)) and "when can we talk" in json.loads(outreach._get(lid)["detail"])["chat"]


def test_closed_leads_and_mails_answered_from_the_mailbox_are_left_alone(sent):
    a = lead("Closed Biz")
    outreach.command(f"lost:{a}")
    lead("Paid Biz", "won"), lead("Quiet Biz", "contacted")
    lead("Mail Biz", email="a@example.com", answer="answered from the mailbox")
    assert outreach.alert_tick(DAY + timedelta(days=2)) == ""
    lead("Open Mail", email="b@example.com", said="tell me more")
    lead("Drafted Mail", email="c@example.com", answer="our draft", drafted=True)
    outreach.alert_tick(DAY + timedelta(days=2))
    assert "Open Mail" in sent[-1][0] and "Drafted Mail" in sent[-1][0] and "Mail Biz" not in sent[-1][0]


def test_an_alert_does_not_hide_the_nothing_messaged_nudge(sent):
    lid = lead()
    before = outreach._get(lid)["updated_at"]
    outreach.alert_tick(DAY)
    assert outreach._get(lid)["updated_at"] == before
