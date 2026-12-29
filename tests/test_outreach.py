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
    assert len(sent) == 3 and "Logged" in sent[-1][0] and f"lead:replied:{lid}" in str(sent[-1][1])
    assert "Test Biz 0" in sent[-1][0]  # one message: what was logged, and the next lead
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


def _room(name, phone, co="snout", co_name="SnoutSync", **kw):
    outreach.add_room_lead({"id": co, "name": co_name},
                           {"name": name, "need": "no booking page", "votes": 9, "contact": phone,
                            "message": f"Hi {name}! Get *verified* on SnoutSync. Only Rs 999 a month. Pet parents find you "
                                       "and *book on WhatsApp*, free to try. Shall I add you to the first list in your city?",
                            "where": "Bengaluru, Chennai, Kochi", "link": f"https://maps.example/{name}",
                            "address": "1 Test Rd, Anna Nagar, Chennai, Tamil Nadu 600001, India", **kw})


def test_client_room_leads_of_any_company_come_one_by_one(sent):
    """Owner, 12 Dec: client-room picks for every company get the same cards; 13 Dec: only with a WhatsApp button, and
    the same business listed twice on Maps comes once."""
    _room("Paws Test Clinic", "+91 98888 77777")
    _room("Paws Test Clinic & Spa", "+91 98888 77777")  # the same number
    _room("No Phone Pets", "")
    assert outreach.serve("snout") == ""
    text, buttons = sent[-1]
    assert "Lead for SnoutSync · Chennai" in text and "0 more waiting" in text and "Rs 999" not in text
    assert buttons[0][0][1].startswith("https://wa.me/919888877777")
    outreach.command("sent:" + next(d for d in _ids(buttons) if d.startswith("lead:sent:")).split(":")[2])
    assert "No unsent WhatsApp leads" in outreach.command("next:snout")  # the next card stays with the same company


def _contacted(sent):
    outreach.serve("Testcity")
    lid = next(d for d in _ids(sent[-1][1]) if d.startswith("lead:sent:")).split(":")[2]
    outreach.command(f"sent:{lid}")
    return lid


def test_a_reply_gets_an_answer_not_another_lead(sent, monkeypatch):
    """15 Dec: a lead wrote "Share me the details"; Diablo twice answered him with an unrelated new lead."""
    from diablo import llm

    asked = []
    monkeypatch.setattr(outreach, "_make_demo", lambda x: "https://example.github.io/demo/y.html")
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: asked.append(p) or {"declined": False, "message":
        "Thank you! You get a *simple website* and a *WhatsApp button* so customers reach you in one tap.\n"
        "Shall I send you a free demo and pricing?"})
    lid = _contacted(sent)
    assert outreach.command(f"replied:{lid}") == "" and f"lead:details:{lid}" in _ids(sent[-1][1])
    assert outreach.command("reply:They asked to share the details") == ""
    text, buttons = sent[-1]
    assert "Test Biz 2" in text and "share the details" in asked[0] and "5,000" not in text  # never a price
    assert buttons[0][0][1].startswith("https://wa.me/919000000002") and "demo/y.html" in unquote(buttons[0][0][1])
    outreach.command("list")
    assert "answer written" in sent[-1][0]


def test_reply_finds_the_lead_by_name_and_logs_a_no(sent, monkeypatch):
    from diablo import llm

    lid = _contacted(sent)
    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"declined": True, "message": "Thank you, all the best!"})
    outreach.command("reply:A WhatsApp chat with Test Biz 2: not interested")
    assert outreach._get(int(lid))["stage"] == "lost" and "said no" in sent[-1][0]


def test_reply_still_works_when_every_brain_is_busy(sent, monkeypatch):
    from diablo import llm

    def busy(*a, **k):
        raise RuntimeError("429")

    monkeypatch.setattr(llm, "ask_json", busy)
    monkeypatch.setattr(outreach, "_make_demo", lambda x: "")
    lid = _contacted(sent)
    outreach.command(f"details:{lid}")
    assert "simple website" in sent[-1][0] and "free demo" in sent[-1][0]


def test_board_shows_everything_on_one_screen(sent):
    from datetime import datetime, timedelta, timezone

    _room("Paws Test Clinic", "+91 98888 77777")
    lid = _contacted(sent)
    assert outreach.board(datetime.now(timezone.utc) + timedelta(days=4)) == ""
    text, buttons = sent[-1]
    assert "Follow-ups due: 1" in text and "SnoutSync: 1 ready, 0 messaged" in text and "Offdefault: 1 ready, 1 messaged" in text
    assert {"lead:fudue", "lead:next:snout", "lead:next:offdefault"} <= set(_ids(buttons))
    outreach.command(f"replied:{lid}")
    assert "Waiting for your answer: Test Biz 2" in outreach.funnel()
    outreach.command("list")
    assert "answer first: 1" in sent[-1][0] and f"lead:details:{lid}" in _ids(sent[-1][1])


