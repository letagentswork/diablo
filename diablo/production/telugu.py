"""Telugu versions of our best reels (owner, 29 Dec). ASLEEP until ready(): it needs a Telugu font file he has said yes to.
Nothing here downloads anything.

Once a month our best reel on each platform is offered; his tap queues it, the normal make run translates the script, voices
it with Gemini (its docs list Telugu, language detected by itself) and sends it for approval as a reel of its own.
kv telugu:<reel> = {state: offered|wanted|making|made|failed, new, at}; telugu_month = the month last offered."""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import digest, llm, telegram
from ..config import ROOT
from ..db import connect, kv_get, kv_set, now, to_json

log = logging.getLogger("diablo.telugu")

FONT = ROOT / "remotion" / "public" / "fonts" / "NotoSansTelugu.ttf"  # Fonts.tsx uses it for Telugu letters only
MODELS = ["gemini-3.8-flash-tts", "gemini-3.8-flash-lite-tts"]  # the speech models Google lists for Telugu
TELUGU = re.compile(r"[\u0C00-\u0C7F]")

PROMPT = """Translate this short video script into everyday spoken Telugu, the way people in Hyderabad talk. Keep common English
tech and business words (AI, agent, WhatsApp, website, booking) in English. Say exactly what the script says: no new claims,
names or numbers. Keep every number as digits and the word {keyword} exactly as it is, in Latin letters.

{script}

Return JSON: {{"title": str (max 80 characters), "hook": str, "caption": str,
"scenes": [{{"narration": str, "on_screen_text": str (max 4 words)}}]}} with exactly {n} scenes in the same order."""


def ready() -> tuple[bool, list[str]]:
    """(can a Telugu reel be made now, what is missing in plain words)."""
    missing = []
    if not FONT.is_file():
        missing.append(f"a Telugu font file (Noto Sans Telugu, free to use) saved as {FONT.relative_to(ROOT).as_posix()}")
    if not os.environ.get("GEMINI_API_KEY"):
        missing.append("the Gemini key, for the Telugu voice")
    return not missing, missing


def is_telugu(reel) -> bool:
    return json.loads(reel["plan_json"] or "{}").get("lang") == "te"


def voice_scenes(scenes: list[dict], out_dir: Path, voice: str | None = None) -> dict:
    """Like voice.voice_scenes, in Telugu: Gemini only (our other voice and the word timing by ear only know English)."""
    import numpy as np
    import soundfile as sf

    from ..config import settings
    from .tts_gemini import speak
    from .voice import DEFAULT_STYLE, spread_words

    ok, missing = ready()
    if not ok:
        raise RuntimeError("Telugu is not set up: " + "; ".join(missing))
    voice = voice if str(voice or "").startswith("gemini:") else "gemini:Charon"
    out_dir.mkdir(parents=True, exist_ok=True)
    chunks, durations, words, t, sr = [], [], [], 0.0, 24000
    for i, s in enumerate(scenes):
        audio, sr = speak(s["narration"], s.get("delivery") or DEFAULT_STYLE, voice.split(":", 1)[1], models=MODELS,
                          mark_spent=False)  # its own models: running out here must not silence the English voice
        audio = np.concatenate([audio, np.zeros(int(sr * 0.12), dtype=audio.dtype)])
        dur = len(audio) / sr
        words += [{**w, "scene": i} for w in spread_words(s["narration"].split(), t + 0.05, t + dur - 0.12)]
        chunks.append(audio)
        durations.append(round(dur, 3))
        t += dur
    pad = np.zeros(int(sr * settings()["production"]["end_pad_seconds"]), dtype=chunks[0].dtype)
    full = out_dir / "voice.wav"
    sf.write(full, np.concatenate(chunks + [pad]), sr)
    return {"path": str(full), "durations": durations, "words": words, "total": round(t + len(pad) / sr, 3), "voice": voice}


def translate(script: dict, keyword: str) -> dict:
    """The script in Telugu, checked: same scenes, no new numbers, the comment keyword untouched. ValueError if not."""
    said = {k: script.get(k) or "" for k in ("title", "hook", "caption")}
    said["scenes"] = [{k: s.get(k) or "" for k in ("narration", "on_screen_text")} for s in script["scenes"]]
    got = llm.ask_json(PROMPT.format(keyword=keyword or "AI", n=len(said["scenes"]),
                                     script=json.dumps(said, ensure_ascii=False, indent=1)), tier="smart", max_tokens=4000)
    scenes = got.get("scenes") if isinstance(got, dict) else None
    if not isinstance(scenes, list) or len(scenes) != len(said["scenes"]) or not all(isinstance(s, dict) for s in scenes):
        raise ValueError("the translation lost some scenes")
    if not all(TELUGU.search(str(x)) for x in (got.get("hook"), *(s.get("narration") for s in scenes))):
        raise ValueError("the translation is not in Telugu")
    if set(re.findall(r"\d+", json.dumps(got, ensure_ascii=False))) - set(re.findall(r"\d+", json.dumps(said, ensure_ascii=False))):
        raise ValueError("the translation has a number the reel doesn't say")
    if keyword and any(keyword.lower() in a["narration"].lower() and keyword.lower() not in str(b["narration"]).lower()
                       for a, b in zip(said["scenes"], scenes)):
        raise ValueError("the translation lost the comment word")
    out = {**script, **{k: str(got.get(k) or said[k]) for k in ("title", "hook", "caption")}}
    out["scenes"] = [{**old, "narration": str(new["narration"]), "accent": [],
                      "on_screen_text": str(new.get("on_screen_text") or old.get("on_screen_text") or "")}
                     for old, new in zip(script["scenes"], scenes)]
    return out


