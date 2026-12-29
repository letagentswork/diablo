"""↩️ Undo last tap (owner's list, 29 Dec). Only taps that change a record: marking a lead, approving or skipping a reel
or an email, moving a LinkedIn post. What already left (a sent email, a posted reel, an approval that ran) can't come
back, and he is told so. kv undo:last = the rows as they were before and after the tap."""
from __future__ import annotations

import json

from . import db

LEAD = {"sent": "marked as messaged", "nowa": "no WhatsApp", "skip": "skipped", "won": "won", "lost": "not interested",
        "replied": "replied", "fu": "followed up"}
MAIL = {"ok": "email approved", "skip": "email skipped", "askno": "post: not a fit", "asklater": "post: later"}
LI = {"ok": "LinkedIn post approved", "skip": "LinkedIn post skipped", "sent": "request sent", "pskip": "person skipped"}


def _rows(a: dict) -> tuple[str, list[tuple[str, str]]]:
    """(what the tap was, the records it changes) or ('', []) for taps we don't track."""
    t, arg = a.get("type"), str(a.get("arg") or "")
    verb, _, ref = arg.partition(":")
    if t in ("approve", "reject") and a.get("reel_id"):
        return f"reel #{a['reel_id']} {'approved' if t == 'approve' else 'rejected'}", [("reels", str(a["reel_id"]))]
    if t == "lead" and verb in LEAD and ref.isdigit():
        return LEAD[verb], [("leads", ref)]
    if t == "cm" and verb in MAIL and ref:
        return MAIL[verb], [("kv", f"cm:ask:{ref}" if verb.startswith("ask") else f"cm:pr:{ref}")]
    if t == "li" and verb in LI and ref:
        return LI[verb], [("kv", f"li:prospect:{ref}" if verb in ("sent", "pskip") else f"li:post:{ref}")]
    return "", []


def _read(c, table: str, key: str):
    if table == "kv":
        return db.kv_get(c, key)
    cols = "status, updated_at" if table == "reels" else "stage, detail, updated_at"
    r = c.execute(f"SELECT {cols} FROM {table} WHERE id=?", (int(key),)).fetchone()
    return list(r) if r else None


def before(a: dict) -> dict | None:
    what, rows = _rows(a)
    if a.get("type") in ("ap", "rj", "dg", "approveall") and str(a.get("arg") or "") != "review":
        return {"what": "that approval", "no": True}
    if not rows:
        return None
    with db.connect() as c:
        got = [[t, k, _read(c, t, k)] for t, k in rows]
    return {"what": what, "rows": got} if all(x[2] is not None for x in got) else None


def after(snap: dict | None) -> None:
    if not snap:
        return
    with db.connect() as c:
        if not snap.get("no"):
            snap["rows"] = [[t, k, old, _read(c, t, k)] for t, k, old in snap["rows"]]
            if all(old == new for _, _, old, new in snap["rows"]):
                return  # the tap changed nothing (a double tap): the one before stays undoable
        db.kv_set(c, "undo:last", json.dumps({**snap, "at": db.now()}, ensure_ascii=False))


def last() -> str:
    """Put the last tap back."""
    with db.connect() as c:
        s = json.loads(db.kv_get(c, "undo:last") or "{}")
        if not s:
            return "↩️ Nothing to undo."
        if s.get("no"):
            return "↩️ I can't undo that approval: it already ran. Tell me what to change instead."
        for t, k, old, new in s["rows"]:
            now = _read(c, t, k)
            if now != new:
                return f"↩️ Too late to undo \"{s['what']}\": it has moved on since (sent, posted or answered)."
        for t, k, old, new in s["rows"]:
            if t == "kv":
                db.kv_set(c, k, old)
            elif t == "reels":
                c.execute("UPDATE reels SET status=?, updated_at=? WHERE id=?", (old[0], db.now(), int(k)))
            else:
                c.execute("UPDATE leads SET stage=?, detail=?, updated_at=? WHERE id=?", (old[0], old[1], db.now(), int(k)))
        db.kv_set(c, "undo:last", "{}")
    return f"↩️ Undone: {s['what']}. It's back where it was."
