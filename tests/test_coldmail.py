"""Cold email desk (Veneno): nothing sends without his approval, warm-up caps, office hours, one business once,
follow-ups in the thread, replies stop sequences, opt-outs are permanent, bounces pause the mailbox."""
import email
from datetime import datetime

import pytest

from diablo import coldmail as cm
from diablo import db as dbmod

IST = cm.IST
MON_11 = datetime(2026, 12, 21, 11, 0, tzinfo=IST)  # a Monday
SITE_TEXT = "Acme Logistics, Chennai. Founded by Priya Raman, Managing Director. 40 trucks, manual dispatch."
GOOD = {"n": 1, "email": "priya@acmelogistics.in", "name": "Priya Raman", "role": "Managing Director",
        "business": "Acme Logistics", "why_them": "40 trucks run by hand", "why_buy": "dispatch app saves hours",
        "score": 8, "subject": "dispatch for acme", "body": "Hi Priya, saw you run 40 trucks from Chennai. We build "
        "dispatch apps that cut the calls. Open to a 15-minute call this week?", "follow1": "One more idea: live "
        "tracking for your clients. Worth a quick call?", "follow2": "Last note from me. Happy to help whenever it fits."}


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect():
        pass
    sent = []
    monkeypatch.setattr(cm.telegram, "send", lambda text, buttons=None: sent.append((str(text), buttons)))
    monkeypatch.setattr(cm, "_dispatch", lambda topic: True)
    monkeypatch.setattr(cm, "_icp", lambda co: "SMEs")
    monkeypatch.setattr("diablo.emailcheck._mx", lambda d: ["aspmx.l.google.com"])
    return sent


@pytest.fixture
def outbox(monkeypatch):
    out = []
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "sanjay.off@gmail.com|abcd efgh ijkl mnop")
    monkeypatch.setattr(cm, "_send_smtp", lambda box, msg: out.append(msg))
    return out


def _found(monkeypatch, emails=("priya@acmelogistics.in", "info@acmelogistics.in"), reply=None):
    monkeypatch.setattr(cm, "_candidates", lambda co, turn: ["https://acmelogistics.in"])
    monkeypatch.setattr(cm, "site_emails", lambda url: (SITE_TEXT, list(emails)))
    monkeypatch.setattr(cm.llm, "ask_json", lambda *a, **k: reply if reply is not None else {"emails": [GOOD]})
    monkeypatch.setattr("diablo.emailcheck.check", lambda a: {"verdict": "risky"})
    monkeypatch.setattr("diablo.qc.check_text", lambda text, kind="post": (text, []))


def _send_day(day: int, month: int = 12, year: int = 2026) -> int:
    """Every 30-minute run of one day, like the real schedule."""
    return sum(cm.send_due(datetime(year, month, day, h, m, tzinfo=IST), sleep=lambda s: None)
               for h in range(10, 18) for m in (5, 35))


def _approved(**over) -> dict:
    p = {"id": over.pop("id", "p1"), "co": "offdefault", "email": "priya@acmelogistics.in", "site": "https://acmelogistics.in",
         "name": "Priya Raman", "role": "MD", "business": "Acme Logistics", "why_them": "", "why_buy": "", "score": 8,
         "subject": "dispatch for acme", "body": GOOD["body"], "follow1": GOOD["follow1"], "follow2": GOOD["follow2"],
         "status": "approved", "found": "2026-12-21", "sent": [], "flags": []}
    p.update(over)
    return cm.save(p)


def test_mailbox_from_secret(monkeypatch):
    assert cm.mailbox("offdefault") is None
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "a@gmail.com|abcd efgh")
    assert cm.mailbox("offdefault") == {"addr": "a@gmail.com", "pw": "abcdefgh", "smtp": "smtp.gmail.com", "imap": "imap.gmail.com"}
    monkeypatch.setenv("COLD_MAIL_SOCIALHOUSE", "s@studio.in|pw|smtp.zoho.in|imap.zoho.in")
    assert cm.mailbox("socialhouse")["smtp"] == "smtp.zoho.in"
    monkeypatch.setenv("COLD_MAIL_SOCIALHOUSE", "no password here")
    assert cm.mailbox("socialhouse") is None


