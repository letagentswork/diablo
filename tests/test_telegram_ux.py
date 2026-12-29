"""Phone-friendly Telegram: fmt helpers, HTML fallback, digest text, keyboard taps, voice notes, ntfy alarm."""
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo

import pytest

from diablo import alarm, ceo, fmt, team, telegram
from diablo import db as dbmod


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "111")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "x")


# ---------------------------------------------------------------- fmt

def test_escape_and_helpers():
    assert fmt.esc("a <b> & c") == "a &lt;b&gt; &amp; c"
    assert fmt.esc(fmt.b("x")) == "<b>x</b>"  # Html is not escaped twice
    assert fmt.h("Today", "📅") == "<b>📅 Today</b>"
    assert fmt.line("✅", "1 < 2") == "✅ 1 &lt; 2"
    assert fmt.kv("Followers", 12) == "Followers: <b>12</b>"
    assert fmt.fold("More", ["a", "<x>"]) == "<b>More</b>\n<blockquote expandable>a\n&lt;x&gt;</blockquote>"
    assert fmt.fold("More", []) == ""
    assert fmt.money(1234.4) == "₹1,234" and fmt.money(-50) == "-₹50"
    assert fmt.num(1000) == "1,000" and fmt.num(2.5) == "2.5" and fmt.num(None) == "–"
    assert fmt.strip_tags("<b>a &amp; b</b>") == "a & b"


@pytest.mark.parametrize("raw, want", [
    ("Ultima: waiting for store keys (GUMROAD_TOKEN, LS_API_KEY) — see checklist", "Ultima: waiting for store keys (see checklist)"),
    ("Ultima: waiting for GUMROAD_TOKEN, LEMON_KEY", "Ultima: waiting for store keys (see checklist)"),
    ("Testarossa: 2 new leads, waiting for pricing_url (checklist)", "Testarossa: 2 new leads, waiting for pricing page link (see checklist)"),
    ("Miura: waiting for KIT_API_KEY (see checklist) (checklist)", "Miura: waiting for newsletter keys (see checklist)"),
    ("Carrera: media kit waiting for the Pages site (GH_GUIDES_TOKEN + guides.pages_repo)", "Carrera: media kit waiting for the Pages site"),
    ("Senna: ₹0 so far · pipeline ₹0", "Senna: ₹0 so far · pipeline ₹0"),
])
def test_plain(raw, want):
    assert fmt.plain(raw) == want


def test_split_never_cuts_tags():
    text = fmt.Html(fmt.h("Head") + "\n" + fmt.fold("Details", [f"line {i} with <x> & y" for i in range(500)]))
    parts = fmt.split(text, 1000)
    assert len(parts) > 5 and all(len(p) <= 1000 for p in parts)
    for p in parts:
        assert p.count("<blockquote") == p.count("</blockquote>")  # closed and re-opened across chunks
        assert not re.search(r"<[^>]*$", p) and not re.search(r"&[#\w]*$", p)
    assert sum(fmt.strip_tags(p).count("line ") for p in parts) == 500
    assert fmt.split("short") == ["short"]


# ---------------------------------------------------------------- send

def test_send_html_and_fallback(monkeypatch):
    calls = []

    def fake(method, data=None, files=None):
        calls.append(data)
        if data.get("parse_mode") == "HTML" and "<i>" in data["text"]:
            raise RuntimeError("Telegram sendMessage failed: Bad Request: can't parse entities: unclosed tag")
        return {"message_id": 1}

    monkeypatch.setattr(telegram, "_call", fake)
    telegram.send(fmt.Html("<b>ok</b>"))
    assert calls[-1]["parse_mode"] == "HTML"
    telegram.send(fmt.Html("<i>bad & broken"), buttons=telegram.MENU)
    assert "parse_mode" not in calls[-1] and calls[-1]["text"] == "bad & broken"
    kb = json.loads(calls[-1]["reply_markup"])
    assert kb["resize_keyboard"] and [k["text"] for k in kb["keyboard"][0]] == ["🔥 Hot leads", "📍 Where I left off"]
    telegram.send("plain <not html>")
    assert "parse_mode" not in calls[-1]
    n = len(calls)
    telegram.send(fmt.Html("\n".join(["<b>row</b> text"] * 600)), buttons=[[("A", "a:1")]])
    sent = calls[n:]
    assert len(sent) > 1 and "reply_markup" in sent[-1] and "reply_markup" not in sent[0]


def test_other_errors_are_raised(monkeypatch):
    def fake(method, data=None, files=None):
        raise RuntimeError("Telegram sendMessage failed: Forbidden: bot was blocked")

    monkeypatch.setattr(telegram, "_call", fake)
    with pytest.raises(RuntimeError):
        telegram.send(fmt.Html("<b>x</b>"))


# ---------------------------------------------------------------- texts