# ---------------------------------------------------------------- offering and making one

def _row(db, reel_id) -> dict:
    return json.loads(kv_get(db, f"telugu:{reel_id}") or "{}")


def _put(db, reel_id, **row) -> None:
    kv_set(db, f"telugu:{reel_id}", json.dumps({**row, "at": now()}))


def offer(at: datetime | None = None) -> str | None:
    """Once a month, only when it can be made: the best reel on each platform that has no Telugu version yet."""
    from ..agents import analytics, patterns

    month = f"{at or datetime.now(timezone.utc):%Y-%m}"
    if not ready()[0]:
        return None
    with connect() as db:
        if kv_get(db, "telugu_month") == month:
            return None
        kv_set(db, "telugu_month", month)
    perf = analytics.performance(min_hours=48)
    tops = [b["top"][0] for b in (patterns.best(perf, side) for side in (0, 1)) if b]
    with connect() as db:
        new = []
        for p in {p["id"]: p for p in tops}.values():
            r = db.execute("SELECT plan_json, script_json, production_json FROM reels WHERE id=?", (p["id"],)).fetchone()
            if (not _row(db, p["id"]) and not is_telugu(r) and json.loads(r["script_json"] or "{}").get("scenes")
                    and json.loads(r["production_json"] or "{}").get("engine") != "camera"):
                _put(db, p["id"], state="offered")
                new.append(p)
    if not new:
        return None
    digest.task("telugu", "Your best reels can be made in Telugu too. It comes to you for approval first.", 20,
                [(f"Make #{p['id']} in Telugu", f"rl:telugu:{p['id']}") for p in new])
    return f"{len(new)} reels offered in Telugu"


def want(value: str) -> str:
    """His tap."""
    ok, missing = ready()
    if not ok:
        return "I can't make Telugu reels yet. I still need " + " and ".join(missing) + "."
    with connect() as db:
        row = _row(db, value)
        if not row:
            return "I don't know that reel."
        if row["state"] == "made":
            return f"That one is already made: reel #{row['new']}."
        if row["state"] == "wanted" or (row["state"] == "making" and row["at"] > (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()):
            return "I'm already on it. It comes here for your OK."
        _put(db, value, state="wanted")
    from .. import ceo

    return (f"👍 Making reel #{value} in Telugu. " + ("About 10 minutes" if ceo.start_make_now() else "At my next check")
            + ", then it comes here for your OK.")


def make_next() -> bool:
    """Make one Telugu reel he asked for and send it for approval. True when there was one (made or failed)."""
    from .. import ceo
    from . import produce

    with connect() as db:
        src = next((k.split(":")[1] for k, v in db.execute("SELECT key, value FROM kv WHERE key LIKE 'telugu:%' ORDER BY key")
                    if json.loads(v)["state"] == "wanted"), None)
        if not src:
            return False
        _put(db, src, state="making")
        r = dict(db.execute("SELECT * FROM reels WHERE id=?", (src,)).fetchone())
    rid = None
    try:
        script = translate(json.loads(r["script_json"]), r["keyword"] or "")
        plan = {"topic": json.loads(r["plan_json"] or "{}").get("topic"), "lang": "te", "telugu_of": int(src)}
        with connect() as db:
            rid = db.execute("INSERT INTO reels (topic_id, keyword, status, plan_json, script_json, factcheck_json, guide_path, created_at, "
                             "updated_at) VALUES (?,?,'scripted',?,?,?,?,?,?)",
                             (r["topic_id"], r["keyword"], to_json(plan), to_json(script), r["factcheck_json"], r["guide_path"],
                              now(), now())).lastrowid
        produce.produce(rid)
        ceo.send_for_approval(rid)
        with connect() as db:
            _put(db, src, state="made", new=rid)
    except Exception as e:  # noqa: BLE001
        log.warning("Telugu version of reel %s failed: %s", src, type(e).__name__)
        with connect() as db:
            if rid:
                db.execute("UPDATE reels SET status='rejected', updated_at=? WHERE id=?", (now(), rid))
            _put(db, src, state="failed")
        telegram.send(f"⚠️ I couldn't make reel #{src} in Telugu this time. Nothing else changed. Tap its button again to retry.")
    return True
