"""Community channels in one place: the Agent Lab Telegram channel, a Discord server (channel webhook) and the
Kit newsletter. Each is an adapter with configured() / post(text, image=None, buttons=None) / size().

Unconfigured channels are skipped silently (health amber "not connected"). `publish(kind, ...)` is the one way
agents post: our own reels go out at once; every NEW kind of post waits for one owner approval
("community.post"), then that kind goes out on its own. Sponsored posts are approved one by one by Carrera.
"""
from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Protocol

import requests

from .. import db
from ..money import ledger
from . import miura

log = logging.getLogger("diablo.community")

DISCORD_API = "https://discord.com/api/v10"
AUTO_KINDS = {"reel"}  # sharing an already-approved reel never needs a second tap
LABELS = {"reel": "New reel + guide", "tool": "Tool of the week (Mon)", "breakdown": "Build breakdown (Wed)",
          "offdefault": "Offdefault: the agent we'd build for your business", "teaser": "Newsletter teaser (Fri)",
          "advertise": "Brands: advertise in our community (monthly)", "sponsored": "Sponsored post"}

Buttons = list[tuple[str, str]]  # [(label, https url)]


def _env(name: str) -> str | None:
    return miura.env(name, required=False)


def ensure_tables(conn) -> None:
    miura.ensure_tables(conn)
    ledger.ensure_tables(conn)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS community_posts (
            id         INTEGER PRIMARY KEY AUTOINCREMENT,
            kind       TEXT NOT NULL,
            ref        TEXT,                -- dedup key, e.g. reel id or ISO week
            text       TEXT,
            status     TEXT,                -- posted | queued | held | failed
            channels   TEXT,                -- JSON {channel: message id or error}
            created_at TEXT,
            posted_at  TEXT,
            UNIQUE(kind, ref)
        )""")
    cols = {r[1] for r in conn.execute("PRAGMA table_info(audience_stats)")}
    for c in ("telegram_members", "discord_members"):
        if c not in cols:
            conn.execute(f"ALTER TABLE audience_stats ADD COLUMN {c} INTEGER")


# ============================================================================ adapters

class Channel(Protocol):
    name: str
    label: str

    def configured(self) -> bool: ...

    def post(self, text: str, image: str | None = None, buttons: Buttons | None = None) -> str: ...

    def size(self) -> int | None: ...


def _is_url(s: str | None) -> bool:
    return bool(s) and str(s).startswith(("http://", "https://"))


class TelegramChannel:
    """Agent Lab channel via Miura's Bot API helper (bot must be admin with "Post messages")."""

    name, label = "telegram", "Agent Lab (Telegram)"

    def configured(self) -> bool:
        return bool(_env("COMMUNITY_CHAT_ID") and _env("TELEGRAM_BOT_TOKEN"))

    def post(self, text: str, image: str | None = None, buttons: Buttons | None = None) -> str:
        chat = _env("COMMUNITY_CHAT_ID")
        markup = {"reply_markup": json.dumps({"inline_keyboard": [[{"text": l[:60], "url": u}] for l, u in buttons]})} \
            if buttons else {}
        if image:
            short = len(text) <= 1024
            data = {"chat_id": chat, **({"caption": text} if short else {}), **(markup if short else {})}
            if _is_url(image):
                msg = miura._bot("sendPhoto", {**data, "photo": image})
            else:
                with open(image, "rb") as f:
                    msg = miura._bot("sendPhoto", data, files={"photo": (Path(image).name, f)})
            if short:
                return str(msg.get("message_id") or "")
        msg = miura._bot("sendMessage", {"chat_id": chat, "text": text[:4000], **markup})
        return str(msg.get("message_id") or "")

    def size(self) -> int | None:
        return miura.community_size()


def invite_code() -> str:
    """Discord invite code from settings miura.discord_invite ("abc123" or "https://discord.gg/abc123")."""
    raw = str(miura._cfg().get("discord_invite") or "").strip().rstrip("/")
    return re.split(r"/", raw)[-1] if raw else ""