def test_find_writes_drafts_that_wait_for_him(monkeypatch):
    _found(monkeypatch)
    assert cm.find("offdefault", MON_11) == 1
    p = cm.prospects("offdefault")[0]
    assert p["status"] == "new" and p["email"] == "priya@acmelogistics.in" and p["name"] == "Priya Raman"
    assert not cm.flags(p)
    # the same business is never written twice, by either company
    assert cm.find("offdefault", MON_11) == 0
    assert cm.find("socialhouse", MON_11) == 0


def test_find_rejects_addresses_and_names_not_on_the_site(monkeypatch):
    _found(monkeypatch, reply={"emails": [{**GOOD, "email": "ceo@other.com"}]})
    assert cm.find("offdefault", MON_11) == 0
    _found(monkeypatch, reply={"emails": [{**GOOD, "name": "Rahul Mehta"}]})
    assert cm.find("offdefault", MON_11) == 1
    assert cm.prospects()[0]["name"] == ""  # made-up name dropped: greets the team instead


def test_price_or_link_is_flagged_and_left_out_of_approve_all(monkeypatch, mem):
    _found(monkeypatch, reply={"emails": [{**GOOD, "body": GOOD["body"] + " Plans from Rs 50,000. See https://x.in"}]})
    cm.find("offdefault", MON_11)
    p = cm.prospects()[0]
    assert any("price" in f for f in cm.flags(p)) and any("link" in f for f in cm.flags(p))
    assert cm.morning_card("offdefault")
    assert "1 flagged" in mem[-1][0] and "No mailbox yet" in mem[-1][0]
    cm.command("all:offdefault")
    assert cm.get(p["id"])["status"] == "new"


def test_nothing_sends_without_approval_or_outside_hours(outbox):
    _approved(status="new")
    assert cm.send_due(MON_11, sleep=lambda s: None) == 0
    cm.command("ok:p1")
    assert cm.send_due(datetime(2026, 12, 21, 8, 0, tzinfo=IST), sleep=lambda s: None) == 0   # before 10:00
    assert cm.send_due(datetime(2026, 12, 26, 11, 0, tzinfo=IST), sleep=lambda s: None) == 0  # Saturday
    cm.command("pause")
    assert cm.send_due(MON_11, sleep=lambda s: None) == 0
    cm.command("resume")
    assert cm.send_due(MON_11, sleep=lambda s: None) == 1
    m = outbox[0]
    assert m["To"] == "priya@acmelogistics.in" and m["Subject"] == "dispatch for acme"
    body = m.get_content()
    assert cm.SIGN["offdefault"] in body and cm.OPT_OUT in body
    assert cm.get("p1")["status"] == "sent"


def test_no_mailbox_no_send(monkeypatch):
    monkeypatch.setattr(cm, "_send_smtp", lambda box, msg: pytest.fail("sent without a mailbox"))
    _approved()
    assert cm.send_due(MON_11, sleep=lambda s: None) == 0


def test_warm_up_cap_and_pacing(outbox):
    for i in range(40):
        _approved(id=f"p{i}", email=f"x{i}@biz{i}.in")
    assert 1 <= cm.send_due(datetime(2026, 12, 21, 10, 5, tzinfo=IST), sleep=lambda s: None) <= 4  # spread over the day
    _send_day(21)
    assert len(outbox) == cm.START  # first sending day: 10
    assert _send_day(22) == cm.START + cm.STEP  # second day: 13
    assert _send_day(23) == cm.START + 2 * cm.STEP


def test_follow_ups_go_in_the_same_thread(outbox):
    _approved()
    cm.send_due(MON_11, sleep=lambda s: None)
    first_id = outbox[0]["Message-ID"]
    assert cm.send_due(datetime(2026, 12, 23, 11, 0, tzinfo=IST), sleep=lambda s: None) == 0  # day 2: not yet
    assert cm.send_due(datetime(2026, 12, 24, 11, 0, tzinfo=IST), sleep=lambda s: None) == 1  # day 3
    fu = outbox[1]
    assert fu["Subject"] == "Re: dispatch for acme" and fu["In-Reply-To"] == first_id
    assert cm.OPT_OUT in fu.get_content() and GOOD["follow1"] in fu.get_content()  # every cold email can say no
    cm.send_due(datetime(2026, 12, 28, 11, 0, tzinfo=IST), sleep=lambda s: None)  # day 7
    assert cm.get("p1")["status"] == "done" and len(outbox) == 3
    cm.send_due(datetime(2027, 1, 5, 11, 0, tzinfo=IST), sleep=lambda s: None)
    assert len(outbox) == 3


