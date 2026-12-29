"""Hot LinkedIn asks (owner, 18 Dec): fresh posts only, the post goes to him, his points make the email, it waits for
his ✅, his prices and portfolio links may go out, anything invented is flagged, and asks are sent first."""
from datetime import datetime, timedelta

import pytest

from diablo import asks
from diablo import coldmail as cm
from diablo import db as dbmod
from diablo import linkedin

_T = datetime.now(cm.IST)  # asks.queue() reads the real clock and drops posts after two weeks
NOW = (_T - timedelta(days=_T.weekday())).replace(hour=11, minute=0, second=0, microsecond=0)  # this week's Monday


def post_url(slug, days_ago):
    ms = int((NOW - timedelta(days=days_ago)).timestamp() * 1000)
    return f"https://www.linkedin.com/posts/{slug}_looking-for-a-crm-activity-{ms << 22}-abcd"


FRESH = {"title": "Ravi Kumar on LinkedIn: looking for a CRM partner", "url": post_url("ravikumar", 2),
         "text": "Ravi Kumar, founder at Kumar Foods. Looking for a CRM development partner, budget 3 lakh, 6 weeks. "
                 "Send proposals to ravi@kumarfoods.in"}
OLD = {"title": "Old Post on LinkedIn", "url": post_url("oldpost", 30), "text": "Old Post: looking for a CRM partner"}


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect():
        pass
    sent = []
    send = lambda text, buttons=None: sent.append((str(text), buttons))  # noqa: E731
    monkeypatch.setattr(cm.telegram, "send", send)
    monkeypatch.setattr(asks.telegram, "send", send)
    monkeypatch.setattr(linkedin, "_look", lambda q, n=8: [FRESH, OLD])
    from diablo import qc
    monkeypatch.setattr(qc, "check_text", lambda text, kind: (text, []))
    return sent


def pick(prompt, max_tokens=0):
    if "Keep ONLY posts" in prompt:
        assert "Old Post" not in prompt  # a month-old ask never reaches the model
        return {"asks": [{"n": 1, "name": "Ravi Kumar", "who": "Founder, Kumar Foods", "need": "a CRM partner",
                          "budget": "3 lakh, 6 weeks", "email": "ravi@kumarfoods.in"}]}
    return {"subject": "re: your crm post", "body": "Hi Ravi, you asked for a CRM partner. We can deliver it in 6 weeks "
            "for ₹2.8 lakh.\nhttps://offdefault.in\nOpen to a 15-minute call?",
            "follow1": "Any thoughts on the CRM?", "follow2": "Last note from me."}


def test_fresh_ask_goes_to_him_once_with_the_post(monkeypatch, mem):
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    assert asks.find(NOW) == 1
    text, buttons = mem[-1]
    assert "Asking for this" in text and "ravi@kumarfoods.in" in text and "3 lakh" in text
    assert FRESH["url"] in text and "Reply with your points" in text  # the link is in the text: he forwards it
    assert buttons[0][0][1] == FRESH["url"] and buttons[1][0][1].startswith("cm:asklater:")
    assert asks.current()["name"] == "Ravi Kumar"  # open, waiting for his points without a tap
    assert asks.find(NOW) == 0  # never twice


def test_email_must_be_written_in_the_post(monkeypatch):
    monkeypatch.setattr(asks.llm, "ask_json", lambda p, max_tokens=0: {"asks": [
        {"n": 1, "name": "Ravi Kumar", "need": "CRM", "email": "made.up@kumarfoods.in"}]})
    asks.find(NOW)
    assert asks.items()[0]["email"] == ""


def test_points_make_the_email_his_price_and_links_allowed(monkeypatch, mem):
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    asks.find(NOW)
    aid = asks.items()[0]["id"]
    assert "Send me your points" in cm.command(f"pts:{aid}")
    assert "OPEN ASK POINTS" in asks.brief_line()
    cm.command("points say we deliver in 6 weeks for ₹2.8 lakh, mention our WhatsApp CRM work")
    p = cm.get("a" + aid)
    assert p["status"] == "new" and p["email"] == "ravi@kumarfoods.in" and p["ask"] == aid
    assert cm.flags(p) == []  # his price and the portfolio link are fine
    assert cm._gate(p, cm.full_body("offdefault", p["body"], True)) == ""
    text, buttons = mem[-1]
    assert "Your email from your points" in text and buttons[0][0][1] == f"cm:ok:{p['id']}"
    assert asks.brief_line() == ""


def test_invented_price_or_other_link_is_flagged(monkeypatch):
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    asks.find(NOW)
    cm.command(f"pts:{asks.items()[0]['id']}")
    cm.command("points mention our WhatsApp CRM work")  # no price in his points
    p = cm.get("a" + asks.items()[0]["id"])
    assert any("price" in f for f in cm.flags(p))
    p["body"] += "\nhttps://example.com/other"
    assert any("link" in f for f in cm.flags(p)) and cm._gate(p, p["body"]) == "placeholder or link"


