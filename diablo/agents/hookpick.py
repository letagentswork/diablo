"""Three opening lines on every approval card (owner, 29 Dec): the one in the video plus two others he can tap. No tap =
nothing changes. A tap remakes only that reel (same voice, look and scenes, new first line) through the normal make run,
and it comes back for his approval; until then the old cut can't post.

One kv row per reel, hooks:<id> = {alts: [...], state: offered|picked|making|used|failed, pick, was, prev, at}."""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from .. import craft, llm, telegram
from ..config import settings
from ..db import connect, kv_get, kv_set, now, to_json
from ..production import telugu

log = logging.getLogger("diablo.hookpick")

CAN_CHANGE = ("awaiting_approval", "needs_review", "approved")

PROMPT = """You write opening lines for a faceless short video by {brand}.
Its current first line: "{hook}"
Spoken first scene: "{narration}"
The whole video says:
{script}

Write 2 other first lines for the SAME video, each a different kind of opening from the current one and from each other
(kinds: {angles}). The rest of the video stays as it is, so the line must lead straight into the second scene.
Only say what the video itself says: no new numbers, names, results or promises.

{checklist}

{humanizer}

Return JSON: [{{"angle": str, "hook": str (max 12 words), "narration": str (the spoken first line, max 20 words),
"on_screen_text": str (max 5 words)}}]"""


def _row(db, reel_id) -> dict:
    return json.loads(kv_get(db, f"hooks:{reel_id}") or "{}")


def _put(db, reel_id, row: dict) -> None:
    kv_set(db, f"hooks:{reel_id}", json.dumps(row, ensure_ascii=False))


def _said(script: dict) -> str:
    return "\n".join(str(s.get("narration") or "") for s in script.get("scenes") or [])


def usable(alt, script: dict, taken: set[str]) -> dict | None:
    """The alternative, trimmed, or None: too long, a repeat, or a number the video doesn't say."""
    if not isinstance(alt, dict):
        return None
    out = {k: " ".join(str(alt.get(k) or "").split()) for k in ("angle", "hook", "narration", "on_screen_text")}
    out["narration"] = out["narration"] or out["hook"]
    known = set(re.findall(r"\d+", f"{script.get('hook')} {_said(script)}"))
    if (not out["hook"] or out["hook"].lower() in taken or len(out["hook"].split()) > 14 or len(out["narration"].split()) > 24
            or set(re.findall(r"\d+", " ".join(out.values()))) - known):
        return None
    out["on_screen_text"] = " ".join((out["on_screen_text"] or out["hook"]).split()[:6])
    return out


def offer(reel_id: int) -> list[dict]:
    """The other first lines for this reel's card: written once per reel, [] when there are none. Never raises."""
    try:
        with connect() as db:
            row = _row(db, reel_id)
            r = db.execute("SELECT parent_id, plan_json, script_json, production_json FROM reels WHERE id=?", (reel_id,)).fetchone()
        if row:
            return row["alts"] if row["state"] == "offered" else []  # already remade once: the card stays simple
        script = json.loads((r and r["script_json"]) or "{}")
        if r["parent_id"] or telugu.is_telugu(r) or not script.get("scenes") or json.loads(r["production_json"] or "{}").get("engine") == "camera":
            return []
        got = llm.ask_json(PROMPT.format(
            brand=settings()["brand"]["name"], hook=script.get("hook"), narration=script["scenes"][0].get("narration", ""),
            script=_said(script), angles=", ".join(craft.HOOK_ANGLES), checklist=craft.HOOK_CHECKLIST,
            humanizer=craft.HUMANIZER_RULES), tier="smart", max_tokens=900)
        alts, taken = [], {str(script.get("hook") or "").strip().lower()}
        for a in got if isinstance(got, list) else []:
            ok = usable(a, script, taken)
            if ok:
                alts.append(ok)
                taken.add(ok["hook"].lower())
        alts = alts[:2]
        if alts:
            with connect() as db:
                _put(db, reel_id, {"alts": alts, "state": "offered", "at": now()})
        return alts
    except Exception as e:  # noqa: BLE001 - the card goes out without the extra lines
        log.warning("No other first lines for reel %d: %s", reel_id, type(e).__name__)
        return []


def lines(alts: list[dict]) -> list[str]:
    """For the approval card, under the current first line (HTML)."""
    from ..fmt import esc

    return ["Other first lines:", *(f"{n}. {esc(a['hook'])}" for n, a in enumerate(alts, 2))] if alts else []


def buttons(reel_id: int, alts: list[dict]) -> list[list[tuple[str, str]]]:
    return [[(f"🪝 Use line {n}", f"rl:hook:{reel_id}.{n}") for n in range(2, len(alts) + 2)]] if alts else []


