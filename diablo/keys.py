"""Warn the owner before a GitHub key ends (29 Dec: the guides key ended and demo sites stopped without a word).
GitHub sends a key's end date with every answer (github-authentication-token-expiration). The instant-tap key lives only
in the Cloudflare Worker, which reports it with each brief (kv relay_key). LinkedIn and Meta have their own warnings
(linkedin.py, valkyrie). The key itself is never logged or sent."""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timezone

import requests

from . import db, telegram

log = logging.getLogger("diablo.keys")
WARN = (7, 3, 1)  # days before the end
KEYS = {"GH_GUIDES_TOKEN": "demo websites and guide pages", "COMPANY_GH_TOKEN": "code changes for your companies",
        "RELAY_GH_TOKEN": "instant taps"}


def look(token: str) -> dict:
    """{"ok": True|False|None (couldn't tell), "expires": iso or ""}"""
    try:
        r = requests.get("https://api.github.com/rate_limit", timeout=20,
                         headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
    except requests.RequestException:
        return {"ok": None, "expires": ""}
    ok = False if r.status_code == 401 else True if r.ok else None
    return {"ok": ok, "expires": r.headers.get("github-authentication-token-expiration", "")}


def days_left(expires: str, now: datetime) -> float | None:
    """'2026-12-30 18:20:00 UTC' or '... +0530' -> days from now."""
    for f in ("%Y-%m-%d %H:%M:%S %Z", "%Y-%m-%d %H:%M:%S %z"):
        try:
            d = datetime.strptime(expires.strip(), f)
            return ((d if d.tzinfo else d.replace(tzinfo=timezone.utc)) - now).total_seconds() / 86400
        except ValueError:
            continue
    return None


def _say(name: str, left: float | None, gone: bool) -> None:
    when = "has ended" if gone else "ends today" if left < 1 else f"ends in {int(left)} day{'s' if int(left) != 1 else ''}"
    telegram.send(f"🔑 The key for {KEYS[name]} {when} ({name}).\n"
                  "1. Tap \"Open keys\", pick that key, tap Regenerate, choose the longest time, copy it.\n"
                  f"2. Tap \"Save it\", open {name}, paste, save.\nNever send the key here in chat.",
                  buttons=[[("🔑 Open keys", "https://github.com/settings/personal-access-tokens"),
                            ("💾 Save it", "https://github.com/letagentswork/diablo/settings/secrets/actions")]])


def _redeploy_relay() -> None:
    """He may have saved a new instant-tap key: putting it in the Worker is ours to do, once a day while it's broken."""
    from . import engineer

    try:
        engineer._gh("POST", "/actions/workflows/manual.yml/dispatches", json={"ref": "main", "inputs": {"job": "relay-setup"}})
    except Exception as e:  # noqa: BLE001
        log.warning("Couldn't restart the relay setup: %s", type(e).__name__)


def tick(now: datetime | None = None) -> str:
    """Once a day (after 09:00 IST): warn at 7, 3 and 1 days, and every 2nd day once a key has ended."""
    now = now or datetime.now(timezone.utc)
    day = now.date().isoformat()
    with db.connect() as c:
        if now.hour * 60 + now.minute < 210 or db.kv_get(c, "keys:day") == day:
            return ""
        db.kv_set(c, "keys:day", day)
        relay = json.loads(db.kv_get(c, "relay_key") or "{}")
    told = []
    for name in KEYS:
        if name == "RELAY_GH_TOKEN":
            got = relay
        else:
            tok = os.environ.get(name, "").strip()
            got = look(tok) if tok else {}
        if not got or got.get("ok") is None:
            continue
        left = days_left(got.get("expires") or "", now)
        gone = got["ok"] is False or (left is not None and left <= 0)
        step = f"gone:{now.toordinal() // 2}" if gone else next(
            (f"{got['expires']}:{w}" for w in sorted(WARN) if left is not None and left <= w), "")
        if gone and name == "RELAY_GH_TOKEN":
            _redeploy_relay()
        with db.connect() as c:
            if not step or db.kv_get(c, f"keys:told:{name}") == step:
                continue
            db.kv_set(c, f"keys:told:{name}", step)
        _say(name, left, gone)
        told.append(name)
    return f"Keys: warned about {len(told)}" if told else ""