class DiscordChannel:
    """A Discord channel webhook (secret DISCORD_WEBHOOK_URL). Size from the public invite API (with_counts=true)."""

    name, label = "discord", "Discord"

    def configured(self) -> bool:
        url = _env("DISCORD_WEBHOOK_URL") or ""
        return url.startswith("https://") and "/api/webhooks/" in url

    def post(self, text: str, image: str | None = None, buttons: Buttons | None = None) -> str:
        content = text + ("\n\n" + "\n".join(f"**{l}:** <{u}>" for l, u in buttons) if buttons else "")
        body: dict = {"content": content[:2000], "username": "Agent Lab", "allowed_mentions": {"parse": []}}
        url = _env("DISCORD_WEBHOOK_URL")
        params = {"wait": "true"}
        if image and _is_url(image):
            body["embeds"] = [{"image": {"url": image}}]
            r = requests.post(url, params=params, json=body, timeout=30)
        elif image:
            body["attachments"] = [{"id": 0, "filename": Path(image).name}]
            with open(image, "rb") as f:
                r = requests.post(url, params=params, data={"payload_json": json.dumps(body)},
                                  files={"files[0]": (Path(image).name, f)}, timeout=60)
        else:
            r = requests.post(url, params=params, json=body, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"Discord webhook: HTTP {r.status_code} {r.text[:200]}")
        return str((r.json() if r.content else {}).get("id") or "")

    def size(self) -> int | None:
        code = invite_code()
        if not code:
            return None
        r = requests.get(f"{DISCORD_API}/invites/{code}", params={"with_counts": "true"}, timeout=30)
        if r.status_code >= 400:
            raise RuntimeError(f"Discord invite {code}: HTTP {r.status_code}")
        return int(r.json().get("approximate_member_count") or 0)


class NewsletterChannel:
    """The Kit list. A post here is not an email blast: it is saved as an item for the next weekly newsletter."""

    name, label = "newsletter", "Newsletter (Kit)"

    def configured(self) -> bool:
        return miura.newsletter() is not None

    def post(self, text: str, image: str | None = None, buttons: Buttons | None = None) -> str:
        res = miura.on_message({"kind": "request", "subject": "newsletter item", "sender": "community",
                                "body": text[:200], "payload": {"text": text.split("\n")[0][:200],
                                                                "url": buttons[0][1] if buttons else None}})
        return "next issue" if res else ""

    def size(self) -> int | None:
        nl = miura.newsletter()
        return nl.subscriber_count() if nl else None


CHANNELS: list[Channel] = [TelegramChannel(), DiscordChannel(), NewsletterChannel()]
CHATS = ("telegram", "discord")  # live community channels; the newsletter is opted into per post


def channels(names=None) -> list[Channel]:
    return [c for c in CHANNELS if names is None or c.name in names]


def connected(names=CHATS) -> list[Channel]:
    return [c for c in channels(names) if c.configured()]


def broadcast(text: str, image: str | None = None, buttons: Buttons | None = None, names=CHATS) -> dict[str, str]:
    """Post to every configured channel in `names`. Returns {channel: message id | "error: ..."}; skips the rest."""
    out = {}
    for c in connected(names):
        try:
            out[c.name] = c.post(text, image=image, buttons=buttons)
        except Exception as e:  # noqa: BLE001 - one channel must not stop the others
            log.warning("community post to %s failed: %s", c.name, e)
            out[c.name] = f"error: {type(e).__name__}: {str(e)[:120]}"
    return out


def sizes() -> dict[str, int | None]:
    """{telegram, discord, newsletter: count or None (not connected / failed)}."""
    out: dict[str, int | None] = {}
    for c in CHANNELS:
        out[c.name] = None
        if c.configured():
            try:
                out[c.name] = c.size()
            except Exception as e:  # noqa: BLE001
                log.warning("%s size failed: %s", c.name, e)
    return out


def links() -> dict[str, str]:
    """Public join links: {telegram, discord, newsletter} (only those that exist)."""
    out = {}
    if miura._cfg().get("community_url"):
        out["telegram"] = str(miura._cfg()["community_url"])
    if invite_code():
        out["discord"] = f"https://discord.gg/{invite_code()}"
    page = miura.publish_url()
    if page:
        out["newsletter"] = page
    return out


def join_buttons() -> Buttons:
    names = {"telegram": "Join Agent Lab", "discord": "Join our Discord", "newsletter": "Friday newsletter"}
    return [(names[k], v) for k, v in links().items()]


# ============================================================================ publishing with approval rules

def kind_approved(kind: str) -> bool:
    if kind in AUTO_KINDS:
        return True
    with db.connect() as conn:
        return db.kv_get(conn, f"community.kind_ok.{kind}") == "1"