def _mail(frm: str, body: str, subject: str = "Re: dispatch for acme", **headers) -> email.message.Message:
    m = email.message.EmailMessage()
    m["From"], m["Subject"], m["Message-ID"] = frm, subject, "<r1@acme>"
    for k, v in headers.items():
        m[k.replace("_", "-")] = v
    m.set_content(body)
    return email.message_from_bytes(m.as_bytes())


def test_reply_stops_the_sequence_and_becomes_a_lead(outbox, monkeypatch, mem):
    _approved()
    _approved(id="p2", email="ops@acmelogistics.in")
    cm.send_due(MON_11, sleep=lambda s: None)  # one goes out, the other waits
    monkeypatch.setattr(cm.llm, "ask_json", lambda *a, **k: {"text": "Thanks Priya! Tomorrow 11am or Wednesday 4pm?"})
    assert cm.handle_mail("offdefault", _mail("Priya <priya@acmelogistics.in>", "Sounds good, tell me more.\n\n"
                                              "On Mon, Sanjay wrote:\n> Hi Priya")) == "reply"
    p = cm.get("p1")
    assert p["status"] == "replied" and p["said"] == "Sounds good, tell me more."
    assert "replied" in mem[-1][0] and any("cm:send:p1" in str(b) for b in mem[-1][1])
    with dbmod.connect() as c:
        assert c.execute("SELECT stage FROM leads WHERE ref='mailto:priya@acmelogistics.in'").fetchone()["stage"] == "replied"
    n = len(outbox)
    cm.send_due(datetime(2026, 12, 24, 11, 0, tzinfo=IST), sleep=lambda s: None)  # day 3: nobody at Acme gets one
    assert len(outbox) == n and cm.get("p2")["status"] == "done"
    assert cm.command("send:p1").startswith("✅") and outbox[-1]["In-Reply-To"] == "<r1@acme>"
    assert "already" in cm.command("send:p1")


def test_opt_out_is_permanent_and_quotes_dont_count(outbox):
    _approved()
    cm.send_due(MON_11, sleep=lambda s: None)
    assert cm.handle_mail("offdefault", _mail("priya@acmelogistics.in", "Thanks!\n\n> reply \"no\" and I won't email")) == "reply"
    _approved(id="p3", email="raj@other.in")
    _send_day(22)
    assert cm.handle_mail("offdefault", _mail("raj@other.in", "No thanks, please remove me.")) == "optout"
    assert cm.stopped("raj@other.in") and cm.get("p3")["status"] == "optout"
    assert cm._gate(cm.get("p3"), "x") == "opted out"


def test_no_problem_is_not_a_no_and_undo_works(outbox, mem):
    for i, words in enumerate(["No problem, tell me more", "No worries, call me Tuesday", "Nope", "no.", "Not interested"]):
        _approved(id=f"q{i}", email=f"a{i}@biz{i}.in", dom=f"biz{i}.in")
    _send_day(21)
    got = [cm.handle_mail("offdefault", _mail(f"a{i}@biz{i}.in", w)) for i, w in
           enumerate(["No problem, tell me more", "No worries, call me Tuesday", "Nope", "no.", "Not interested"])]
    assert got == ["reply", "reply", "optout", "optout", "optout"]
    assert "asked not to be emailed" in mem[-1][0] and "cm:undo:q4" in str(mem[-1][1])
    assert "leads" in cm.command("undo:q4")
    assert not cm.stopped("a4@biz4.in") and cm.get("q4")["status"] == "replied"
    with dbmod.connect() as c:
        assert c.execute("SELECT stage FROM leads WHERE ref='mailto:a4@biz4.in'").fetchone()["stage"] == "replied"


def test_free_mail_addresses_are_one_business_by_website(outbox, monkeypatch):
    _approved(id="g1", email="acme.chennai@gmail.com", dom="acmelogistics.in")
    _approved(id="g2", email="otherbiz@gmail.com", dom="otherbiz.in")
    _send_day(21)
    assert cm.handle_mail("offdefault", _mail("someoneelse@gmail.com", "hi")) == ""  # gmail.com is not one business
    assert cm.handle_mail("offdefault", _mail("acme.chennai@gmail.com", "Yes, interested")) == "reply"
    assert cm.get("g2")["status"] == "sent"


