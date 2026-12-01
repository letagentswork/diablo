"""Hook agent: write down how each outlier reel starts, save the best to the hook bank,
and add its topic to the content map as a proven idea."""
from __future__ import annotations

import logging
import shutil
import subprocess
import tempfile
from pathlib import Path

import requests

from .. import llm
from ..db import connect, now

log = logging.getLogger("diablo.hooks")

HOOK_TYPES = ["question", "list", "bold_claim", "contrarian", "story", "how_to", "result_first", "warning", "other"]

_whisper = None


def transcribe_opening(media_url: str, seconds: int = 8) -> str | None:
    """Download the reel and transcribe its first few seconds, free and local.

    Needs ffmpeg and the optional faster-whisper package; returns None if either is missing
    or Instagram didn't give a media_url (reels with licensed audio have none).
    """
    global _whisper
    if not media_url or not shutil.which("ffmpeg"):
        return None
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    if _whisper is None:
        _whisper = WhisperModel("base", device="cpu", compute_type="int8")
    with tempfile.TemporaryDirectory() as tmp:
        video, audio = Path(tmp) / "v.mp4", Path(tmp) / "a.wav"
        try:
            with requests.get(media_url, stream=True, timeout=60) as r:
                r.raise_for_status()
                with open(video, "wb") as f:
                    for chunk in r.iter_content(1 << 16):
                        f.write(chunk)
            subprocess.run(
                ["ffmpeg", "-y", "-loglevel", "error", "-i", str(video), "-t", str(seconds),
                 "-ac", "1", "-ar", "16000", str(audio)],
                check=True,
            )
            from ..production.voice import load_16k

            segments, _ = _whisper.transcribe(load_16k(audio), language="en")
            text = " ".join(s.text.strip() for s in segments).strip()
            return text or None
        except Exception as e:  # network, codec or model errors: fall back to the caption
            log.info("Transcription failed: %s", e)
            return None


EXTRACT_PROMPT = """You analyse viral short-form videos in the AI agents / automation niche.
For each reel below you get its opening words (spoken transcript if available, else the caption).

For each reel return:
- media_id
- hook: the exact opening line a viewer hears or reads in the first 2-3 seconds (max 25 words)
- hook_type: one of {types}
- template: the hook rewritten as a reusable pattern with [blanks], e.g. "Steal my [result] [tool] in [time]"
- topic: what the reel teaches, as a short topic title (max 10 words)
- summary: one sentence on what the viewer gets

Reels:
{reels}

Return a JSON list of objects with exactly those keys."""


def run(limit: int = 20) -> int:
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM competitor_posts WHERE is_outlier=1 AND hook_done=0 ORDER BY multiplier DESC LIMIT ?",
            (limit,),
        ).fetchall()
        if not rows:
            return 0

        items, sources = [], {}
        for row in rows:
            opening = transcribe_opening(row["media_url"])
            sources[row["media_id"]] = "transcript" if opening else "caption"
            text = opening or (row["caption"] or "")[:400]
            items.append(f"- media_id: {row['media_id']} | @{row['username']} | {row['multiplier']}x | opening: {text!r}")

        result = llm.ask_json(
            EXTRACT_PROMPT.format(types=", ".join(HOOK_TYPES), reels="\n".join(items)),
            tier="fast",
            max_tokens=4000,
        )
        by_id = {r["media_id"]: r for r in rows}
        saved = 0
        for h in result:
            row = by_id.get(str(h.get("media_id")))
            if not row or not h.get("hook"):
                continue
            hook_type = h.get("hook_type") if h.get("hook_type") in HOOK_TYPES else "other"
            db.execute(
                """INSERT INTO hooks (media_id, username, hook_text, hook_type, template, multiplier, views, source, created_at)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (row["media_id"], row["username"], h["hook"], hook_type, h.get("template"),
                 row["multiplier"], row["views"], sources[row["media_id"]], now()),
            )
            if h.get("topic"):
                db.execute(
                    """INSERT INTO content_map (topic, summary, source, source_media, score, created_at, updated_at)
                       VALUES (?,?,?,?,?,?,?)""",
                    (h["topic"], h.get("summary"), f"competitor:@{row['username']}", row["media_id"],
                     row["multiplier"] or 0, now(), now()),
                )
            saved += 1
        db.executemany(
            "UPDATE competitor_posts SET hook_done=1 WHERE media_id=?", [(r["media_id"],) for r in rows]
        )
    log.info("Saved %d hooks", saved)
    return saved
