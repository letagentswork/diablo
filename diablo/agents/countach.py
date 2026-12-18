"""Countach: the sound department (owner, 19 Dec 2026: "create a new agent who takes care of the vfx sounds and bg
music for the reels").

- Music library: the owner sends YouTube Audio Library mp3s ("Attribution not required") on Telegram; `intake`
  encrypts each onto the media release (`music.add_bytes`) and maps its beats. Tracks never go in git.
- Every reel: `music.plan_for` picks the bed BEFORE the render and lines its downbeats up with the scene cuts; the
  Glow look breathes on the beats and lands its cut sounds on them; `music.with_bed` mixes the YouTube copy (the
  music ducks under the voice). Instagram gets the sound effects only: YouTube's help doesn't cover use off YouTube.
- Sound effects: whoosh, pop, riser, hit, tick, ding, all drawn by code (`motion.write_sfx`), nothing to license.
- Weekly number: the share of new reels with a beat-matched music bed (morning line).
"""
from __future__ import annotations

import json
import logging
import shutil
import time
from datetime import datetime, timedelta, timezone

from ..db import connect, kv_get, kv_set

log = logging.getLogger("diablo.countach")
NAME = "Countach"
ROLE = "Sound: background music on the beat, sound effects, the music library"
ASK_EVERY_H = 72  # an empty library is mentioned at most every 3 days
MAX_MB = 20  # Telegram bots can't fetch bigger files
MUSIC_EXT = (".mp3", ".wav", ".m4a", ".aac", ".ogg", ".flac")


def is_music(m: dict) -> bool:
    """A music file the owner sent (not a voice note): an mp3 'audio' message or an audio file sent as a document.
    Voice notes ('voice') and spoken recordings in other formats still go to the transcriber."""
    a = m.get("audio") or {}
    if a.get("file_id") and (str(a.get("mime_type", "")) == "audio/mpeg"
                             or str(a.get("file_name", "")).lower().endswith(".mp3")):
        return True
    d = m.get("document") or {}
    return bool(d.get("file_id")) and (str(d.get("mime_type", "")).startswith("audio/")
                                       or str(d.get("file_name", "")).lower().endswith(MUSIC_EXT))


def intake(m: dict) -> str:
    """Owner's music file -> the library. Returns the Telegram reply."""
    import tempfile
    from pathlib import Path

    from .. import telegram
    from ..production import music

    f = m.get("audio") or m.get("document") or {}
    if (f.get("file_size") or 0) > MAX_MB * 1024 * 1024:
        return f"🎵 That file is over {MAX_MB} MB, which Telegram won't hand me. Send a shorter or smaller mp3."
    title = " - ".join(x for x in (f.get("performer"), f.get("title")) if x) or \
        str(f.get("file_name") or "track").rsplit(".", 1)[0]
    with tempfile.TemporaryDirectory() as tmp:
        path = telegram.download(f["file_id"], Path(tmp) / "in.bin")
        n = music.add_bytes(path.read_bytes(), title)
    if not n:
        return "🎵 I couldn't store that track (the media store refused it). Try again later."
    return (f"🎵 Added \"{title}\" to the music library ({n} track{'s' if n != 1 else ''}). I line its beats up with "
            "the scene cuts and use it on the YouTube copies. Please only send YouTube Audio Library tracks marked "
            "\"Attribution not required\".")


def _week() -> tuple[int, int]:
    """(reels made in the last 7 days with a beat-matched bed mixed in, reels made)."""
    since = (datetime.now(timezone.utc) - timedelta(days=7)).isoformat()
    with connect() as db:
        rows = db.execute("SELECT production_json FROM reels WHERE updated_at >= ? AND production_json IS NOT NULL",
                          (since,)).fetchall()
    made = synced = 0
    for (pj,) in rows:
        try:
            p = json.loads(pj or "{}")
        except ValueError:
            continue
        if p.get("engine") != "motion":
            continue
        made += 1
        mu = p.get("music") or {}
        synced += bool(mu.get("mixed") and mu.get("beats"))
    return synced, made


def tick() -> list[str]:
    """Cheap: the render path does the real work. An empty library gets one short ask every 3 days."""
    from ..production import music

    if music.tracks():
        return []
    with connect() as db:
        last = float(kv_get(db, "countach:asked") or 0)
        if time.time() - last < ASK_EVERY_H * 3600:
            return []
        kv_set(db, "countach:asked", str(time.time()))
    try:
        from .. import telegram

        telegram.send("🎵 Countach here: the music library is empty, so reels go out without music. Send me a few "
                      "YouTube Audio Library mp3s (filter \"Attribution not required\") right here in this chat and "
                      "I'll put them on the beat.")
    except Exception as e:  # noqa: BLE001
        log.info("Couldn't ask for music: %s", e)
    return ["Countach: asked the owner for music tracks"]


def morning() -> str:
    from ..production import music

    n = len(music.tracks())
    synced, made = _week()
    if not n:
        return "Countach: no music tracks yet (send YouTube Audio Library mp3s on Telegram) · sound effects on"
    return f"Countach: {n} music track{'s' if n != 1 else ''} · this week {synced}/{made} reels had music on the beat"


def health() -> list[dict]:
    from ..production import music

    n = len(music.tracks())
    return [
        {"check": "Countach: ffmpeg", "status": "green" if shutil.which("ffmpeg") else "amber",
         "detail": "mixes the music bed and reads beats", "fix": "" if shutil.which("ffmpeg") else "install ffmpeg"},
        {"check": "Countach: music library", "status": "green" if n else "amber", "detail": f"{n} tracks",
         "fix": "" if n else "Send YouTube Audio Library mp3s (attribution not required) to Diablo on Telegram"},
    ]