def _record(kind: str, ref: str | None, text: str, status: str, chans: dict | None = None) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute(
            """INSERT INTO community_posts (kind, ref, text, status, channels, created_at, posted_at)
               VALUES (?,?,?,?,?,?,?) ON CONFLICT(kind, ref) DO UPDATE SET text=excluded.text,
               status=excluded.status, channels=excluded.channels, posted_at=excluded.posted_at""",
            (kind, ref, text, status, json.dumps(chans or {}), db.now(), db.now() if status == "posted" else None))


def already(kind: str, ref: str) -> bool:
    with db.connect() as conn:
        ensure_tables(conn)
        return conn.execute("SELECT 1 FROM community_posts WHERE kind=? AND ref=? AND status IN ('posted','queued')",
                            (kind, ref)).fetchone() is not None


def publish(kind: str, text: str, ref: str | None = None, image: str | None = None, buttons: Buttons | None = None,
            names=CHATS) -> str:
    """Post (or queue) one community post. Returns posted | queued | held | skipped | duplicate | failed.

    skipped = no channel connected (nothing harmful). queued = first post of a new kind, waiting for the owner.
    held = that kind's first approval is still pending (only one waits at a time)."""
    if not connected(names):
        return "skipped"
    if ref and already(kind, ref):
        return "duplicate"
    if not kind_approved(kind):
        with db.connect() as conn:
            ensure_tables(conn)
            waiting = db.kv_get(conn, f"community.kind_queued.{kind}") == "1"
            if not waiting:
                db.kv_set(conn, f"community.kind_queued.{kind}", "1")
        if waiting:
            return "held"
        ledger.queue_approval(
            "miura", "community.post", f"New community post type: {LABELS.get(kind, kind)} (approve once, then auto)",
            f"Goes to: {', '.join(c.label for c in connected(names))}\n\n{text}",
            {"kind": kind, "ref": ref, "text": text, "image": image, "buttons": buttons, "names": list(names)})
        _record(kind, ref, text, "queued")
        return "queued"
    chans = broadcast(text, image=image, buttons=buttons, names=names)
    ok = any(not str(v).startswith("error") for v in chans.values())
    _record(kind, ref, text, "posted" if ok else "failed", chans)
    return "posted" if ok else "failed"


@ledger.register_action("community.post")
def _act_post(payload: dict) -> None:
    """Owner approved the first post of a kind: post it and let this kind go out on its own from now on."""
    kind = payload["kind"]
    with db.connect() as conn:
        ensure_tables(conn)
        db.kv_set(conn, f"community.kind_ok.{kind}", "1")
        db.kv_set(conn, f"community.kind_queued.{kind}", "")
    buttons = [tuple(b) for b in payload.get("buttons") or []] or None
    names = tuple(payload.get("names") or CHATS)
    chans = broadcast(payload["text"], image=payload.get("image"), buttons=buttons, names=names)
    if chans and all(str(v).startswith("error") for v in chans.values()):
        _record(kind, payload.get("ref"), payload["text"], "failed", chans)
        raise RuntimeError(f"community post failed: {chans}")
    _record(kind, payload.get("ref"), payload["text"], "posted", chans)


def recent(limit: int = 50) -> list:
    with db.connect() as conn:
        ensure_tables(conn)
        return conn.execute("SELECT * FROM community_posts ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def health() -> list[dict]:
    fixes = {"telegram": "Add the bot as admin of Agent Lab and add GitHub secret COMMUNITY_CHAT_ID",
             "discord": "Discord: Server settings → Integrations → Webhooks → New webhook → Copy URL → "
                        "GitHub secret DISCORD_WEBHOOK_URL (see miura.md)",
             "newsletter": "Add GitHub secret KIT_API_KEY (Kit → Settings → Developer)"}
    out = []
    for c in CHANNELS:
        ok = c.configured()
        out.append({"check": f"Miura: {c.label}", "status": "green" if ok else "amber",
                    "detail": "connected" if ok else "not connected", "fix": "" if ok else fixes[c.name]})
    if _env("DISCORD_WEBHOOK_URL") and not invite_code():
        out.append({"check": "Miura: Discord member count", "status": "amber", "detail": "no invite code",
                    "fix": "Optional: put a never-expiring invite code in settings miura.discord_invite"})
    return out
