"""Offline tests for diablo.growth.community (Telegram channel, Discord webhook, Kit newsletter). HTTP mocked."""
import json

import pytest

from diablo import db as dbmod
from diablo.growth import community, miura
from diablo.money import ledger

HOOK = "https://discord.com/api/webhooks/1/abc"


class Resp:
    def __init__(self, status=200, body=None):
        self.status_code, self._body, self.text, self.content = status, body if body is not None else {}, "", b"x"

    def json(self):
        return self._body


@pytest.fixture
def net(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    cfg = {"community_url": "https://t.me/agentlab_letagentswork", "discord_invite": "https://discord.gg/AbC123"}
    monkeypatch.setattr(miura, "_cfg", lambda: cfg)
    secrets = {"COMMUNITY_CHAT_ID": "-100", "TELEGRAM_BOT_TOKEN": "b", "DISCORD_WEBHOOK_URL": HOOK, "KIT_API_KEY": "k"}
    monkeypatch.setattr(miura, "env", lambda name, required=True: secrets.get(name))
    calls = []

    def post(url, data=None, json=None, params=None, files=None, timeout=None):
        calls.append({"url": url, "data": data, "json": json, "params": params, "files": files})
        if "discord" in url:
            return Resp(200, {"id": "999"})
        if "getChatMemberCount" in url:
            return Resp(200, {"ok": True, "result": 12})
        return Resp(200, {"ok": True, "result": {"message_id": 5}})

    monkeypatch.setattr(community.requests, "post", post)
    monkeypatch.setattr(community.requests, "get", lambda url, params=None, timeout=None: calls.append(
        {"url": url, "params": params}) or Resp(200, {"approximate_member_count": 30}))
    monkeypatch.setattr(community.requests, "request", lambda *a, **k: Resp(200, {"pagination": {"total_count": 40}}))
    return {"calls": calls, "secrets": secrets, "cfg": cfg}


def test_broadcast_reaches_telegram_and_discord(net):
    out = community.broadcast("Hello builders", buttons=[("Guide", "https://g.example/1")])
    assert out == {"telegram": "5", "discord": "999"}
    tg, dc = net["calls"]
    assert tg["url"].endswith("/sendMessage") and tg["data"]["chat_id"] == "-100"
    assert json.loads(tg["data"]["reply_markup"])["inline_keyboard"][0][0]["url"] == "https://g.example/1"
    assert dc["url"] == HOOK and dc["params"] == {"wait": "true"} and "<https://g.example/1>" in dc["json"]["content"]
    assert dc["json"]["allowed_mentions"] == {"parse": []}


def test_images(net, tmp_path):
    img = tmp_path / "card.png"
    img.write_bytes(b"png")
    community.broadcast("Pic", image=str(img))
    tg, dc = net["calls"]
    assert tg["url"].endswith("/sendPhoto") and tg["data"]["caption"] == "Pic" and "photo" in tg["files"]
    assert "files[0]" in dc["files"] and json.loads(dc["data"]["payload_json"])["attachments"][0]["filename"] == "card.png"
    net["calls"].clear()
    community.broadcast("Pic", image="https://img.example/a.png")
    assert net["calls"][1]["json"]["embeds"][0]["image"]["url"] == "https://img.example/a.png"


def test_sizes_links_and_unconfigured_skip(net, monkeypatch):
    assert community.sizes() == {"telegram": 12, "discord": 30, "newsletter": 40}
    inv = net["calls"][-1]
    assert inv["url"].endswith("/invites/AbC123") and inv["params"] == {"with_counts": "true"}
    assert community.links()["discord"] == "https://discord.gg/AbC123"
    net["secrets"].pop("DISCORD_WEBHOOK_URL")
    net["calls"].clear()
    assert community.broadcast("x") == {"telegram": "5"}  # discord silently skipped
    h = {x["check"]: x for x in community.health()}
    assert h["Miura: Discord"]["status"] == "amber" and h["Miura: Discord"]["detail"] == "not connected"
    assert h["Miura: Agent Lab (Telegram)"]["status"] == "green"
    for k in ("COMMUNITY_CHAT_ID", "TELEGRAM_BOT_TOKEN"):
        net["secrets"].pop(k)
    assert community.publish("reel", "x", ref="1") == "skipped" and not any(h["status"] == "red" for h in community.health())


def test_one_channel_failing_does_not_stop_others(net, monkeypatch):
    def post(url, **k):
        if "discord" in url:
            return Resp(500, {})
        return Resp(200, {"ok": True, "result": {"message_id": 7}})

    monkeypatch.setattr(community.requests, "post", post)
    out = community.broadcast("x")
    assert out["telegram"] == "7" and out["discord"].startswith("error")


def test_new_kind_needs_one_approval_then_auto(net):
    assert community.publish("reel", "New reel", ref="1") == "posted"  # our own reel: no approval
    assert community.publish("reel", "New reel", ref="1") == "duplicate"
    assert community.publish("tool", "Tool of the week: n8n", ref="W1") == "queued"
    assert community.publish("tool", "Tool again", ref="W2") == "held"  # only one waits at a time
    [ap] = ledger.pending_approvals()
    assert ap["action"] == "community.post" and "Tool of the week" in ap["title"]
    n = len(net["calls"])
    assert ledger.decide(ap["id"], True) == "done"
    assert len(net["calls"]) == n + 2  # posted to Telegram + Discord on approve
    assert community.publish("tool", "Tool: Make", ref="W3") == "posted"  # auto from now on
    assert not ledger.pending_approvals()
    kinds = [(r["kind"], r["status"]) for r in community.recent()]
    assert ("tool", "posted") in kinds and ("reel", "posted") in kinds


def test_newsletter_channel_stashes_item(net):
    assert community.NewsletterChannel().post("Sponsor tip", buttons=[("Go", "https://x.example")]) == "next issue"
    assert miura.newsletter_extras()[0]["title"] == "Sponsor tip"