def test_only_write_what_tomorrow_can_send(monkeypatch):
    assert cm.room_for_new("offdefault", MON_11) == cm.START
    for i in range(7):
        _approved(id=f"w{i}", email=f"w{i}@w{i}.in")
    assert cm.room_for_new("offdefault", MON_11) == cm.START - 7
    _found(monkeypatch)
    for i in range(3):
        _approved(id=f"v{i}", email=f"v{i}@v{i}.in", status="new")
    assert cm.find("offdefault", MON_11) == 0  # queue already full


def test_auto_reply_is_ignored_and_strangers_are_not_ours(outbox):
    _approved()
    cm.send_due(MON_11, sleep=lambda s: None)
    assert cm.handle_mail("offdefault", _mail("priya@acmelogistics.in", "I'm away", subject="Out of Office")) == "auto"
    assert cm.handle_mail("offdefault", _mail("someone@random.com", "hello")) == ""
    assert cm.get("p1")["status"] == "sent"


def test_bounces_pause_the_mailbox(outbox, mem):
    for i in range(3):
        _approved(id=f"b{i}", email=f"gone{i}@dead{i}.in")
    _send_day(21)
    for i in range(3):
        assert cm.handle_mail("offdefault", _mail("MAILER-DAEMON@googlemail.com", f"Delivery failed to gone{i}@dead{i}.in",
                                                  subject="Delivery Status Notification")) == "bounce"
    assert "paused" in mem[-1][0]
    _approved(id="p9", email="new@fine.in")
    assert _send_day(22) == 0
    cm.command("resume offdefault")
    assert _send_day(23) == 1


def test_morning_flow_and_buttons(monkeypatch, outbox, mem):
    _found(monkeypatch)
    started = []
    monkeypatch.setattr(cm, "_dispatch", lambda topic: started.append(topic) or True)
    monkeypatch.setattr(cm, "read_replies", lambda now=None: {})
    cm.tick(datetime(2026, 12, 21, 7, 5, tzinfo=IST))
    assert started == ["find"] and "Cold email desk is on" in mem[0][0]
    cm.find("offdefault", MON_11)
    cm.tick(datetime(2026, 12, 21, 9, 5, tzinfo=IST))
    assert "1 cold email ready" in mem[-1][0]
    cm.command("next:offdefault")
    assert "Acme Logistics" in mem[-1][0] and "For you only" in mem[-1][0]
    pid = cm.prospects()[0]["id"]
    cm.command(f"ok:{pid}")
    assert cm.get(pid)["status"] == "approved"
    assert "already" in cm.command(f"skip:{pid}")


def test_status_and_setup_never_show_secrets(monkeypatch):
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "sanjay.off@gmail.com|abcd efgh ijkl mnop")
    assert "abcd" not in cm.status() and "abcd" not in str(cm.command("setup"))
    assert "Social House" in cm.status() and "no mailbox yet" in cm.status()


def test_their_words_cut_the_quote():
    assert cm.their_words("Yes please\nOn Mon, 21 Dec 2026 at 11:00, Sanjay <a@b.c> wrote:\n> old") == "Yes please"


def test_candidates_prefer_busy_local_businesses(monkeypatch):
    biz = [{"website": "https://small.in", "reviews": 5}, {"website": "https://www.busy.in/", "reviews": 300},
           {"website": "https://justdial.com/x", "reviews": 900}, {"website": "https://mid.in", "reviews": 40},
           {"website": "", "reviews": 999}, {"website": "https://taken.in", "reviews": 80}]
    monkeypatch.setattr("diablo.maps.search", lambda qs, timeout=600: biz)
    monkeypatch.setattr("diablo.webtools.search", lambda q, n=5: pytest.fail("web search used while Maps worked"))
    cm._put("cm:dom:taken.in", "offdefault")
    assert cm._candidates("offdefault", 1) == ["https://www.busy.in/", "https://mid.in"]
    monkeypatch.setattr("diablo.maps.search", lambda qs, timeout=600: [])
    monkeypatch.setattr("diablo.webtools.search", lambda q, n=5: [{"url": "https://acme.in"}, {"url": "https://wikipedia.org/x"}])
    assert cm._candidates("offdefault", 1) == ["https://acme.in"]