def test_digest_and_review_text(monkeypatch):
    items = [{"id": 7, "agent": "ultima", "title": "Launch 'Email Agent Kit' $12", "detail": "Price $12\n<b>raw</b>"},
             {"id": 8, "agent": "testarossa", "title": "Email Acme", "detail": ""},
             {"id": 9, "agent": "carrera", "title": "Pitch Make.com", "detail": "x"}]
    text = team.digest_text(items)
    assert text.startswith("<b>🗂 3 things need your OK</b>")
    assert "1 · <b>Ultima</b> — Launch 'Email Agent Kit' $12" in text and "3 · <b>Carrera</b>" in text
    one = team.digest_text(items[:1])
    assert "1 thing needs your OK" in one
    rv = team.review_text(items[0])
    assert rv.startswith("<b>Launch") and "<i>Ultima</i>" in rv
    assert "<blockquote expandable>Price $12\n&lt;b&gt;raw&lt;/b&gt;</blockquote>" in rv
    from diablo.money import ledger
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append((text, buttons)))
    monkeypatch.setattr(ledger, "pending_approvals", lambda: items)
    monkeypatch.setattr(team, "enabled", lambda: [])
    assert team.send_digest(force=True) == 3
    assert sent[-1][1][0][0] == ("✅ Approve all (3)", "dg:all")


def test_morning_text(monkeypatch):
    monkeypatch.setattr(ceo, "_local_now", lambda: datetime(2026, 11, 30, 6, 0, tzinfo=ZoneInfo("Asia/Kolkata")))
    p = {"current": 12, "target": 1000, "remaining": 988, "days_left": 30, "needed_per_day": 32.9,
         "measured": True, "actual_per_day": 4.0, "status": "behind", "level": 2}
    slots = [{"slot_time": "12:30", "format": "story", "status": "planned"},
             {"slot_time": "19:00", "format": "reel", "reel_id": 9, "status": "awaiting_approval"}]
    team_lines = ["• Ultima: waiting for store keys (GUMROAD_TOKEN) — see checklist", "• Senna: ₹0 so far"]
    checks = [{"status": "green"}, {"status": "amber"}, {"status": "setup"}, {"status": "setup"}]
    t = ceo.morning_text(p, slots, [], [], team_lines, checks, ["reel 19:00"])
    assert t.startswith("<b>☀️ Good morning · Mon 30 Nov</b>")
    assert "Followers <b>12</b> / 1,000" in t and "Behind · <b>+4</b>/day (need <b>33</b>)" in t
    assert "12:30 · Story\n19:00 · Reel #9" in t
    assert "⚠️ <b>1</b> problem" in t and "🔧 <b>2</b> accounts to connect" in t
    assert "<blockquote expandable><b>Ultima</b> · waiting for store keys (see checklist)" in t
    assert "GUMROAD" not in t and max(len(l) for l in fmt.strip_tags(t).splitlines()) < 70
    v = ceo.morning_voice(p, slots, team_lines, checks)
    assert v.startswith("Good morning. You have 12 followers") and "1 problem" in v


def test_help_and_status_are_html():
    assert isinstance(telegram.HELP, fmt.Html) and "<b>💰 Money</b>" in telegram.HELP
    st = ceo.status_text()
    assert isinstance(st, fmt.Html) and "Diablo is running" in st


# ---------------------------------------------------------------- taps and voice notes

def _poll_with(monkeypatch, *messages):
    ups = [{"update_id": i + 1, "message": {"chat": {"id": 111}, **m}} for i, m in enumerate(messages)]
    sent = []
    monkeypatch.setattr(telegram, "_call", lambda method, data=None, files=None: ups if method == "getUpdates" else {})
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append(text))
    return telegram.poll(), sent


def test_keyboard_taps_map_to_commands(monkeypatch):
    actions, _ = _poll_with(monkeypatch, {"text": "📅 Calendar"}, {"text": "✅ Approvals"}, {"text": "💰 Money"},
                            {"text": "❓ Help"}, {"text": "/start"})
    assert actions == [{"type": "calendar", "arg": ""}, {"type": "team", "cmd": "approvals", "arg": ""},
                       {"type": "team", "cmd": "money", "arg": ""}, {"type": "help", "arg": ""},
                       {"type": "start", "arg": ""}]


@pytest.mark.parametrize("heard, want", [
    ("Make a reel about AI agents for dentists.", {"type": "make", "arg": "AI agents for dentists"}),
    ("make me a video on email triage", {"type": "make", "arg": "email triage"}),
    ("What's the status?", {"type": "status", "arg": ""}),
    ("Show me the health check", {"type": "team", "cmd": "health", "arg": ""}),
    ("Pause.", {"type": "pause", "arg": ""}),
    ("blah blah", {"type": "chat", "arg": "blah blah", "spoken": True}),  # plain words go to Diablo the PA
])
def test_voice_note_to_command(monkeypatch, tmp_path, heard, want):
    monkeypatch.setattr(telegram, "DATA_DIR", tmp_path)

    def fake_download(fid, dest):
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"ogg")
        return dest

    actions, sent = None, None
    monkeypatch.setattr(telegram, "download", fake_download)
    monkeypatch.setattr(telegram, "transcribe", lambda path: heard)  # mocked Whisper
    actions, sent = _poll_with(monkeypatch, {"voice": {"file_id": "F1", "file_unique_id": "U1", "duration": 3}})
    assert actions == [want]
    assert sent[0].startswith("🎙 Heard: <i>") and not (tmp_path / "voice" / "U1.ogg").exists()


