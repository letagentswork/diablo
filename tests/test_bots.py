"""Three chats (owner, 21 Dec): main Diablo, Studio and Sales bots, each falling back to the main chat."""
import shutil
import sqlite3

import pytest

from diablo import ceo, db as dbmod, telegram


class _R:
    def __init__(self, body, code=200):
        self.status_code, self._b, self.content = code, body, b"x"

    def json(self):
        return self._b


@pytest.fixture
def posts(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "MAIN")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setattr(telegram, "_DEAD", set())
    seen, refuse = [], set()

    def post(url, data=None, files=None, timeout=None):
        tok = url.split("/bot")[1].split("/")[0]
        seen.append((tok, url.rsplit("/", 1)[1], (data or {}).get("text", "")))
        if tok in refuse:
            return _R({"ok": False, "description": "Forbidden: bot can't initiate conversation with a user"}, 403)
        if url.endswith("/getFile"):
            return _R({"ok": tok == "STUDIO", "result": {"file_path": "x.mp4"}, "description": "Bad Request: wrong file_id"})
        return _R({"ok": True, "result": {"message_id": 1}})

    monkeypatch.setattr(telegram.requests, "post", post)
    return seen, refuse


def test_without_the_new_secrets_everything_stays_in_the_main_chat(posts):
    seen, _ = posts
    with telegram.channel("sales"):
        telegram.send("a lead", buttons=[[("Sent", "lead:sent:1")]])
    assert seen == [("MAIN", "sendMessage", "a lead")]


def test_each_chat_uses_its_own_bot(posts, monkeypatch):
    seen, _ = posts
    monkeypatch.setenv("TELEGRAM_SALES_TOKEN", "SALES")
    monkeypatch.setenv("TELEGRAM_STUDIO_TOKEN", "STUDIO")
    with telegram.channel("sales"):
        telegram.send("lead card", buttons=[[("Sent", "lead:sent:1")]])
        with telegram.channel("studio"):  # the inner one wins
            telegram.send("reel card", buttons=[[("Approve", "approve:1")]])
    telegram.send("morning", buttons=[[("ok", "x:1")]])
    telegram.send("to studio", buttons=[[("ok", "x:2")]], to="studio")
    assert [s[0] for s in seen] == ["SALES", "STUDIO", "MAIN", "STUDIO"]


def test_a_bot_he_has_not_started_hands_its_messages_to_main_and_he_is_told_once(posts, monkeypatch):
    seen, refuse = posts
    monkeypatch.setenv("TELEGRAM_SALES_TOKEN", "SALES")
    refuse.add("SALES")
    with telegram.channel("sales"):
        telegram.send("card 1", buttons=[[("a", "b:1")]])
        telegram.send("card 2", buttons=[[("a", "b:2")]])
    texts = [(t, x) for t, m, x in seen if m == "sendMessage"]
    assert texts[0] == ("SALES", "card 1") and ("MAIN", "card 1") in texts and ("MAIN", "card 2") in texts
    assert sum("press Start" in x for _, x in texts) == 1
    assert ("SALES", "card 2") not in texts  # gave up on it for the rest of the run


def test_a_file_is_fetched_through_the_bot_that_has_it(posts, monkeypatch, tmp_path):
    seen, _ = posts
    monkeypatch.setenv("TELEGRAM_STUDIO_TOKEN", "STUDIO")
    monkeypatch.setattr(telegram.requests, "get", lambda url, timeout=None: type(
        "G", (), {"content": url.encode(), "raise_for_status": lambda s: None})())
    out = telegram.download("FILE", tmp_path / "v.mp4")
    assert [s[0] for s in seen if s[1] == "getFile"] == ["MAIN", "STUDIO"]
    assert b"/file/botSTUDIO/" in out.read_bytes()


def test_poll_reads_every_bot_with_its_own_position(monkeypatch):
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setenv("TELEGRAM_SALES_TOKEN", "SALES")
    ups = {"main": [{"update_id": 900, "message": {"chat": {"id": 42}, "text": "/status"}}],
           "sales": [{"update_id": 7, "callback_query": {"id": "c", "from": {"id": 42}, "data": "lead:sent:3"}}]}
    monkeypatch.setattr(telegram, "_pending_updates", lambda offset, wait, bot="main": ups[bot])
    monkeypatch.setattr(telegram, "_call", lambda *a, **k: {})
    acts = telegram.poll()
    assert acts == [{"type": "status", "arg": ""}, {"type": "lead", "reel_id": None, "arg": "sent:3", "bot": "sales"}]
    with dbmod.connect() as c:
        assert dbmod.kv_get(c, "telegram_offset") == "901" and dbmod.kv_get(c, "telegram_offset:sales") == "8"


def test_taps_answer_in_the_chat_their_kind_belongs_to():
    assert ceo.chat_for({"type": "mail", "arg": "points x"}) == "sales"
    assert ceo.chat_for({"type": "now"}) == "sales"
    assert ceo.chat_for({"type": "approve", "reel_id": 3}) == "studio"
    assert ceo.chat_for({"type": "li", "arg": "ok:1215a"}) == "studio"
    assert ceo.chat_for({"type": "li", "arg": "sent:p1"}) == "sales"
    assert ceo.chat_for({"type": "chat", "arg": "hi", "bot": "sales"}) == "sales"
    assert ceo.chat_for({"type": "status"}) == "main"


def test_merge_keeps_every_bots_highest_position(tmp_path):
    from diablo import dbmerge

    base = tmp_path / "o.db"
    with sqlite3.connect(base) as c:
        c.execute("CREATE TABLE kv (key TEXT PRIMARY KEY, value TEXT)")
        c.execute("INSERT INTO kv VALUES ('telegram_offset:sales', '10')")
    cur, other = tmp_path / "a.db", tmp_path / "b.db"
    shutil.copy(base, cur)
    shutil.copy(base, other)
    with sqlite3.connect(cur) as c:
        c.execute("UPDATE kv SET value='15' WHERE key='telegram_offset:sales'")
    with sqlite3.connect(other) as c:
        c.execute("UPDATE kv SET value='12' WHERE key='telegram_offset:sales'")
    dbmerge.merge(str(base), str(cur), str(other))
    with sqlite3.connect(cur) as c:
        assert c.execute("SELECT value FROM kv WHERE key='telegram_offset:sales'").fetchone()[0] == "15"