def test_follow_up_of_another_company_never_offers_a_website(sent):
    assert "website" not in outreach.follow_up_message("Paws", 1, "snout").lower()
    assert "SnoutSync" in outreach.follow_up_message("Paws", 2, "snout")


def test_every_follow_up_is_different_short_and_keeps_the_owners_rules():
    from diablo import angles
    from diablo.client_room import NEGATIVE, PRICE

    for co in ("offdefault", "stay", "socialhouse", "snout", "sol"):
        first, last = (
            [outreach.follow_up_message("Test Biz", n, co, i) for i in range(len(angles.texts(n, co)))] for n in (1, 2))
        assert len({*first, *last}) == len(first) + len(last) >= 4  # no angle in both steps: never twice to one lead
        assert len(first) >= (4 if co == "offdefault" else 2)
        for t in first + last:
            assert not PRICE.search(t) and not NEGATIVE.search(t) and len(t.split()) <= 60 and "{" not in t and "Test Biz" in t
            assert co == "offdefault" or outreach._co_name(co) in t and "website" not in t.lower()
        assert all("last note" in t for t in last) and outreach.follow_up_message("Test Biz", 1, co) == first[0]


def test_two_leads_in_a_row_never_get_the_same_follow_up(sent):
    from datetime import datetime, timedelta, timezone

    for i in range(4):
        outreach.ledger.upsert_lead("outreach", "offdefault", f"n{i}", name="Same Name", contact=f"+91 90000 0000{i}",
                                    stage="contacted", detail=json.dumps({"co": "offdefault", "sent_at": dbmod.now()}))
    day = datetime.now(timezone.utc).replace(hour=6)
    outreach.tick(day + timedelta(days=4))
    outreach.tick(day + timedelta(days=8))
    texts = [t.split("<b>Message</b>:")[1] for t, _ in sent if "Follow-up" in t]
    assert len(texts) == 8 and len(set(texts)) == 8


def test_follow_ups_carry_only_a_running_offer(sent):
    from diablo import offers

    assert "Christmas" not in outreach.follow_up_message("Paws", 1) and "₹" not in outreach.follow_up_message("Paws", 2)
    assert "end date" in offers.command("offdefault A site for two weeks only")
    assert "end date" in offers.command("offdefault until 2020-01-01 An old one")
    assert "runs until" in offers.command("offdefault until 2099-01-31 Summer deal: free setup this month")
    assert "Summer deal" in outreach.follow_up_message("Paws", 1) and "Summer deal" in outreach.follow_up_message("Paws", 2)
    assert "Summer deal" not in outreach.follow_up_message("Paws", 1, "snout")
    import datetime as dt
    assert offers.active("offdefault", dt.date(2099, 2, 1)) == ""


def test_website_lead_gets_its_own_demo_site_in_the_message(sent, monkeypatch):
    made = []
    monkeypatch.setattr(outreach, "_make_demo", lambda x: made.append(x["name"]) or "https://example.github.io/demo/x.html")
    outreach.serve("Testcity")
    text, buttons = sent[-1]
    msg = unquote(buttons[0][0][1].split("text=")[1])
    assert made == ["Test Biz 2"] and "https://example.github.io/demo/x.html" in msg and "free sample website" in msg
    assert ("👀 See the demo", "https://example.github.io/demo/x.html#me") in [b for row in buttons for b in row]
    outreach.serve("Testcity")  # shown again (untapped): the same demo, not a new one
    assert made == ["Test Biz 2"]


def test_dubai_mobile_gets_a_whatsapp_button_but_a_landline_does_not():
    assert telegram.wa_link("+971 55 000 8039", "x") == "https://wa.me/971550008039?text=x"
    assert telegram.wa_link("+971 4 000 2333", "x") is None


def test_later_chat_is_not_taken_as_an_answered_leads_reply(sent, monkeypatch):
    from diablo import llm

    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"declined": False, "message": "word " * 15})
    monkeypatch.setattr(outreach, "_make_demo", lambda x: "")
    lid = _contacted(sent)
    outreach.command(f"details:{lid}")
    n = outreach._get(int(lid))["detail"]
    outreach.command("reply:they said the reel looks good")
    assert "Which lead is that?" in sent[-1][0] and outreach._get(int(lid))["detail"] == n


