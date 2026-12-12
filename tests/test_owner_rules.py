"""The owner's repeated complaints (4 Dec): reviews in first messages, client room for the wrong companies or only
weekly, /leads on a company name, approved reels waiting for days."""
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import pytest

from diablo import client_room, db as dbmod, leadlist

IST = ZoneInfo("Asia/Kolkata")


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    with dbmod.connect():
        pass


def test_first_message_never_mentions_reviews():
    msg = ("Hi Sri Homestay, I saw a 1-star review about the booking. Guests said it was hard to reach you. "
           "We build *fast mobile websites* with *direct bookings, no commission* and a WhatsApp button. "
           "It's Rs 4,999 and live in 5 days. Shall I send a sample?")
    out = client_room.clean_message(msg, "Sri Homestay", {"price": "Rs 4,999"})
    assert "review" not in out.lower() and "*direct bookings, no commission*" in out
    bad = client_room.clean_message("Your 2 star rating and reviews complain a lot.", "X Hotel", {"price": "not set"})
    assert "review" not in bad.lower() and "rating" not in bad.lower() and bad.startswith("Hi X Hotel")


def test_client_room_daily_for_every_company_with_clients():
    now = datetime(2026, 12, 5, 12, tzinfo=IST)  # a Saturday
    assert all(client_room.due({"id": c}, now) for c in ("stay", "offdefault", "socialhouse", "snout"))
    assert not client_room.due({"id": "sol"}, now)  # the holding company has no clients of its own
    client_room.mark({"id": "stay"}, now)
    assert not client_room.due({"id": "stay"}, now)
    assert not client_room.due({"id": "offdefault"}, now.replace(hour=9))


def test_first_messages_never_carry_a_price():
    msg = client_room.clean_message("Hi Lotus Homestay! We get you *direct bookings* with no commission. It's just "
                                    "Rs 4,999 a month. Our pricing starts low. Shall I send you a free sample for your "
                                    "rooms and a WhatsApp button so guests reach you in one tap?", "Lotus Homestay", {})
    assert "4,999" not in msg and "pricing" not in msg.lower() and "direct bookings" in msg


def test_client_room_never_sends_the_same_business_twice():
    c = {"id": "stay"}
    client_room.remember_sent(c, ["Sannidhi Service Apartments"])
    assert "sannidhi service apartments" in client_room.sent_before(c)


def test_leads_on_a_company_name_points_to_the_client_room(monkeypatch):
    from diablo import companies

    monkeypatch.setattr(companies, "find", lambda n: {"name": "Offdefault", "id": "offdefault"} if n.lower() == "offdefault" else None)
    assert "/clients Offdefault" in leadlist.start("Offdefault")
    assert leadlist.wa("(206) 244-9970") == "" and leadlist.wa("+91 90000 12345") == "https://wa.me/919000012345"


def test_unslotted_reels_post_every_three_hours(monkeypatch):
    from diablo import ceo

    monkeypatch.setattr(ceo, "_slot_for_reel", lambda rid: None)
    monkeypatch.setattr(ceo, "settings", lambda: {"schedule": {"post": "19:00"}})
    evening = datetime(2026, 12, 5, 20, 0, tzinfo=IST)
    assert ceo._reel_is_due({"id": 12}, evening, False)
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "last_post_at", (datetime.now(timezone.utc) - timedelta(hours=1)).isoformat())
    assert not ceo._reel_is_due({"id": 21}, evening, False)
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "last_post_at", (datetime.now(timezone.utc) - timedelta(hours=4)).isoformat())
    assert ceo._reel_is_due({"id": 21}, evening, False)
    assert not ceo._reel_is_due({"id": 21}, evening.replace(hour=23, minute=30), False)


def test_internal_price_words_never_reach_a_client():
    msg = ("Hi, I'm Sanjay from Offdefault. We build *custom web apps* that bring your inventory online. "
           "Since our price is not set, we offer a *free 15-minute look*. Can we chat tomorrow?")
    out = client_room.clean_message(msg, "Kirti Warehouse", {"price": "not set"})
    assert "not set" not in out and "*custom web apps*" in out
