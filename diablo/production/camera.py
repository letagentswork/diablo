"""Him on camera (owner, 29 Dec): once a week a 20-30 second script to say on his phone, made from the week's best topic, and
when he sends the video back with "my video" in the caption it becomes a reel: cut to 9:16, captions burned in, sound levelled,
waiting for his approval like any other.

It is his face and voice: until he approves, the video is only on Telegram (his own chat), never in the public media store."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import craft, digest, llm, telegram
from ..config import ROOT, settings
from ..db import connect, kv_get, kv_set, now, to_json
from . import captions, render, voice

log = logging.getLogger("diablo.camera")

MINE = re.compile(r"\bmy video\b", re.I)
MAX_S = 90          # longer than this is not a reel
MAX_MB = 19         # Telegram bots can fetch files up to 20 MB: the finished reel must stay under it
ID_GAP = 20         # reel numbers skipped, see intake()
WORDS = (40, 85)    # 20-30 seconds of normal speech

SCRIPT_PROMPT = """Write a 20 to 30 second script the owner of {brand} says to a phone camera.
Topic: {topic}
What we already said about it (checked facts, the ONLY source):
{source}

Rules: 4 to 6 short lines, 50 to 75 words in all, simple spoken English, one idea. The first line stops the scroll. The last line asks
one easy question to answer in the comments. Only facts from the source: no new numbers, no results, no clients, and never a story
about something the owner did or saw.
{humanizer}
Return JSON: {{"title": str (max 8 words), "lines": [str]}}"""

CAPTION_PROMPT = """Write the Instagram caption for a short talking video by {brand}. What is said in it:
"{said}"
Only use what is said. 2 to 4 short lines, no links, no promise of a guide or a DM, no new numbers.
{humanizer}
Return JSON: {{"title": str (max 8 words), "caption": str, "hashtags": [str] (4 to 6)}}"""

FRAMING = ("📱 Hold the phone upright, eyes in the top third, window light on your face.\n"
           "🎙 Quiet room, arm's length away, look at the lens. One take is fine.")


# ---------------------------------------------------------------- the weekly script

def best_topic(at: datetime) -> dict | None:
    """The reel of the last 7 days that was watched most; else the strongest idea in the content map."""
    from ..agents import analytics

    since = at - timedelta(days=7)
    week = [p for p in analytics.performance(min_hours=24) if analytics._dt(p["posted_at"]) >= since and p.get("topic")]
    with connect() as db:
        if week:
            best = max(week, key=lambda p: p["totals"]["views"])
            script = json.loads(db.execute("SELECT script_json FROM reels WHERE id=?", (best["id"],)).fetchone()[0] or "{}")
            return {"topic": best["topic"].split(". Angle:")[0], "why": f"your most watched reel this week (#{best['id']})",
                    "source": " ".join(str(s.get("narration") or "") for s in script.get("scenes") or [])}
        idea = db.execute("SELECT topic, summary FROM content_map WHERE status='idea' ORDER BY score DESC, id DESC LIMIT 1").fetchone()
    return {"topic": idea["topic"], "why": "the strongest idea on the list", "source": idea["summary"] or idea["topic"]} if idea else None


def check(out, source: str) -> list[str]:
    """The lines, or [] when they break a rule (length, a number the source doesn't have)."""
    lines = [" ".join(str(x).split()) for x in (out.get("lines") if isinstance(out, dict) else None) or [] if str(x).strip()]
    said = " ".join(lines)
    ok = 3 <= len(lines) <= 8 and WORDS[0] <= len(said.split()) <= WORDS[1] \
        and not set(re.findall(r"\d+", said)) - set(re.findall(r"\d+", source))
    return lines if ok else []


def weekly(at: datetime | None = None) -> str | None:
    """Once a week (from Monday): the script is written and one task appears in the morning message."""
    at = at or datetime.now(timezone.utc)
    week = f"{at:%G%V}"
    with connect() as db:
        if kv_get(db, "camera_week") == week:
            return None
    pick = best_topic(at)
    if not pick:
        return None
    ask = SCRIPT_PROMPT.format(brand=settings()["brand"]["name"], topic=pick["topic"], source=pick["source"] or pick["topic"],
                               humanizer=craft.HUMANIZER_RULES)
    with connect() as db:  # set before asking: a bad answer costs one call a week, not one every check
        kv_set(db, "camera_week", week)
    source = f"{pick['topic']} {pick['source']}"
    out = llm.ask_json(ask, tier="smart", max_tokens=700)
    lines = check(out, source)
    if not lines:
        out = llm.ask_json(ask, tier="smart", max_tokens=700)
        lines = check(out, source)
    if not lines:
        log.warning("No usable camera script this week")
        return None
    with connect() as db:
        kv_set(db, f"camera_script:{week}", json.dumps({"title": str(out.get("title") or pick["topic"])[:80], "topic": pick["topic"],
                                                        "why": pick["why"], "lines": lines, "at": now()}, ensure_ascii=False))
    digest.task("camera", f"Record a 25 second video of yourself: “{lines[0]}” The words are ready.", 55,
                [("Show me what to say", f"rl:say:{week}")])
    return "camera script ready"


def say(week: str) -> str:
    with connect() as db:
        s = json.loads(kv_get(db, f"camera_script:{week}") or "{}")
    if not s:
        return "I don't have that script any more."
    return (f"🎥 {s['title']}\nFrom {s['why']}. About 25 seconds.\n\n" + "\n".join(f"{n}. {x}" for n, x in enumerate(s["lines"], 1))
            + f"\n\n{FRAMING}\n\nSend me the video here with the words: my video")


# ---------------------------------------------------------------- the video he sends back

def is_mine(caption) -> bool:
    return bool(MINE.search(str(caption or "")))


def _seconds(path: Path) -> float | None:
    from ..publish import uploads

    return uploads.probe(path).get("seconds")


def finish(src: Path, out: Path, seconds: float | None) -> list[dict]:
    """src -> out: 1080x1920, 30 fps, word-by-word captions, levelled sound, small enough for Telegram. Returns the words heard."""
    words = voice.whisper_words(src, 0.0) or []
    work = out.parent
    vf = "scale=1080:1920:force_original_aspect_ratio=increase,crop=1080:1920,setsar=1,fps=30"
    if words:
        (work / "captions.ass").write_text(captions.build_ass(words, [], []), encoding="utf-8")
        fonts = Path(os.path.relpath(ROOT / "assets" / "fonts", work)).as_posix()
        vf += f",ass=captions.ass:fontsdir={fonts}"
    kbps = min(5000, int(MAX_MB * 8000 * 0.93 / max(seconds or MAX_S, 1)) - 160)
    render._run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(src.resolve()), "-map", "0:v:0", "-map", "0:a:0?", "-vf", vf,
                 "-af", "loudnorm=I=-14:TP=-1.0:LRA=11", "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
                 "-b:v", f"{kbps}k", "-maxrate", f"{kbps}k", "-bufsize", f"{kbps * 2}k", "-c:a", "aac", "-ar", "48000", "-ac", "2",
                 "-b:a", "128k", "-movflags", "+faststart", "-map_metadata", "-1", out.name], cwd=work)
    return words


