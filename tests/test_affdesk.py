"""Carrera's affiliate desk: one form a day, tap handling, inbox reading, payouts counted once."""
from datetime import datetime

from diablo import db as dbmod
from diablo.money import affdesk, carrera, ledger


def _setup(tmp_path, monkeypatch, statuses=None):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    cfg = {"carrera": {"affiliate_status": statuses or {}}, "guides": {"pages_url": "https://x.github.io/guides/"}}
    monkeypatch.setattr(affdesk, "settings", lambda: cfg)
    monkeypatch.setattr(carrera, "_followers", lambda: 1234)
    monkeypatch.setattr(carrera, "_audience", lambda: {"newsletter": 0, "telegram": 0, "discord": 0, "total": 0})
    with dbmod.connect() as c:
        carrera.ensure_tables(c)
        carrera._seed(c)


def test_owner_statuses_only_move_forward(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {"ElevenLabs": "joined", "n8n": "applied", "beehiiv": "joined"})
    assert affdesk.apply_owner_statuses() == 3
    with dbmod.connect() as c:
        c.execute("UPDATE affiliates SET signup_status='joined' WHERE tool='n8n'")
    assert affdesk.apply_owner_statuses() == 0  # n8n stays joined, not back to applied
    st = {a["tool"]: a["signup_status"] for a in carrera.affiliates()}
    assert st["ElevenLabs"] == "joined" and st["n8n"] == "joined" and st["beehiiv"] == "joined"


def test_one_form_a_day_and_buttons(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {"Make": "joined", "n8n": "applied", "ElevenLabs": "joined", "beehiiv": "joined"})
    affdesk.apply_owner_statuses()
    sent = []
    from diablo import telegram
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append((str(text), buttons)))
    morning = datetime(2026, 12, 1, 8, 0, tzinfo=affdesk.IST)
    assert affdesk.daily_form(morning) is None  # before 09:00
    ten = datetime(2026, 12, 1, 10, 0, tzinfo=affdesk.IST)
    assert affdesk.daily_form(ten)
    assert affdesk.daily_form(ten) is None  # only one a day
    assert len(sent) == 1
    text, buttons = sent[0]
    first = affdesk.queue()[0]["tool"]
    assert first in text and "<code>" in text and "Instagram" in text
    assert buttons[0][0][1] == f"af:done:{first}"
    # not answered -> the same program comes back tomorrow
    affdesk.daily_form(datetime(2026, 12, 2, 10, 0, tzinfo=affdesk.IST))
    assert first in sent[1][0]
    assert "applied" in affdesk.handle_tap(f"done:{first}")
    assert first not in [r["tool"] for r in affdesk.queue()]
    nxt = affdesk.queue()[0]["tool"]
    assert "line" in affdesk.handle_tap(f"later:{nxt}")
    assert nxt not in [r["tool"] for r in affdesk.queue()]


def test_classify_and_amount():
    assert affdesk.classify("Your payout of $23.50 is on the way", "") == "payout"
    assert affdesk.classify("Your application", "Unfortunately we have not approved it") == "rejected"
    assert affdesk.classify("Welcome to the Lovable Partner Program", "") == "approved"
    assert affdesk.classify("You earned a commission!", "") == "commission"
    assert affdesk.amount("Your payout of $1,023.50 is on the way") == (1023.5, "USD")
    assert affdesk.amount("We sent 40 EUR") == (40.0, "EUR")
    assert affdesk.amount("no money here") is None


def test_find_link():
    text = ("Unsubscribe https://x.com/unsub?ref=1 Dashboard https://dash.partnerstack.com/login "
            "Share your link: https://try.elevenlabs.io/abc123x.")
    assert affdesk.find_link(text, ["ElevenLabs"]) == "https://try.elevenlabs.io/abc123x"
    assert affdesk.find_link("Your link https://www.beehiiv.com/?via=letagents", ["beehiiv"]) == \
        "https://www.beehiiv.com/?via=letagents"
    assert affdesk.find_link("nothing useful https://lovable.dev/pricing", ["Lovable"]) is None


def test_inbox_approval_link_and_payout_once(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, {"Lovable": "applied", "ElevenLabs": "joined"})
    affdesk.apply_owner_statuses()
    from diablo.money import gmail
    mails = {
        "m1": {"id": "m1", "from": "Lovable <partners@lovable.dev>", "subject": "Welcome to the Lovable Partner Program",
               "snippet": "You're approved", "date": "", "text": "Your link: https://lovable.dev/?via=letagents"},
        "m2": {"id": "m2", "from": "ElevenLabs via PartnerStack <hi@partnerstack.com>",
               "subject": "Your ElevenLabs payout of $12.40 was sent", "snippet": "", "date": "", "text": ""},
        "m3": {"id": "m3", "from": "Random <x@y.com>", "subject": "Make money fast", "snippet": "", "date": "",
               "text": ""},
    }
    monkeypatch.setattr(gmail, "search", lambda q, limit=25: list(mails))
    monkeypatch.setattr(gmail, "read", lambda mid: mails[mid])
    news = affdesk.check_inbox()
    st = {a["tool"]: a for a in carrera.affiliates()}
    assert st["Lovable"]["signup_status"] == "joined"
    assert any("Lovable approved" in n for n in news)
    assert any("12.4 USD" in n for n in news)
    assert any(a["action"] == "carrera.use_link" for a in ledger.pending_approvals())
    assert affdesk.check_inbox() == []  # every email handled once; payout not counted twice
    with dbmod.connect() as c:
        assert c.execute("SELECT COUNT(*) FROM revenue WHERE source='affiliate:elevenlabs'").fetchone()[0] == 1