def test_no_address_asks_for_it(monkeypatch):
    monkeypatch.setattr(linkedin, "_look", lambda q, n=8: [{**FRESH, "text": "Ravi Kumar: looking for a CRM partner"}])
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    asks.find(NOW)
    aid = asks.items()[0]["id"]
    cm.command(f"pts:{aid}")
    assert "email address" in cm.command("points we build CRMs on WhatsApp")
    assert cm.get("a" + aid) is None
    cm.command("points ravi@kumarfoods.in")
    assert cm.get("a" + aid)["email"] == "ravi@kumarfoods.in"


def test_asks_go_out_before_cold_emails(monkeypatch):
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "off@gmail.com|abcdefghijklmnop")
    out = []
    monkeypatch.setattr(cm, "_send_smtp", lambda box, msg: out.append(msg["To"]))
    base = {"co": "offdefault", "subject": "hi", "body": "Hi team, a 15-minute call?", "follow1": "x", "follow2": "y",
            "status": "approved", "found": "2026-12-20", "sent": [], "business": "B", "site": "s"}
    cm.save({**base, "id": "c1", "email": "a@cold.in", "dom": "cold.in"})
    cm.save({**base, "id": "aX", "email": "b@ask.in", "dom": "ask.in", "ask": "X"})
    cm.send_due(NOW, sleep=lambda s: None)
    assert out == ["b@ask.in"]  # one fits this run: the ask, though the cold one was approved first


def test_portfolio_links_can_be_set():
    assert "behance.net/sh" in cm.command("portfolio socialhouse https://behance.net/sh, https://instagram.com/sh.")
    assert asks.links("socialhouse") == ["https://behance.net/sh", "https://instagram.com/sh"]
    assert asks.links("offdefault") == ["https://offdefault.in"]


TWO = {"title": "Meena Rao on LinkedIn: need a website", "url": post_url("meenarao", 1),
       "text": "Meena Rao, Rao Clinics. Need a website for our clinics. Email meena@raoclinics.in"}


def two_asks(prompt, max_tokens=0):
    if "Keep ONLY posts" in prompt:
        return {"asks": [{"n": 1, "name": "Ravi Kumar", "need": "a CRM partner", "email": "ravi@kumarfoods.in"},
                         {"n": 2, "name": "Meena Rao", "need": "a clinic website", "email": "meena@raoclinics.in"}]}
    return pick(prompt)


def test_one_post_at_a_time_next_after_his_ok(monkeypatch, mem):
    monkeypatch.setattr(linkedin, "_look", lambda q, n=8: [FRESH, TWO])
    monkeypatch.setattr(asks.llm, "ask_json", two_asks)
    asks.find(NOW)
    cards = [m for m in mem if "Asking for this" in m[0]]
    assert len(cards) == 1 and "Meena Rao" in cards[0][0] and "(1 more waiting)" in cards[0][0]  # freshest first
    cm.command("points say we build clinic sites in 3 weeks")
    drafted = [x for x in asks.items() if x["status"] == "drafted"][0]
    assert len([m for m in mem if "Asking for this" in m[0]]) == 1  # nothing new until he approves
    cm.command(f"ok:a{drafted['id']}")
    assert "Ravi Kumar" in mem[-1][0] and "(0 more waiting)" in mem[-1][0]


def test_not_a_fit_and_later_move_on(monkeypatch, mem):
    monkeypatch.setattr(linkedin, "_look", lambda q, n=8: [FRESH, TWO])
    monkeypatch.setattr(asks.llm, "ask_json", two_asks)
    asks.find(NOW)
    first = asks.current()["id"]
    cm.command(f"asklater:{first}")
    assert asks.current()["name"] == "Ravi Kumar"
    cm.command(f"askno:{asks.current()['id']}")
    assert asks.current()["id"] == first  # the 'later' one comes back
    assert "only one left" in cm.command(f"asklater:{first}")


def test_points_without_the_word_points_still_count(monkeypatch):
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    asks.find(NOW)
    cm.command("ravi@kumarfoods.in")  # 19 Dec: the chat passed only the address on
    assert asks.current()["email"] == "ravi@kumarfoods.in"
    cm.command("points mention our WhatsApp CRM work")
    assert [x for x in asks.items() if x["status"] == "drafted"]


