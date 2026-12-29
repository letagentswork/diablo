"""Testimonial and referral asks: once per client, 14 days after won, words never changed. Invented names only."""
import json
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod, digest, referrals as ref
from diablo.money import ledger

NOW = datetime(2026, 12, 29, 6, 0, tzinfo=timezone.utc)


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(ref.telegram, "send", lambda text, buttons=None: out.append((str(text), buttons)))
    return out


def won(name="Hill Test Stay", days=20, contact="90000 12345", stage="won", **detail):
    lid = ledger.upsert_lead("outreach", "stay", f"{name}{contact}", name=name, contact=contact, stage=stage,
                             detail=json.dumps({"co": "stay", **detail}))
    with dbmod.connect() as c:
        c.execute("UPDATE leads SET updated_at=? WHERE id=?", ((NOW - timedelta(days=days)).isoformat(), lid))
    return lid


def test_asks_once_after_two_weeks():
    lid = won()
    won("Fresh Test Inn", days=5, contact="90000 11111")
    won("Talking Test Inn", contact="90000 22222", stage="replied")
    assert ref.tick(NOW.replace(hour=2)) == "" and ref.tick(NOW) and ref.tick(NOW) == ""  # after 10:00, once a day
    [t] = digest.take("task")
    assert "Hill Test Stay" in t["text"] and t["buttons"][0][1].startswith("https://wa.me/919000012345?text=Hi")
    assert t["buttons"][1][1] == f"ref:sent:{lid}"
    ref.command(f"sent:{lid}")
    assert not any("Hill" in x["text"] for d in range(1, 40) if ref.tick(NOW + timedelta(days=d)) for x in digest.take("task"))


def test_untapped_ask_comes_back_weekly_three_times():
    won()
    assert sum(bool(ref.tick(NOW + timedelta(days=d))) for d in range(60)) == 3


def test_same_business_twice_is_one_client():
    won()
    won("Hill Test Stay Rooms", contact="+91 90000 12345")
    assert sum(bool(ref.tick(NOW + timedelta(days=d))) for d in range(6)) == 1


def test_linkedin_client_gets_a_copy_button_that_fits():
    won("A Client With A Really Long Business Name Private Limited", contact="", li="https://www.linkedin.com/in/test")
    ref.tick(NOW)
    b = digest.take("task")[0]["buttons"]
    assert b[0][1].startswith("copy:") and len(b[0][1]) <= 261 and b[1][1].endswith("/in/test")


def test_words_are_saved_as_they_are_and_private_until_yes(sent):
    lid = won()
    words = "Good work: they  was quick\nand kind.. 5 stars"
    assert ref.command(ref.telegram.text_action(f"/now hill test: {words}")["arg"]) == ""  # as a typed command brings it
    t = ref._rows("testimonial:")[f"{lid}-1"]
    assert t["words"] == words and t["ok"] is False and words in sent[-1][0]
    ref.command(f"hill test: {words}")
    assert len(ref._rows("testimonial:")) == 1  # pasted twice
    ref.command(f"yes:{lid}-1")
    assert ref._rows("testimonial:")[f"{lid}-1"]["ok"] is True and "may be shown" in ref.command("")
    ref.command(f"private:{lid}-1")
    assert "(private)" in ref.command("")


def test_unknown_or_unclear_client_saves_nothing(sent):
    won()
    won("Hill Test Cafe", contact="90000 33333")
    assert "More than one" in ref.command("Hill: great") and "No won client" in ref.command("Sea View: great")
    assert "like this" in ref.command("great work") and not ref._rows("testimonial:") and not sent