def choose(value: str) -> str:
    """His tap: "<reel>.<line>"."""
    rid, _, n = value.partition(".")
    if not (rid.isdigit() and n.isdigit()):
        return "I don't know that line."
    with connect() as db:
        row = _row(db, rid)
        r = db.execute("SELECT status FROM reels WHERE id=?", (rid,)).fetchone()
        if not r or not 0 <= int(n) - 2 < len(row.get("alts") or []):
            return "I don't know that line."
        if row["state"] in ("picked", "making"):
            return f"Reel #{rid} is already being remade. It comes back here for your OK."
        if row["state"] == "used":
            return f"Reel #{rid} already has a new first line. Approve or reject the newest card."
        if r["status"] not in CAN_CHANGE:
            return f"Reel #{rid} can't be changed any more ({r['status'].replace('_', ' ')})."
        _put(db, rid, {**row, "state": "picked", "pick": int(n) - 2, "prev": r["status"], "at": now()})
        if r["status"] == "approved":  # the old cut must not go out while the new one is being made
            db.execute("UPDATE reels SET status='awaiting_approval', updated_at=? WHERE id=?", (now(), rid))
    from .. import ceo

    when = "About 10 minutes" if ceo.start_make_now() else "At my next check"
    return f"🪝 On it. Reel #{rid} gets this first line:\n“{row['alts'][int(n) - 2]['hook']}”\n{when}, then it comes back for your OK."


def _next(at: datetime) -> tuple[int, dict] | None:
    stale = (at - timedelta(hours=2)).isoformat()
    with connect() as db:
        for k, v in db.execute("SELECT key, value FROM kv WHERE key LIKE 'hooks:%' ORDER BY key"):
            row = json.loads(v)
            if row["state"] == "picked" or (row["state"] == "making" and row["at"] < stale):  # a run that died halfway
                return int(k.split(":")[1]), row
    return None


def _write_line(db, reel_id: int, hook: str, scene: dict) -> None:
    script = json.loads(db.execute("SELECT script_json FROM reels WHERE id=?", (reel_id,)).fetchone()[0])
    script["hook"] = hook
    script["scenes"][0] = {**script["scenes"][0], **scene}
    db.execute("UPDATE reels SET script_json=?, updated_at=? WHERE id=?", (to_json(script), now(), reel_id))


def remake_next(at: datetime | None = None) -> bool:
    """Remake one reel whose line he picked and send it for approval. True when there was one (made or failed)."""
    from .. import ceo
    from ..production import produce

    found = _next(at or datetime.now(timezone.utc))
    if not found:
        return False
    rid, row = found
    alt = row["alts"][row["pick"]]
    with connect() as db:
        r = db.execute("SELECT status, script_json FROM reels WHERE id=?", (rid,)).fetchone()
        if not r or r["status"] not in CAN_CHANGE:  # posted, rejected or retired meanwhile
            _put(db, rid, {**row, "state": "failed", "at": now()})
            return False
        script = json.loads(r["script_json"])
        first = script["scenes"][0]
        was = row.get("was") or {"hook": script.get("hook"), "scene": {k: first.get(k) for k in ("narration", "on_screen_text", "accent")}}
        row = {**row, "state": "making", "was": was, "at": now()}
        _put(db, rid, row)
        _write_line(db, rid, alt["hook"], {"narration": alt["narration"], "on_screen_text": alt["on_screen_text"],
                                          "accent": [max(re.findall(r"[\w'’-]+", alt["narration"]), key=len)]})
    try:
        produce.produce(rid)
    except Exception as e:  # noqa: BLE001
        log.warning("Remake of reel %d with another first line failed: %s", rid, type(e).__name__)
        with connect() as db:
            _write_line(db, rid, was["hook"], was["scene"])
            db.execute("UPDATE reels SET status=?, updated_at=? WHERE id=? AND status IN ('awaiting_approval','needs_review')",
                       (row["prev"], now(), rid))
            _put(db, rid, {**row, "state": "failed", "at": now()})
        telegram.send(f"⚠️ I couldn't remake reel #{rid} with the new first line. The first version is unchanged"
                      + (" and still approved." if row["prev"] == "approved" else "; its card above still works."))
        return True
    with connect() as db:  # he may have approved the old card meanwhile and it went out: never send it round again
        if db.execute("SELECT status FROM reels WHERE id=?", (rid,)).fetchone()[0] == "posted":
            _put(db, rid, {**row, "state": "used", "at": now()})
            return True
    try:
        ceo.send_for_approval(rid)
    except Exception as e:  # noqa: BLE001 - Telegram is down: still 'making', so a later run makes and sends it again
        log.warning("Reel %d is remade but could not be sent: %s", rid, type(e).__name__)
        return True
    with connect() as db:
        _put(db, rid, {**row, "state": "used", "at": now()})
    return True
