"""Free "phone call" for red alerts: a loud ntfy push (open-source, free public server ntfy.sh).

Real phone calls always cost money (carriers), so Diablo rings the owner's phone through the ntfy app
instead. Priority 5 = max: long vibration bursts and a pop-over; on Android the owner can let that
channel override Do Not Disturb and give it an alarm sound. No account needed: the secret NTFY_TOPIC
(a long random name) is the only "password", so keep it unguessable. No-op until NTFY_TOPIC is set.
"""
from __future__ import annotations

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

import requests

from . import db
from .config import env, settings

log = logging.getLogger("diablo.alarm")

SERVER = "https://ntfy.sh"


def _opts() -> dict:
    try:
        return {"server": SERVER, "max_per_day": 3, **(settings().get("alarm") or {})}
    except Exception:  # noqa: BLE001
        return {"server": SERVER, "max_per_day": 3}


def enabled() -> bool:
    return bool(env("NTFY_TOPIC", required=False))


def ring(title: str, message: str, priority: int = 5, tags: list[str] | None = None) -> bool:
    """Push a loud alert to the owner's phone. Returns True if sent. At most `alarm.max_per_day` a day (IST)."""
    topic = env("NTFY_TOPIC", required=False)
    if not topic:
        return False
    o = _opts()
    key = f"alarm_count_{datetime.now(ZoneInfo('Asia/Kolkata')).date().isoformat()}"
    with db.connect() as conn:
        used = int(db.kv_get(conn, key, "0") or 0)
        if used >= int(o["max_per_day"]):
            log.info("Alarm limit reached today; not ringing for %s", title)
            return False
    # JSON publishing (POST to the server root) keeps emoji/UTF-8 safe; headers would need encoding.
    body = {"topic": topic, "title": title[:250], "message": message[:3000], "priority": int(priority),
            "tags": tags or ["rotating_light"]}
    try:
        r = requests.post(o["server"].rstrip("/") + "/", json=body, timeout=20)
        r.raise_for_status()
    except requests.RequestException as e:
        log.warning("ntfy alarm failed: %s", e)
        return False
    with db.connect() as conn:
        db.kv_set(conn, key, str(used + 1))
    return True
