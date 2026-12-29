"""Leads who never answered come back once, 60+ days later, 3 a day, only through his own tap. Made-up businesses."""
import json
from datetime import datetime, timedelta, timezone

from diablo import angles, digest, outreach
from diablo.client_room import NEGATIVE, PRICE
from test_lead_alerts import lead, sent  # noqa: F401

NOW = datetime.now(timezone.utc).replace(hour=6)


def old(name, days=61, phone="", stage="no_reply", **d):
    lid = lead(name, stage, at=NOW - timedelta(days=days - 14), sent_at=(NOW - timedelta(days=days)).isoformat(), **d)
    from diablo import db
    with db.connect() as c:
        c.execute("UPDATE leads SET contact=? WHERE id=?", (phone or f"+91 90000 {lid + 100:05d}", lid))
    return lid


def test_only_unanswered_leads_after_60_days(sent):
    a = old("Old Biz")
    old("Fresh Biz", 59), old("Skipped Biz", 90, stage="skipped"), old("No Biz", 90, stage="lost")
    old("Used Biz", 90, winback="2026-10-01"), old("Landline Biz", 90, phone="+91 877 222 3333")
    old("Second Card", 90, phone="+91 90000 77777"), old("Talking Biz", 5, phone="+91 90000 77777", stage="replied")
    assert [x["id"] for x in outreach.old_leads(NOW)] == [a]


def test_one_card_after_another_three_a_day_and_each_lead_once(sent):
    ids = [old(f"Old Biz {i}") for i in range(5)]
    assert outreach._task_back(NOW) == 1
    task = digest.take("task")[0]
    assert "3 old leads" in task["text"] and task["buttons"][0][1] == "lead:backs" and not sent  # no message on its own
    assert outreach.command("backs") == ""
    text, buttons = sent[-1]
    assert "Old Biz 0" in text and "61 days ago" in text and buttons[0][0][1].startswith("https://wa.me/91")
    assert outreach.command(f"back:{ids[0]}") == "" and "Old Biz 1" in sent[-1][0]
    assert "Already logged" in outreach.command(f"back:{ids[0]}")
    assert outreach.command("backs") == "" and "Old Biz 2" in sent[-1][0]  # "Leave them" on the second
    assert "all the old leads for today" in outreach.command("backs") and outreach._task_back(NOW) == 0
    texts = [t.split("<b>Message</b>:")[1].replace(f"Biz {i}", "") for i, (t, _) in enumerate(sent)]
    assert len(set(texts)) == 3
    assert [x["id"] for x in outreach.old_leads(NOW + timedelta(days=100))] == ids[3:]  # never a second time


def test_a_win_back_starts_no_follow_ups_and_a_reply_still_counts(sent):
    lid = old("Old Biz")
    outreach.command("backs"), outreach.command(f"back:{lid}")
    n = len(sent)
    assert outreach.tick(NOW + timedelta(days=5)) == "" and len(sent) == n
    outreach.command(f"replied:{lid}")
    assert outreach._get(lid)["stage"] == "replied" and json.loads(outreach._get(lid)["detail"])["winback_sent"]


def test_every_win_back_keeps_the_owners_rules():
    for co, options in angles.BACK.items():
        for t in options:
            t = t.format(name="Test Biz", who="StayEdge")
            assert not PRICE.search(t) and not NEGATIVE.search(t) and len(t.split()) <= 60
            assert co or "website" not in t.lower()


def test_morning_tasks_put_everything_in_one_go(sent):
    old("Old Biz"), lead("Stuck Deal", at=NOW - timedelta(days=5), asked_price=True)
    t = datetime(2027, 1, 2, 1, 0, tzinfo=timezone.utc)
    assert outreach.morning_tasks(t - timedelta(hours=3)) == ""  # 03:30 IST: too early
    assert outreach.morning_tasks(t) == "Sales tasks for the morning: 3" and not sent
    assert [x["key"].split(":")[0] for x in digest.take("task")][-1] == "winback"