def test_emailed_leads_join_the_linkedin_invite_queue_inside_the_limits(monkeypatch, mem):
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "off@gmail.com|abcdefghijklmnop")
    monkeypatch.setattr(cm, "_send_smtp", lambda box, msg: None)
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    asks.find(NOW)
    cm.command("points say we deliver in 6 weeks for ₹2.8 lakh")
    aid = asks.items()[0]["id"]
    cm.command(f"ok:a{aid}")
    base = {"co": "offdefault", "subject": "hi", "body": "Hi team, a 15-minute call?", "follow1": "x", "follow2": "y",
            "status": "approved", "found": "2026-12-20", "sent": [], "business": "Acme Logistics", "site": "s",
            "name": "", "role": ""}
    cm.save({**base, "id": "c1", "email": "info@acme.in", "dom": "acme.in"})
    cm.send_due(NOW.replace(hour=16), sleep=lambda s: None)
    q = linkedin._queue(NOW)
    assert [p["name"] for p in q[:2]] == ["Ravi Kumar", "Acme Logistics"]  # the ask first, then the cold one
    assert q[0]["profile"].endswith("/in/ravikumar") and "emailed you" in q[0]["note"] and len(q[0]["note"]) <= 200
    assert "search/results/people" in q[1]["profile"]
    cm.send_due(NOW.replace(hour=17), sleep=lambda s: None)
    assert len(linkedin._queue(NOW)) == 2  # once per address
    # the invite limits still hold: 20 used today -> nothing more today, even for emailed leads
    monkeypatch.setattr(linkedin, "_invites", lambda now: {"client": 60, "growth": 0, "days": {NOW.date().isoformat(): 20}})
    assert "done" in linkedin.next_invite(NOW)
    monkeypatch.setattr(linkedin, "_invites", lambda now: {"client": 60, "growth": 0, "days": {}})
    sent = []
    monkeypatch.setattr(linkedin, "_send_prospect", lambda pr, head="": sent.append(pr["name"]))
    linkedin.next_invite(NOW)
    assert sent == ["Ravi Kumar"]  # past the weekly client share, an emailed lead still goes before network invites
    linkedin.drop_emailed("info@acme.in")
    assert [p["name"] for p in linkedin._queue(NOW)] == ["Ravi Kumar"]


def test_where_i_left_off_screen(monkeypatch, mem):
    from diablo import leftoff, outreach
    monkeypatch.setattr(leftoff.telegram, "send", lambda text, buttons=None: mem.append((str(text), buttons)))
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    asks.find(NOW)
    leftoff.screen()
    text, buttons = mem[-1]
    assert "Where you left off" in text and "Ravi Kumar" in text and "waiting for your points" in text
    assert "WhatsApp leads" in text and "Cold emails" in text and "0/20 today" in text
    assert ("🔥 Show the open post", "cm:asknow:x") in [b for row in buttons for b in row]


def _parked(monkeypatch):
    monkeypatch.setattr(linkedin, "_look", lambda q, n=8: [FRESH, {**TWO, "text": "Meena Rao, Rao Clinics. Need a website"}])
    monkeypatch.setattr(asks.llm, "ask_json", two_asks)
    asks.find(NOW)
    meena = asks.current()["id"]  # freshest first; no address in her post
    cm.command(f"asklater:{meena}")
    return meena, asks.current()["id"]


def test_naming_a_parked_ask_keeps_it_open_for_the_address(monkeypatch, mem):
    """The address he sends next must not land on the other open card."""
    meena, ravi = _parked(monkeypatch)
    assert "Meena Rao's email" in cm.command("points Meena Rao: we build clinic sites in 3 weeks")
    assert asks.current()["id"] == meena
    cm.command("meena@raoclinics.in")
    assert cm.get("a" + meena)["email"] == "meena@raoclinics.in" and cm.get("a" + ravi) is None
    assert asks.current()["id"] == ravi  # the card that was open is open again


def test_his_words_with_a_name_and_a_colon_are_points_not_a_button(monkeypatch, mem):
    meena, _ = _parked(monkeypatch)
    cm.command("Meena: Meena Rao wants it fast, meena@raoclinics.in")
    assert cm.get("a" + meena)


def test_later_goes_behind_every_other_post(monkeypatch, mem):
    meena, ravi = _parked(monkeypatch)
    asks.save({**asks.get(meena), "later": 3})
    cm.command(f"asklater:{ravi}")
    assert asks.current()["id"] == meena  # not Ravi's own card again
    asks.save({**asks.get(meena), "asked_at": (datetime.now(cm.IST) - timedelta(hours=30)).isoformat()})
    assert asks.unstick() and asks.current()["id"] == ravi


def test_a_busy_writer_keeps_the_address_and_points_once(monkeypatch, mem):
    monkeypatch.setattr(linkedin, "_look", lambda q, n=8: [{**FRESH, "text": "Ravi Kumar: looking for a CRM partner"}])
    monkeypatch.setattr(asks.llm, "ask_json", pick)
    asks.find(NOW)

    def busy(*a, **k):
        raise RuntimeError("busy")

    monkeypatch.setattr(asks.llm, "ask_json", busy)
    assert "busy" in cm.command("points we build CRMs, ravi@kumarfoods.in")
    x = asks.current()
    assert x["email"] == "ravi@kumarfoods.in"
    cm.command("points we build CRMs, ravi@kumarfoods.in")
    assert asks.current()["points"].count("we build CRMs") == 1