def test_invented_claims_and_wrong_company_are_flagged_old_drafts_rechecked():
    base = {"business": "Sakthi Gear Products", "subject": "gear systems", "follow2": "Last note from me.",
            "follow1": "We also build dealer portals. Worth a chat?"}
    ok = {**base, "body": "Hi team, integrating your operations and reporting is what we do. A 15-minute call?"}
    assert cm._clean_reason(ok) == []  # "integrating", "operations" are not "rating"
    bad = [("At Sakthi Gear Products, we build ERP.", "writes as if from"), ("At YourCompany, we build ERP.", "invents"),
           ("Open to a free business automation audit?", "invents"), ("We recently helped similar beauty brands grow.", "invents"),
           ("We cut admin by 40% for clients.", "invents")]
    for body, why in bad:
        assert any(why in f for f in cm._clean_reason({**base, "body": body})), body
    old = cm.save({**ok, "id": "o1", "co": "offdefault", "email": "a@sakthigear.com", "status": "new",
                   "flags": ["body mentions reviews or faults", "Comma splice after greeting"]})
    assert cm.flags(old) == ["Comma splice after greeting"]  # stale rule flag dropped, QC's note kept


def test_mailbox_check_logs_in_sends_nothing_and_hides_the_password(monkeypatch):
    sent, logins = [], []
    monkeypatch.setattr(cm.telegram, "send", lambda m, **k: sent.append(str(m)))

    class Box:
        def __init__(self, host, port, timeout=None): self.host = host
        def __enter__(self): return self
        def __exit__(self, *a): return False
        def login(self, addr, pw):
            logins.append((self.host, pw))
            if pw == "wrong": raise cm.smtplib.SMTPAuthenticationError(535, b"bad")
        def send_message(self, m): raise AssertionError("check must not send")

    monkeypatch.setattr(cm.smtplib, "SMTP_SSL", Box)
    monkeypatch.setattr(cm.imaplib, "IMAP4_SSL", Box)
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "off.mail@gmail.com|abcd efgh ijkl mnop")
    cm.command("check")
    assert ("smtp.gmail.com", "abcdefghijklmnop") in logins and ("imap.gmail.com", "abcdefghijklmnop") in logins
    assert "sending ✅; reading ✅" in sent[-1] and "no mailbox yet" in sent[-1] and "abcd" not in sent[-1]
    monkeypatch.setenv("COLD_MAIL_OFFDEFAULT", "off.mail@gmail.com|wrong")
    cm.command("check")
    assert "sending ❌" in sent[-1] and "wrong" not in sent[-1] and "5 characters" in sent[-1]


def test_an_email_he_has_on_his_screen_is_never_rewritten(monkeypatch, mem):
    """His ✅ must send the words on the card, not a later rewrite."""
    _approved(status="new", body="We helped similar brands grow. Open to a 15-minute call this week?")
    monkeypatch.setattr("diablo.qc.check_text", lambda text, kind="post": (text, []))
    monkeypatch.setattr(cm.llm, "ask_json", lambda *a, **k: {"body": "Other words. Open to a 15-minute call this week?"})
    cm.command("review offdefault")
    cm.tick(MON_11)
    assert cm.get("p1")["body"].startswith("We helped") and not cm.refix(cm.get("p1"))


def test_real_qc_notes_survive_apostrophes():
    p = {"co": "socialhouse", "subject": "hi", "body": "Hello there"}
    assert cm._real_note("The email doesn't end properly and it's cut off", p)
    assert not cm._real_note("Placeholder 'YourCompany' should be replaced", p)
    assert cm._real_note("Signed as OFFDEFAULT, the wrong company", p)
    assert not cm._real_note("Offdefault looks misspelled", {**p, "co": "offdefault"})


def test_his_running_offer_with_a_link_goes_out(outbox, monkeypatch):
    _approved(status="sent", sent=[{"at": "2026-12-18T11:00:00+05:30", "id": "<a@b>", "step": 0}])
    monkeypatch.setattr("diablo.offers.active", lambda co, today=None: "New year offer: https://offdefault.in/offer")
    assert cm.send_due(MON_11, sleep=lambda s: None) == 1
    assert "offdefault.in/offer" in outbox[0].get_content() and cm.get("p1")["status"] == "sent"


def test_a_line_break_in_a_subject_doesnt_stop_the_desk(outbox):
    _approved(subject="dispatch\nfor acme")
    assert cm.send_due(MON_11, sleep=lambda s: None) == 1 and outbox[0]["Subject"] == "dispatch for acme"
