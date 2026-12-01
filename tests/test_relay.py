"""Instant taps: updates from the relay and the tap workflow are merged, deduplicated and ordered."""
import json

from diablo import db as dbmod
from diablo import relay, telegram


def test_relay_updates_merge(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    with dbmod.connect() as c:
        dbmod.kv_set(c, "tg_relay_url", "https://diablo-tg.x.workers.dev")
        dbmod.kv_set(c, "telegram_offset", "10")
    cb = lambda uid, data: {"update_id": uid, "callback_query": {"id": "q", "from": {"id": 42}, "data": data}}
    monkeypatch.setattr(relay, "fetch", lambda after: [cb(12, "approve:8"), cb(9, "approve:1"), cb(11, "dg:all")])
    monkeypatch.setenv("TAP_UPDATE", json.dumps(cb(12, "approve:8")))
    monkeypatch.setattr(telegram, "_call", lambda *a, **k: (_ for _ in ()).throw(AssertionError("no getUpdates with relay")) if a[0] == "getUpdates" else {})
    acts = telegram.poll()
    assert [a["type"] for a in acts] == ["dg", "approve"] and acts[1]["reel_id"] == 8
    with dbmod.connect() as c:
        assert dbmod.kv_get(c, "telegram_offset") == "13"


def test_secret_is_stable(monkeypatch):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    assert relay.secret() == relay.secret() and len(relay.secret()) == 48


def test_ensure_finishes_pending_setup(monkeypatch, tmp_path):
    from diablo import db, relay
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    with db.connect() as conn:
        db.kv_set(conn, "tg_relay_pending", "https://diablo-tg.x.workers.dev")
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:abc")
    monkeypatch.setattr(relay, "_host_live", lambda base: True)

    class R:
        content = b"1"
        def json(self): return {"ok": True}
    monkeypatch.setattr(relay.requests, "post", lambda *a, **k: R())
    assert relay.ensure() is True
    assert relay.url() == "https://diablo-tg.x.workers.dev"
    assert relay.ensure() is False  # already on: nothing to do


def test_ensure_waits_when_address_not_live(monkeypatch, tmp_path):
    from diablo import db, relay
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    with db.connect() as conn:
        db.kv_set(conn, "tg_relay_pending", "https://diablo-tg.x.workers.dev")
    monkeypatch.setattr(relay, "_host_live", lambda base: False)
    assert relay.ensure() is False
    assert not relay.url()


def test_settings_url_used_when_nothing_saved(monkeypatch, tmp_path):
    from diablo import db
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setattr(relay, "_settings_url", lambda: "https://diablo-tg.x.workers.dev")
    assert relay.url() == "https://diablo-tg.x.workers.dev"
    with db.connect() as conn:
        db.kv_set(conn, "tg_relay_url", "off")
    assert relay.url() is None
