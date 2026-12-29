"""One morning and one evening message instead of many (owner's list, 29 Dec). Any agent leaves a line here; the
messages themselves are sent from ceo.py. A lead who answered him is never queued here: that goes out at once.

    digest.note("evening", "3 emails went out", key="mail:sent")          a line for the next morning/evening message
    digest.task("asks", "Answer 2 LinkedIn posts", 70, [("Open", "cm:asknow")])   a candidate for today's top 3 tasks
Same key = the newer line replaces the older one. Lines live in the encrypted memory, never in logs."""
from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

from . import db

KEEP_H = 40  # an unsent line older than this is stale news


def note(slot: str, text: str, key: str = "") -> None:
    if slot not in ("morning", "evening"):
        raise ValueError(slot)
    at = datetime.now(timezone.utc)
    with db.connect() as c:
        db.kv_set(c, f"dig:{slot}:{key or at.strftime('%m%d%H%M%S%f')}",
                  json.dumps({"text": text.strip(), "at": at.isoformat()}, ensure_ascii=False))


def task(key: str, text: str, value: int, buttons: list[tuple[str, str]] | None = None) -> None:
    """value 0-100: how much doing it today is worth (100 = a client is waiting for him)."""
    with db.connect() as c:
        db.kv_set(c, f"dig:task:{key}", json.dumps({"key": key, "text": text.strip(), "value": int(value),
                  "buttons": [list(b) for b in buttons or []], "at": datetime.now(timezone.utc).isoformat()}, ensure_ascii=False))


def take(slot: str) -> list[dict]:
    """The queued lines ("morning", "evening") or tasks ("task", best first), and clear them."""
    old = (datetime.now(timezone.utc) - timedelta(hours=KEEP_H)).isoformat()
    with db.connect() as c:
        rows = [json.loads(v) for (v,) in c.execute("SELECT value FROM kv WHERE key LIKE ? ORDER BY key", (f"dig:{slot}:%",))]
        c.execute("DELETE FROM kv WHERE key LIKE ?", (f"dig:{slot}:%",))
    rows = [r for r in rows if r.get("at", "") >= old]
    return sorted(rows, key=lambda r: -r["value"]) if slot == "task" else sorted(rows, key=lambda r: r["at"])