def test_voice_note_failure_is_reported(monkeypatch, tmp_path):
    monkeypatch.setattr(telegram, "download", lambda fid, dest: (_ for _ in ()).throw(RuntimeError("too big")))
    actions, sent = _poll_with(monkeypatch, {"voice": {"file_id": "F1"}})
    assert actions == [] and "couldn't make that out" in sent[0]


def test_pictures_are_looked_at_and_answered(monkeypatch):
    """13 Dec: the owner's photos were dropped without a word. An album is one action; the caption rides along."""
    from diablo import llm

    monkeypatch.setattr(telegram, "download", lambda fid, dest: (dest.parent.mkdir(parents=True, exist_ok=True),
                                                                  dest.write_bytes(b"jpg"), dest)[2])
    looks = []
    monkeypatch.setattr(llm, "_gemini", lambda prompt, *a, image=None, **k: looks.append(len(image)) or
                        "A screenshot of an Instagram error: Action is blocked.")
    actions, sent = _poll_with(monkeypatch,
                               {"photo": [{"file_id": "s"}, {"file_id": "big"}], "media_group_id": "g1", "caption": "fix this"},
                               {"photo": [{"file_id": "b2"}], "media_group_id": "g1"},
                               {"document": {"file_id": "d", "mime_type": "image/png"}})
    assert [a["type"] for a in actions] == ["chat", "chat"] and looks == [2, 1]
    assert actions[0]["arg"].startswith("fix this") and "Action is blocked" in actions[0]["arg"]
    assert "2 pictures" in sent[0]
    monkeypatch.setattr(llm, "_gemini", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("busy")))
    with dbmod.connect() as c:
        dbmod.kv_set(c, "telegram_offset", "0")  # the helper numbers updates from 1 again
    actions, _ = _poll_with(monkeypatch, {"photo": [{"file_id": "x"}]})
    assert "could not open the picture" in actions[0]["arg"]


def test_speakable():
    assert telegram.speakable("<b>☀️ Good morning</b>\n🎯 Followers <b>12</b> / 1,000") == \
        "Good morning. Followers 12 of 1,000."


# ---------------------------------------------------------------- alarm

def test_alarm_ring(monkeypatch):
    posts = []

    class R:
        def raise_for_status(self):
            pass

    monkeypatch.setattr(alarm.requests, "post", lambda url, json=None, timeout=None: posts.append((url, json)) or R())
    monkeypatch.delenv("NTFY_TOPIC", raising=False)
    assert alarm.ring("t", "m") is False and posts == []
    monkeypatch.setenv("NTFY_TOPIC", "diablo-x9k2")
    assert all(alarm.ring("🔴 Diablo", "Meta token expired") for _ in range(3))
    assert alarm.ring("again", "m") is False  # 3 a day max
    url, body = posts[0]
    assert url == "https://ntfy.sh/" and body["topic"] == "diablo-x9k2" and body["priority"] == 5
    assert body["title"] == "🔴 Diablo" and body["tags"] == ["rotating_light"] and len(posts) == 3


def test_valkyrie_rings_only_for_new_red(monkeypatch):
    from datetime import timedelta, timezone

    from diablo.agents import valkyrie as v
    rings, sent = [], []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append(text))
    monkeypatch.setattr(alarm, "ring", lambda title, msg, **k: rings.append(title) or True)
    now = datetime(2026, 11, 30, 3, 0, tzinfo=timezone.utc)
    checks = [v._chk("Meta token", "red", "expired", "Run setup"), v._chk("A", "amber", "slow")]
    monkeypatch.setattr(v, "run_checks", lambda now=None: [dict(c) for c in checks])
    v.tick(now)
    assert rings == ["Diablo: 1 red alert"]
    assert "🔴 <b>Meta token</b>\nexpired\nFix: Run setup" in sent[0] and "Valkyrie · 2 problems" in sent[0]
    v.tick(now + timedelta(hours=2))
    assert len(rings) == 1  # not new: no second ring


def test_thirty_minute_check_leaves_brand_new_messages_to_the_tap_run(monkeypatch):
    import time as _t

    from diablo import relay, telegram
    monkeypatch.setenv("GITHUB_WORKFLOW", "Diablo hourly")
    monkeypatch.delenv("TAP_UPDATE", raising=False)
    monkeypatch.setattr(relay, "url", lambda: "https://relay")
    now = int(_t.time())
    monkeypatch.setattr(relay, "fetch", lambda off: [
        {"update_id": 5, "message": {"date": now - 3600, "text": "old"}},
        {"update_id": 6, "message": {"date": now - 10, "text": "new"}}])
    assert [u["update_id"] for u in telegram._pending_updates(0, 0)] == [5]
    monkeypatch.setenv("GITHUB_WORKFLOW", "Diablo tap")
    assert [u["update_id"] for u in telegram._pending_updates(0, 0)] == [5, 6]