def _latest_script(at: datetime) -> dict:
    with connect() as db:
        rows = [json.loads(v) for (v,) in db.execute("SELECT value FROM kv WHERE key LIKE 'camera_script:%'")]
    return max((s for s in rows if s["at"] >= (at - timedelta(days=14)).isoformat()), key=lambda s: s["at"], default={})


def _words_for(said: str, plan: dict) -> dict:
    """Title, caption and hashtags from what was said; plain fallbacks when no brain answers."""
    first = re.split(r"(?<=[.?!])\s", said)[0][:120] if said else plan.get("title") or "A quick word"
    out = {}
    if said:
        try:
            out = llm.ask_json(CAPTION_PROMPT.format(brand=settings()["brand"]["name"], said=said[:1500], humanizer=craft.HUMANIZER_RULES),
                               tier="fast", max_tokens=500)
        except Exception as e:  # noqa: BLE001
            log.warning("Caption for the camera reel failed: %s", type(e).__name__)
    out = out if isinstance(out, dict) else {}
    tags = [f"#{re.sub(r'[^0-9A-Za-z_]', '', str(t))}" for t in out.get("hashtags") or [] if re.sub(r"[^0-9A-Za-z_]", "", str(t))]
    return {"title": str(out.get("title") or plan.get("title") or first)[:80], "hook": first,
            "caption": str(out.get("caption") or first).strip()[:1500], "hashtags": tags[:6]}


def intake(file_id: str, caption: str = "") -> int | None:
    """He sent his own video: finish it and send it back for approval. Every problem is told in plain words. Reel id or None."""
    from .. import ceo

    at = datetime.now(timezone.utc)
    work = ROOT / "renders" / f"camera-{at:%Y%m%d-%H%M%S}"
    try:
        raw = telegram.download(file_id, work / "raw.mp4")
    except Exception as e:  # noqa: BLE001 - over 20 MB is by far the most common reason
        log.warning("His video could not be fetched: %s", type(e).__name__)
        telegram.send("🎥 I couldn't fetch your video. Telegram only lets me take files up to 20 MB: send it as a normal video "
                      "(not as a file), and keep it around 30 seconds.")
        return None
    seconds = _seconds(raw)
    if seconds and seconds > MAX_S:
        telegram.send(f"🎥 That video is {seconds:.0f} seconds long. Keep it under {MAX_S} seconds and send it again.")
        return None
    plan = _latest_script(at)
    with connect() as db:
        # A make run going on right now may add the next number too. The merge would then renumber one of them, and the Approve
        # button on its card would approve the other reel. So: a number no running job can reach.
        rid = db.execute("SELECT COALESCE(MAX(id), 0) + ? FROM reels", (ID_GAP,)).fetchone()[0]
        db.execute("INSERT INTO reels (id, status, plan_json, created_at, updated_at) VALUES (?,'planned',?,?,?)",
                   (rid, to_json({"topic": plan.get("topic") or "On camera", "angle": "on camera"}), now(), now()))
    out = ROOT / "renders" / f"reel-{rid:04d}" / "camera.mp4"
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        words = finish(Path(raw), out, seconds)
        said = " ".join(w["word"] for w in words)
        script = {**_words_for(said, plan), "scenes": [{"narration": said, "on_screen_text": ""}]}
        with connect() as db:
            db.execute("UPDATE reels SET status='rendered', script_json=?, video_path=?, production_json=?, updated_at=? WHERE id=?",
                       (to_json(script), str(out),
                        to_json({"engine": "camera", "theme": "dark", "duration": seconds, "visuals": [], "voice": "you"}), now(), rid))
        if not words:
            telegram.send("🎥 I couldn't hear the words, so this one has no captions. The video is coming.")
        ceo.send_for_approval(rid)
    except Exception as e:  # noqa: BLE001
        log.warning("Camera reel %d failed: %s", rid, type(e).__name__)
        with connect() as db:
            db.execute("UPDATE reels SET status='rejected', updated_at=? WHERE id=?", (now(), rid))
        telegram.send("⚠️ I couldn't turn that video into a reel. Please send it once more.")
        return None
    return rid
