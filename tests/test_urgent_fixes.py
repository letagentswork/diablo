"""29 Dec 2026: the ten urgent fixes (chats, ended offer, double taps, keys, stuck asks, bounces, rewrites, reel
backlog, unproven claims, packed memory). Fake people and numbers only."""
import json
import zlib
from datetime import datetime, timedelta, timezone

import pytest
from cryptography.fernet import Fernet

from diablo import asks, claims, coldmail as cm, db as dbmod, keys, offers, outreach, telegram, vault

WA = "[6:41 pm, 24/12/2026] +91 90000 81234: How much you charge for this\n[6:42 pm, 24/12/2026] Sanjay: Hi, which city?"
PIC = ("(no words, just the picture)\n[What his picture shows: A WhatsApp chat screenshot with +91 90000 81234. "
       "+91 90000 81234 sent (6:41 PM): How much you charge for this]")
XMAS = ("Following up on my note about a dispatch app for your team. Worth a call?\n\n🎄 *Offdefault Christmas Special*: a "
        "custom website under *₹25k*, with a *free demo* first. Reply *YES* to start.")


@pytest.fixture
def out(monkeypatch):
    got = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None, to=None: got.append((str(text), buttons)))
    monkeypatch.setattr("diablo.llm.ask_json", lambda *a, **k: {"declined": False, "message": "Thank you for asking. "
                        "Tell me about your business and what you need, and shall we do a short call today or tomorrow?"})
    return got


def test_whatsapp_chats_and_pictures_are_chats_but_his_notes_are_not():
    assert outreach.chat_paste(WA) and outreach.chat_paste(PIC)
    assert outreach.chat_paste("24/12/2026, 18:41 - Ravi Kumar: is this available")
    for notes in ("1. site is slow\n2. no booking\n3. price 40000 for the app\ncall at 5:30 pm",
                  "Audit points\n- homepage has no form\n- email me at a@b.in\n- timeline 3 weeks"):
        assert not outreach.chat_paste(notes)


def test_unknown_number_is_a_new_lead_never_the_marked_one(out):
    lid = outreach.ledger.upsert_lead("outreach", "stay", "x", name="Marked Hotel", contact="+91 9111111111",
                                      detail=json.dumps({"co": "stay"}), stage="replied")
    with dbmod.connect() as c:
        dbmod.kv_set(c, "lead_reply", json.dumps({"id": lid, "at": dbmod.now()}))
    outreach.reply(WA)
    assert "81234" in out[-1][0] and "Marked Hotel" not in out[-1][0]
    known = outreach.ledger.upsert_lead("outreach", "stay", "y", name="Known Hotel", contact="9000081234",
                                        detail=json.dumps({"co": "stay"}), stage="contacted")
    with dbmod.connect() as c:
        c.execute("DELETE FROM leads WHERE ref LIKE 'wa:%'")
    assert outreach._find(PIC)["id"] == known


def test_a_chat_picture_never_counts_as_an_asks_points(out, monkeypatch):
    asks.save({"id": "a1", "co": "offdefault", "name": "Asha Rao", "status": "points", "post": "p", "need": "app",
               "text": "t", "profile": "https://linkedin.com/in/x", "asked_at": datetime.now(cm.IST).isoformat(), "email": ""})
    got = []
    monkeypatch.setattr(outreach, "reply", lambda t: got.append(t) or "")
    asks.points(PIC)
    assert got and not asks.get("a1").get("points")
    assert asks.drop_chat("Build the app in 3 weeks\n" + WA) == "Build the app in 3 weeks"


def test_double_tap_on_sent_does_nothing(out):
    lid = outreach.ledger.upsert_lead("outreach", "offdefault", "z", name="Biz", contact="9000000001",
                                      detail=json.dumps({"co": "offdefault"}), stage="new")
    outreach.command(f"sent:{lid}")
    n = len(out)
    assert "Already logged" in outreach.command(f"sent:{lid}") and len(out) == n
    outreach.command(f"replied:{lid}")
    assert "Already logged" in outreach.command(f"replied:{lid}")


def test_ended_offer_leaves_stored_follow_ups():
    assert offers.clean(XMAS) == "Following up on my note about a dispatch app for your team. Worth a call?"
    p = {"co": "offdefault", "follow1": XMAS, "follow2": XMAS.split("\n\n")[1]}
    assert "hristmas" not in cm.follow(p, 1) + cm.follow(p, 2) and "25k" not in cm.follow(p, 2)
    assert len(cm.follow(p, 2).split()) > 8
    assert "hristmas" not in cm.WRITE + asks.WRITE


def _ask(aid, days, **over):
    now = datetime.now(cm.IST)
    act = int((now - timedelta(days=days)).timestamp() * 1000) << 22
    return asks.save({"id": aid, "co": "offdefault", "name": f"Person {aid.upper()}x", "status": "new", "need": "app",
                      "text": "t", "post": f"https://www.linkedin.com/posts/x_activity-{act}-ab", "profile": "u", "email": "",
                      "found": now.date().isoformat(), **over})


def test_a_stuck_ask_goes_to_the_back_and_old_posts_drop_out(out):
    now = datetime.now(cm.IST)
    _ask("a", 5, status="points", asked_at=(now - timedelta(hours=30)).isoformat(), points="price 90k")
    _ask("b", 3)
    _ask("old", 16)
    assert [x["id"] for x in asks.queue()] == ["b"]
    assert asks.unstick() and asks.current()["id"] == "b" and "Person Bx" in out[-1][0]
    assert not asks.unstick()  # the new one just came
    assert asks._named("Person Ax: mail is a@b.in")["id"] == "a"


