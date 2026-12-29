"""29 Dec 2026, "easier to use": top 3 in the morning, one evening message, undo, search, voice answers, quiet nights."""
import json
from datetime import datetime

import pytest

from diablo import ceo, coldmail as cm, db as dbmod, digest, finder, outreach, telegram, today, undo
from diablo.money import ledger


@pytest.fixture
def out(monkeypatch):
    got = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None, to=None: got.append((str(text), buttons)))
    return got


def _lead(name, stage="new", **d):
    return ledger.upsert_lead("outreach", "offdefault", name, name=name, contact="9000000009",
                              detail=json.dumps({"co": "offdefault", **d}), stage=stage)


def test_top_three_puts_a_waiting_client_first(out):
    _lead("Hot Biz", "replied", said="tell me more")
    digest.task("x", "Sixty", 61)
    digest.task("y", "Tiny", 1)
    t = today.top()
    assert t[0]["text"] == "Answer 1 lead who replied" and [x["text"] for x in t][1] == "Sixty" and [x["text"] for x in t] == ["Answer 1 lead who replied", "Sixty", "Tiny"]
    for k in range(4):
        digest.task(f"k{k}", f"job {k}", 40 + k, [("Go", "a:1"), ("No", "a:2")])
    more = today.top()
    lines, rows = today.morning_block(more)
    assert len(more) == 5 and "Also today" in "\n".join(lines) and rows[-1] == [("5. Go", "a:1"), ("No", "a:2")]
    digest.note("morning", "Key ends in 7 days")
    lines, rows = today.morning_block(t)
    assert "1. Answer 1 lead" in "\n".join(lines) and "Key ends" in "\n".join(lines) and rows[0][0][1] == "lead:board"
    text = ceo.morning_text({"current": 5, "target": 1000, "needed_per_day": 3, "remaining": 995, "status": "behind", "level": 1,
                             "days_left": 3, "measured": False, "actual_per_day": None}, [], [], [], [], None, None, lines)
    assert text.index("top 3") if "top 3" in text else text.index("For you today") < text.index("Followers")


def test_evening_message_once_with_results(out):
    now = datetime.now(today.IST).replace(hour=20, minute=5)
    _lead("Sent Biz", "contacted", sent_at=dbmod.now())
    digest.note("evening", "Self-test: all steps work")
    assert today.evening_tick(now.replace(hour=19)) == ""
    assert today.evening_tick(now) and "1 lead messaged" in out[-1][0] and "Self-test" in out[-1][0]
    assert today.evening_tick(now) == "" and len(out) == 1


def test_undo_a_lead_tap_and_not_an_approval(out):
    lid = _lead("Oops Biz", msg="hi")
    ceo.handle_action({"type": "lead", "arg": f"sent:{lid}"}, [])
    assert outreach._get(lid)["stage"] == "contacted"
    ceo.handle_action({"type": "lead", "arg": f"sent:{lid}"}, [])  # a double tap doesn't take the undo away
    ceo.handle_action({"type": "undo", "arg": ""}, [])
    assert outreach._get(lid)["stage"] == "new" and "Undone" in out[-1][0]
    ceo.handle_action({"type": "undo"}, [])
    assert "Nothing to undo" in out[-1][0]
    undo.after(undo.before({"type": "ap", "arg": "5"}))
    assert "can't undo" in undo.last()


def test_undo_is_too_late_once_it_went_out(out):
    p = cm.save({"id": "m1", "co": "offdefault", "email": "a@example.in", "business": "Acme", "status": "new", "sent": []})
    snap = undo.before({"type": "cm", "arg": "ok:m1"})
    cm.save({**p, "status": "approved"})
    undo.after(snap)
    cm.save({**p, "status": "sent", "sent": [{"at": "x"}]})
    assert "Too late" in undo.last() and cm.get("m1")["status"] == "sent"


def test_undo_brings_a_rejected_reel_back(out):
    with dbmod.connect() as c:
        c.execute("INSERT INTO reels (id, status, created_at, updated_at) VALUES (7, 'awaiting_approval', 'x', 'x')")
    ceo.handle_action({"type": "reject", "reel_id": 7, "arg": "7"}, [])
    undo.last()
    with dbmod.connect() as c:
        assert c.execute("SELECT status FROM reels WHERE id=7").fetchone()[0] == "awaiting_approval"


def test_find_what_he_sent(out):
    _lead("DLR Grand Test", "contacted", msg="Hi DLR team, a simple booking page", sent_at="2026-12-20")
    _lead("Other Place", "contacted", msg="Hi other")
    assert finder.search("what did I send DLR Grand?") == ""
    assert "simple booking page" in out[-1][0] and "Other Place" not in out[-1][0] and "2026-12-20" in out[-1][0]
    assert "Nothing found" in finder.search("zzqq") and "Tell me a name" in finder.search("what did I send")


def test_new_menu_words_and_commands():
    assert telegram.text_action("🔥 Hot leads") == {"type": "lead", "arg": "list"}
    assert telegram.text_action("↩️ Undo last tap")["type"] == "undo" and telegram.text_action("/find Asha")["arg"] == "Asha"


def test_quiet_nights_are_silent_but_taps_ring(monkeypatch):
    monkeypatch.setattr(telegram, "_cfg", lambda: {"quiet_hours": [22, 8]})
    monkeypatch.delenv("GITHUB_WORKFLOW", raising=False)
    assert telegram.quiet_now(23) and telegram.quiet_now(6) and not telegram.quiet_now(8) and not telegram.quiet_now(21)
    monkeypatch.setenv("GITHUB_WORKFLOW", "Diablo tap")
    assert not telegram.quiet_now(23)
    seen = {}

    class R:
        status_code = 200

        def json(self):
            return {"ok": True, "result": {}}

    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1:x")
    monkeypatch.setattr(telegram, "quiet_now", lambda: True)
    monkeypatch.setattr(telegram.requests, "post", lambda url, data=None, files=None, timeout=0: seen.update(data) or R())
    telegram._call_bot("sendMessage", {"chat_id": "1", "text": "x"}, None, "main")
    assert seen["disable_notification"] == "true"


def test_a_voice_note_gets_a_voice_answer(monkeypatch, out):
    said = []
    monkeypatch.setattr("diablo.relay.url", lambda: "https://x")
    monkeypatch.setattr("diablo.relay.chat", lambda t: {"reply": "All fine, two leads replied.", "action": None})
    monkeypatch.setattr(telegram, "send_voice", lambda t, **k: said.append(t))
    ceo.handle_action({"type": "chat", "arg": "how are we doing", "spoken": True}, [])
    ceo.handle_action({"type": "chat", "arg": "how are we doing"}, [])
    assert said == ["All fine, two leads replied."]
