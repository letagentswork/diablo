"""Reply rates with counts, the A/B test, the 80/20 focus and today's best 10. Made-up businesses (public repo)."""
import json
import zlib

import pytest

from diablo import db as dbmod
from diablo import leadlist, leadstats, outreach, telegram


@pytest.fixture
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: out.append((str(text), buttons)))
    monkeypatch.setattr(outreach, "_make_demo", lambda x: "")
    return out


def _ids(buttons):
    return [d for row in buttons or [] for _, d in row]


def add(n, stage="contacted", co="offdefault", type="Dentists", city="Testcity", ref="", **d):  # noqa: A002
    """n leads he messaged from a card."""
    for i in range(n):
        k = f"{ref or 'r'}:{co}:{type}:{city}:{stage}:{json.dumps(d)}:{i}"
        outreach.ledger.upsert_lead("outreach", co, k, name=f"Biz {i}", contact="", company=city, stage=stage,
                                    detail=json.dumps({"co": co, "type": type, "sent_at": dbmod.now(), **d}))


def pool_lead(i, category="Dentist", web="", reviews=20, city="testcity", **kw):
    last = zlib.crc32(f"{category}{i}".encode()) % 10**6
    x = {"name": f"Pool {category} {i}", "category": category, "phone": f"+91 9000{last:06d}",
         "website": web, "rating": 4.5, "reviews": reviews, "link": f"https://maps.example/{category}/{i}",
         "score": 5, "why": "no website", "sell": "website", **kw}
    with dbmod.connect() as c:
        old = json.loads(dbmod.kv_get(c, f"leadlist:{city}") or '{"done_types": [], "leads": {}}')
        old["leads"][x["link"]] = x
        dbmod.kv_set(c, f"leadlist:{city}", json.dumps(old))
    return x


def test_google_categories_fall_into_a_few_types():
    t = leadlist.btype
    assert t({"category": "Cosmetic dentist"}) == t({"category": "Dental clinic"}) == "Dentists"
    assert t({"category": "Homestay"}) == t({"category": "Guest house"}) == "Hotels and stays"
    assert t({"category": "Veterinarian"}) == "Pet clinics and shops" and t({"category": "Barber shop"}) == "Shops"
    assert t({"category": "Petrol pump"}) == "Other" and t({"category": "Spare parts store"}) == "Shops"
    assert t({"category": "", "query": "gym in Tirupati"}) == "Gyms"
    assert t({"category": "Astrologer"}) == "Other" and t({}) == ""


def test_rates_leave_out_people_who_are_there_because_they_answered(sent):
    add(11)
    add(1, "replied")
    outreach.ledger.upsert_lead("outreach", "offdefault", "mailto:a@example.com", name="Mail", stage="replied",
                                detail='{"co": "offdefault", "email": "a@example.com"}')
    outreach.ledger.upsert_lead("outreach", "stay", "https://www.linkedin.com/in/x", name="Li", stage="replied",
                                detail='{"co": "stay", "li": "https://www.linkedin.com/in/x"}')
    outreach.ledger.upsert_lead("outreach", "stay", "wa:900000000", name="+91 90000", stage="replied", detail='{"co": "stay"}')
    assert leadstats.rate(leadstats.sent_rows()) == "1 of 12 (8%)"


def test_a_plain_no_is_not_a_reply_but_a_talk_that_ended_is(sent):
    add(1, "lost")
    add(1, "lost", talked=True)
    rows = leadstats.sent_rows()
    assert sum(r["replied"] for r in rows) == 1 and sum(r["no"] for r in rows) == 1


def test_lost_after_a_written_answer_counts_as_a_talk(sent, monkeypatch):
    from diablo import llm

    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"declined": False, "message": "word " * 15})
    add(2, ref="t")
    a, b = (r["id"] for r in _rows())
    outreach.command(f"replied:{a}"), outreach.command(f"details:{a}"), outreach.command(f"lost:{a}")
    outreach.command(f"lost:{b}")
    assert [r["replied"] for r in leadstats.sent_rows()] == [True, False]


def _rows():
    with dbmod.connect() as c:
        return [dict(r) for r in c.execute("SELECT * FROM leads ORDER BY id")]


def test_stats_screen_shows_counts_and_reads_old_leads_from_the_pool(sent):
    x = pool_lead(1, "Dental clinic")
    outreach.ledger.upsert_lead("outreach", "offdefault", x["link"], name=x["name"], company="Oldtown", stage="replied",
                                detail='{"co": "offdefault"}')  # an old row: no type on it
    add(12, type="Gyms", city="Newtown", demo="https://example.com/d")
    add(3, co="stay", type="Hotels and stays", city="Hilltown")
    text = outreach.command("stats")
    assert isinstance(text, telegram.Html) and "All: <b>1 of 16 (6%) replied</b>" in text
    assert "• Dentists: 1 of 1\n" in text and "• Gyms: 0 of 12 (0%)" in text  # one message is never "100%"
    assert "• StayEdge: 0 of 3" in text and "• Oldtown: 1 of 1" in text and "with a free sample site: 0 of 12" in text
    assert "🎯 Clients" in text and len(text) < 3900


def test_stats_with_nothing_messaged(sent):
    assert "Nothing messaged yet" in outreach.command("stats")


def _types(leads):
    return [leadlist.btype(x) for x in leads]


def test_no_focus_until_two_types_have_enough(sent):
    for i in range(3):
        pool_lead(i, "Dentist", reviews=10), pool_lead(i, "Gym", reviews=90, score=9)
    add(30, type="Dentists"), add(1, "replied", type="Dentists"), add(2, "replied", type="Gyms"), add(10, type="Gyms")
    assert _types(outreach.pool("testcity")) == ["Gyms"] * 3 + ["Dentists"] * 3  # still by score
    assert "order is unchanged" in outreach.command("stats")


def test_best_two_types_first_but_every_fifth_card_is_another_type(sent):
    for i in range(12):
        pool_lead(i, "Dentist", score=3)
        pool_lead(i, "Restaurant", score=2)
        pool_lead(i, "Boutique", score=30)
    add(20), add(3, "replied")  # Dentists
    add(20, type="Restaurants and cafes"), add(2, "replied", type="Restaurants and cafes")
    add(40, type="Shops"), add(30, type="Gyms"), add(1, "replied", type="Gyms")
    assert leadstats.focus("offdefault", leadstats.sent_rows()) == ["Dentists", "Restaurants and cafes"]
    served = []
    for _ in range(10):  # tap by tap, as he does it: the queue is rebuilt each time
        outreach.serve("testcity")
        x = max(_rows(), key=lambda r: r["id"])
        served.append(json.loads(x["detail"])["type"])
        with dbmod.connect() as c:
            c.execute("UPDATE leads SET stage='contacted' WHERE id=?", (x["id"],))
    assert served.count("Shops") == 2 and served.count("Dentists") + served.count("Restaurants and cafes") == 8
    assert "Dentists and Restaurants and cafes come first" in outreach.command("stats")


def test_another_companys_replies_never_reorder_this_one(sent):
    for i in range(2):
        pool_lead(i, "Dentist", score=3), pool_lead(i, "Gym", score=9)
    add(20, co="stay"), add(3, "replied", co="stay"), add(20, co="stay", type="Shops"), add(3, "replied", co="stay", type="Shops")
    assert _types(outreach.pool("testcity"))[:2] == ["Gyms", "Gyms"]