def test_shared_boxes_on_unknown_mail_servers_are_left_out(monkeypatch):
    monkeypatch.setattr("diablo.emailcheck._mx", lambda d: ["mail." + d])
    assert cm.shaky("info@acme.in") and not cm.shaky("priya@acme.in") and not cm.shaky("info@gmail.com")
    monkeypatch.setattr("diablo.emailcheck._mx", lambda d: ["aspmx.l.google.com."])
    assert not cm.shaky("info@acme.in")


def test_flagged_email_is_rewritten_and_imagined_faults_ignored(monkeypatch):
    p = {"id": "p", "co": "offdefault", "business": "Acme", "subject": "hello acme", "body": "We helped similar brands grow. "
         "Open to a call this week with our team?", "follow1": "Any thoughts on my note about the app for you?",
         "follow2": "Last note from me, happy to help later on.", "qc": ["Placeholder 'YourCompany' should be replaced"]}
    assert len(cm.flags(p)) == 1  # the made-up clients; the placeholder isn't in the text
    monkeypatch.setattr("diablo.qc.check_text", lambda t, kind="post": (t, []))
    monkeypatch.setattr(cm.llm, "ask_json", lambda *a, **k: {"body": "We build dispatch apps for teams like yours. Open to a call?"})
    assert cm.refix(p) and cm.flags(p) == [] and p["follow2"].startswith("Last note")
    assert not cm.refix({**p, "body": "We helped similar brands.", "refix": 2})


def test_no_new_reels_while_many_wait_and_one_a_day(monkeypatch):
    from diablo.agents import planner

    due = [{"id": i, "format": f, "date": "2099-01-01", "reel_id": None} for i, f in enumerate(("reel", "reel", "carousel"))]
    monkeypatch.setattr(planner, "opts", lambda: {"max_waiting_reels": 10, "max_reels_day": 1})
    monkeypatch.setattr(planner, "reels_waiting", lambda: 11)
    assert [r["format"] for r in planner._worth_making(due, due)] == ["carousel"]
    monkeypatch.setattr(planner, "reels_waiting", lambda: 10)
    assert [r["id"] for r in planner._worth_making(due, due)] == [0, 2]
    assert [r["id"] for r in planner._worth_making(due, due + [{**due[0], "id": 9, "reel_id": 5}])] == [2]


def test_unproven_claims_are_caught_and_plans_are_not():
    kb = "Pilot clinic Happy Paws signed in October.\nWe sell to clinics."
    assert claims.unproven("Happy Tails LOI signed, prepare the pitch", kb)
    assert not claims.unproven("Happy Paws signed, plan the visit", kb)
    for plan in ("Draft LOI for three clinics", "Get a signed LOI from Happy Tails", "No paying customers yet"):
        assert not claims.unproven(plan, kb), plan


def test_approve_all_leaves_unproven_ones_out(monkeypatch):
    from diablo import team
    from diablo.money import ledger

    good = ledger.queue_approval("diablo", "nothing.x", "Write the FAQ page", "saves time")
    bad = ledger.queue_approval("diablo", "nothing.x", "Use the signed Happy Tails LOI in the deck", "")
    monkeypatch.setattr(claims, "known", lambda: "")
    text = team.handle_tap("dg", "all")
    assert "1 left out" in text and [i["id"] for i in ledger.pending_approvals()] == [bad] and good != bad


def test_key_warnings(monkeypatch, out):
    now = datetime(2027, 1, 5, 6, 0, tzinfo=timezone.utc)
    monkeypatch.setenv("GH_GUIDES_TOKEN", "x")
    monkeypatch.setattr(keys, "look", lambda t: {"ok": True, "expires": "2027-01-11 18:20:00 UTC"})
    assert keys.tick(now) and "ends in 6 days" in out[-1][0] and len(out) == 1
    assert keys.tick(now) == "" and keys.tick(now + timedelta(days=1)) == ""  # once per step
    assert keys.tick(now + timedelta(days=4)) and "ends in 2 days" in out[-1][0]
    monkeypatch.setattr(keys, "look", lambda t: {"ok": False, "expires": ""})
    assert keys.tick(now + timedelta(days=8)) and "has ended" in out[-1][0]
    monkeypatch.setattr(keys, "look", lambda t: {"ok": None, "expires": ""})
    assert keys.tick(now + timedelta(days=12)) == ""  # GitHub down is not an ended key


def test_vault_reads_packed_and_plain_memory(monkeypatch):
    monkeypatch.setenv("DIABLO_DB_KEY", Fernet.generate_key().decode())
    raw = b"SQLite format 3\x00" + b"row" * 500
    assert vault.decrypt_bytes(vault._key().encrypt(raw)) == raw
    assert vault.decrypt_bytes(vault._key().encrypt(vault.PACKED + zlib.compress(raw))) == raw


def test_a_reels_public_copy_needs_no_key_that_can_expire(monkeypatch):
    from diablo import media

    monkeypatch.setenv("GH_GUIDES_TOKEN", "old")
    monkeypatch.setenv("GITHUB_TOKEN", "run")
    monkeypatch.setenv("GITHUB_REPOSITORY", "me/bot")
    api, h = media._public_cfg()
    assert api == "https://api.github.com/repos/me/bot" and h["Authorization"] == "Bearer run"
    monkeypatch.delenv("GITHUB_TOKEN")
    assert "me/bot" not in media._public_cfg()[0]