def test_a_reply_to_his_linkedin_note_becomes_a_lead_with_an_answer(sent, monkeypatch):
    """21 Dec: "I sent some requests with notes and got some replies, how can I tell that to Diablo?" Made-up people."""
    from diablo import linkedin, llm

    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"declined": False, "message":
        "Thanks for getting back to me! Happy to share how we'd set this up for you. Would a short call this week work?"})
    linkedin._put("li:prospect:p1", {"id": "p1", "name": "Priya Testnair", "for": "stay", "status": "contacted",
                                     "profile": "https://www.linkedin.com/in/priya-test", "note": "Hi Priya, loved your post"})
    assert outreach.command("reply:Priya Testnair replied: interested, tell me more") == ""
    text, buttons = sent[-1]
    assert "Priya Testnair" in text and buttons[0][0][1] == "https://www.linkedin.com/in/priya-test"
    assert linkedin._get("li:prospect:p1")["status"] == "accepted"
    # someone he reached himself: his words name them and say LinkedIn
    outreach.command("reply:Ravi Testkumar replied on LinkedIn for Social House: send me details")
    lead = next(x for x in outreach.waiting() if x["name"] == "Ravi Testkumar")
    assert lead["kind"] == "socialhouse" and lead["company"] == "LinkedIn" and lead["stage"] == "replied"
    assert "search/results/people" in sent[-1][1][0][0][1]
    # no name: he is asked which one, never given a new lead
    sent.clear()
    with dbmod.connect() as c:
        c.execute("UPDATE leads SET stage='won'")
    assert "Who is this chat with" in outreach.command("reply:He replied on LinkedIn: ok")


def test_a_pasted_linkedin_chat_or_screenshot_is_read_for_the_person(sent, monkeypatch):
    """23 Dec: "Can I just copy paste the whole chat or send a screenshot?" Made-up people."""
    from diablo import llm

    def fake(p, **k):
        if "OTHER person" in p:  # reading who the chat is with
            return {"name": "Meera Testrao" if "Meera" in p else "Invented Person", "company": "socialhouse", "profile": ""}
        return {"declined": False, "message": "Thanks Meera! Happy to walk you through it. Would a short call on Friday work?"}

    monkeypatch.setattr(llm, "ask_json", fake)
    paste = ("Meera Testrao\n10:32 AM\nThanks for connecting! We need help with our Instagram.\n"
             "Sanjay Stephen\n10:40 AM\nHappy to help, what are you looking for?\nMeera Testrao\n11:02 AM\n"
             "Mostly reels and ads, what would it cost?")
    outreach.command("reply:" + paste)
    lead = next(x for x in outreach.waiting() if x["name"] == "Meera Testrao")
    assert lead["kind"] == "socialhouse" and "Meera" in sent[-1][0]
    # a screenshot arrives as his caption + what the picture shows; a name the model made up is refused
    sent.clear()
    shot = "[What his picture shows: a LinkedIn messaging screen. Someone wrote: sounds good, call me tomorrow]"
    assert "Who is this chat with" in outreach.command("reply:" + shot)
    assert not any(x["name"] == "Invented Person" for x in outreach.waiting())


def test_a_pasted_chat_never_lands_in_an_open_posts_points(sent, monkeypatch):
    """23 Dec: Amit's pasted LinkedIn chat was added to Bharat's email points. Made-up people."""
    from diablo import asks, llm

    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"name": "Amit Testpathi", "company": "sol", "profile": ""}
                        if "OTHER person" in p else {"declined": False, "message": "Thanks Amit, happy to share notes. "
                                                     "Would a short call next week suit you?"})
    asks.save({"id": "b1", "name": "Bharat Testsolanki", "co": "offdefault", "status": "points", "post": "https://x/p",
               "points": "- Address Bharat\n- Ke\nAmit Testpathi (He/Him)\n1st degree connection\nBuilding a fund",
               "asked_at": "2026-12-23T10:00:00", "text": "", "need": "an app", "profile": "https://x/in/b"})
    paste = "Amit Testpathi (He/Him)\n1st degree connection\nSanjay Stephen sent the following message at 6:30 PM\nHi Amit"
    asks.points(paste)
    assert asks.get("b1")["points"].endswith("Amit Testpathi (He/Him)\n1st degree connection\nBuilding a fund")  # untouched
    assert any(x["name"] == "Amit Testpathi" and x["kind"] == "sol" for x in outreach.waiting())
    asks.points("- one more point")  # his next points: the old paste is cut out first
    assert asks.get("b1")["points"] == "- Address Bharat\n- Ke\n- one more point"


def test_a_chat_with_diablos_own_note_keeps_that_cards_company(sent, monkeypatch):
    """23 Dec owner: "since Diablo gave me the opening message, it should also know which company the lead is for"."""
    from diablo import linkedin, llm

    monkeypatch.setattr(llm, "ask_json", lambda p, **k: {"declined": False, "message":
                        "Thanks for replying! Happy to share notes on what we're building. Would a short call suit you?"})
    note = "Hi Amit, saw your post about the impact fund writing cheques for tech founders. Would love to connect."
    linkedin._put("li:prospect:s1", {"id": "s1", "name": "A. V. Testpathi", "for": "sol", "status": "contacted",
                                     "profile": "https://www.linkedin.com/in/avt", "note": note})
    paste = f"You sent the following message at 6:30 PM\\n{note}\\nThey sent the following message at 7:02 PM\\nSure, let's talk"
    outreach.command("reply:" + paste)
    lead = next(x for x in outreach.waiting() if x["name"] == "A. V. Testpathi")
    assert lead["kind"] == "sol" and linkedin._get("li:prospect:s1")["status"] == "accepted"
