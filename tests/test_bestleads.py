"""Today's 10 best leads: clear points, one list a day, a button opens each. Made-up businesses (public repo)."""
from datetime import datetime, timedelta, timezone

from diablo import bestleads, digest, outreach
from test_leadstats import _ids, _rows, add, pool_lead, sent  # noqa: F401


def test_points_are_the_ones_we_show():
    base = {"category": "Dentist", "phone": "+91 90000 00001", "website": "", "reviews": 230}
    assert bestleads.points(base, {}) == (75, "WhatsApp · no website · 230 reviews")
    assert bestleads.points({**base, "website": "https://instagram.com/x", "reviews": 20}, {})[0] == 50
    assert bestleads.points({**base, "website": "https://x.example"}, {})[0] == 45
    few = {"Dentists": (3, 10)}
    assert bestleads.points(base, few)[0] == 75  # 10 messaged: the type's rate isn't known yet
    known = {"Dentists": (2, 20), "Gyms": (4, 20)}
    pts, why = bestleads.points(base, known)
    assert pts == 87 and "their type replies (2 of 20)" in why


def test_ten_across_companies_and_the_list_stays_the_same_all_day(sent):
    for i in range(14):
        pool_lead(i, reviews=300 + i)
    for i in range(3):
        outreach.add_room_lead({"id": "snout", "name": "SnoutSync"}, {
            "name": f"Paws {i}", "contact": f"+91 90000 1111{i}", "message": "word " * 20, "website": "https://x.example",
            "link": f"https://maps.example/p{i}", "category": "Pet store", "address": "1 Rd, Area, Testcity, State, India"})
    best = bestleads.today()
    assert len(best) == 10 and sum(x["co"] == "snout" for x in best) == 3  # weaker leads, but every company is in
    assert best[0]["points"] >= best[-1]["points"]
    pool_lead(99, reviews=900)
    assert [x["ref"] for x in bestleads.today()] == [x["ref"] for x in best]
    assert any("99" in x["name"] for x in bestleads.today(datetime.now(timezone.utc) + timedelta(days=1)))


def test_screen_opens_a_card_and_sent_brings_the_next_of_the_list(sent):
    for i in range(3):
        pool_lead(i, reviews=300 - 100 * i)
    assert outreach.command("best") == "" and len(_rows()) == 0  # listing them must not mark them as shown
    opens = [d for d in _ids(sent[-1][1]) if d.startswith("lead:open:")]
    assert len(opens) == 3 and all(len(d.encode()) <= 64 for d in opens) and "Pool Dentist 0" in sent[-1][0]
    outreach.command(opens[1][5:])
    assert "Pool Dentist 1" in sent[-1][0] and "2 more of today's best 10" in sent[-1][0]
    outreach.command(f"sent:{_rows()[-1]['id']}")
    assert "Pool Dentist 0" in sent[-1][0]
    assert "Already done" in outreach.command(opens[1][5:])
    outreach.command("best")
    assert "(1 done)" in sent[-1][0] and "✅ <b>Pool Dentist 1" in sent[-1][0]
    outreach.command(f"skip:{_rows()[-1]['id']}")
    assert "last of today's best 10" in outreach.command(f"skip:{_rows()[-1]['id']}")
    assert "another day" in outreach.command("open:abc")


def test_morning_task_and_empty_pool(sent):
    assert "No unsent WhatsApp leads" in outreach.command("best")
    now = datetime.now(timezone.utc).replace(hour=1)
    assert bestleads.task(now) == 0
    pool_lead(1)
    assert bestleads.task(now) == 1
    t = digest.take("task")[0]
    assert "1 best leads" not in t["text"] and t["buttons"] == [["⭐ Show them", "lead:best"]]
