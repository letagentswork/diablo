"""Deals: replied -> call -> proposal -> paid, one screen, amounts only as he typed them. Made-up businesses."""
import json
from datetime import datetime, timedelta, timezone

from diablo import db as dbmod
from diablo import deals, digest, outreach
from test_lead_alerts import lead, sent  # noqa: F401


def _now(days=0):
    return datetime.now(timezone.utc) + timedelta(days=days)


def test_a_deal_walks_to_paid_and_won_still_means_paid(sent):
    lid = lead(at=_now())
    assert outreach.command("deals") == ""
    assert "Replied 1 → Call booked 0 → Proposal sent 0 → Paid 0" in sent[-1][0] and "Next: answer them" in sent[-1][0]
    assert "Rs" not in sent[-1][0] and "₹" not in sent[-1][0]
    outreach.command(f"answered:{lid}")
    outreach.command("deals")
    assert f"lead:call:{lid}" in str(sent[-1][1])
    assert outreach.command(f"call:{lid}") == "" and "Already logged" in outreach.command(f"call:{lid}")
    assert outreach._get(lid)["stage"] == "replied" and deals.get(outreach._get(lid))["step"] == "call"
    outreach.command(f"propsent:{lid}")
    assert "Already logged" in outreach.command(f"call:{lid}")  # never a step back by an old button
    assert f"lead:won:{lid}" in str(sent[-1][1])
    assert "Client won" in outreach.command(f"won:{lid}") and outreach._get(lid)["stage"] == "won"
    assert set(deals.get(outreach._get(lid))["at"]) == {"call", "proposal", "paid"}
    assert "already closed" in outreach.command(f"call:{lid}")
    outreach.command("deals")
    assert "Paid 1" in sent[-1][0] and "No open deals" in sent[-1][0]


def test_booking_a_call_stops_the_answer_reminders(sent):
    lid = lead(stage="contacted")
    outreach.command(f"call:{lid}")
    assert outreach._get(lid)["stage"] == "replied"
    assert outreach.alert_tick(_now(1).replace(hour=6)) == ""


def test_the_step_survives_a_new_email_from_the_lead(sent):
    lid = lead("Mail Biz", email="a@example.com", said="hi")
    outreach.command(f"call:{lid}")
    x = outreach._get(lid)
    outreach.ledger.upsert_lead("outreach", "offdefault", x["ref"], stage="replied",  # what the cold email desk does
                                detail=json.dumps({"co": "offdefault", "email": "a@example.com", "said": "new words"}))
    assert deals.get(outreach._get(lid))["step"] == "call" and outreach.unanswered(outreach._get(lid))


def test_amounts_only_as_he_typed_them_and_never_on_the_wrong_lead(sent):
    lead("Lotus Hotel"), lead("Lotus Hotel Annex"), lead("Paws Clinic")
    assert "Saved" in deals.command("paws clinic: 25k, half now")
    assert "Saved" in deals.command("lotus hotel: 10k")  # the exact name wins over the longer one
    assert "Which one?" in deals.command("lotus: 5k") and "No open deal" in deals.command("Pawz: 5k")
    assert deals.command("") == ""
    assert "Paws Clinic</b> · Offdefault · 25k, half now" in sent[-1][0] and "5k" not in sent[-1][0].replace("25k", "")


def test_stuck_deals_become_morning_tasks(sent):
    a = lead("Old Deal", at=_now(-4), answered_at="x")
    lead("New Deal", at=_now(-1))
    assert deals.task(_now()) == 1
    t = digest.take("task")[0]
    assert "Old Deal" in t["text"] and "4 days" in t["text"] and t["buttons"][0][1] == f"lead:call:{a}"


def test_a_paid_client_who_writes_again_stays_paid(sent):
    lid = lead(stage="won")
    outreach.command("reply:Test Dental said: thanks, can you add a page?")
    outreach.command(f"replied:{lid}")
    assert outreach._get(lid)["stage"] == "won"


def test_buttons_fit_telegram(sent):
    lead("A Very Long Business Name That Never Ends At All")
    deals.screen()
    assert all(len(d.encode()) <= 64 for row in sent[-1][1] for _, d in row)
    with dbmod.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM leads").fetchone()[0] == 1
