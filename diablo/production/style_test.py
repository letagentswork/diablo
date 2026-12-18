"""A style test: re-render a real reel in a new look and send it to the owner as a PREVIEW (never the posting
approval). His "Use this style" tap only switches kv reel_style; reels after that are made in the new look.

Series looks (`style-test repo`): a fresh sample reel of that series is written (status style_test, never posted)
and rendered in the series' new look; the tap sets kv style:<series> for that series only."""
from __future__ import annotations

import json
import logging

from .. import telegram
from ..config import ROOT
from ..db import connect, kv_set
from . import motion, voice

log = logging.getLogger("diablo.style_test")
NAMES = {"pipeline": "Pipeline (agent nodes on a dark canvas, camera glides node to node)",
         "explainer": "Explainer (the current light/dark cards)",
         "info": "Info (words type in at the top, blue selection boxes, one clean card, dark/light flips)",
         "showcase": "Showcase (our demo site scrolling inside a monitor frame, callouts on what was built)",
         "map": "Company Map (the business as a map of departments, the camera dives into one and its agents)",
         "glow": "Glow (black space, glowing white visuals, one orange accent, big headline per scene, chapter bar)"}
SERIES_LOOK = {"repo": "info", "built": "showcase", "company_map": "map"}  # the look built for each series


def _reel(reel_id: int | None) -> dict | None:
    with connect() as db:
        q = ("SELECT * FROM reels WHERE id=?", (reel_id,)) if reel_id else (
            "SELECT * FROM reels WHERE script_json IS NOT NULL AND status != 'posted' ORDER BY id DESC LIMIT 1", ())
        row = db.execute(*q).fetchone()
    return dict(row) if row else None


def sample(sid: str) -> dict | None:
    """A throwaway reel of one series, scripted like the real thing (status style_test: nothing picks it up)."""
    from .. import series

    extra = series.prepare(sid, None, record=False)  # a test never uses up a real repo or sample
    if not extra:
        return None
    plan = {"preferred_hook_type": "", "topic": series.SERIES[sid]["name"], **extra}
    with connect() as db:
        rid = db.execute("INSERT INTO reels (keyword, status, plan_json) VALUES (?, 'style_test', ?)",
                         ("REPO" if sid == "repo" else "GUIDE", json.dumps(plan))).lastrowid
    series.write_script(rid, plan)
    with connect() as db:
        db.execute("UPDATE reels SET status='style_test' WHERE id=?", (rid,))
    return _reel(rid)


def run(arg: str = "", style: str | None = None, gemini_voice: str = "gemini:Charon") -> str:
    from .. import series

    words = arg.split()
    sid = next((w for w in words if w in series.SERIES), None)
    rid = next((int(w) for w in words if w.isdigit()), None)
    beat = "beat" in words  # preview-only test beat when the music library is empty
    reel = _reel(rid) if rid or not sid else sample(sid)
    if not reel:
        return "No scripted reel to test the style on."
    sid = sid or series.of_reel(reel)
    style = style or next((w for w in words if w in motion.STYLES), None) or SERIES_LOOK.get(sid or "", "pipeline")
    script = {**json.loads(reel["script_json"]), **series.render_extras(reel)}
    work = ROOT / "renders" / f"style-test-{reel['id']:04d}"
    work.mkdir(parents=True, exist_ok=True)
    v = voice.voice_scenes(script["scenes"], work, voice=gemini_voice)
    from . import music

    bed = music.plan_for(v, reel["id"], demo=beat)  # the same music + beat sync a real reel gets
    script["music_beats"] = (bed or {}).get("beats") or []
    video, _cover, props = motion.render(script, v, reel["keyword"] or "", work, f"st{reel['id']:04d}", "dark", style=style)
    from .. import media

    media.put(video)  # so the render can be downloaded and checked later
    used = v.get("voice", gemini_voice)
    look = _qc(video, v, script, work)
    yt = None
    try:
        yt = music.with_bed(video, reel["id"], bed=bed) if bed else None
    except Exception as e:  # noqa: BLE001 - the preview still goes out, without music
        log.warning("Preview music failed: %s", e)
    tune = (f"🎵 Music: {bed['title']} ({bed['bpm']:.0f} BPM, cuts on the beat). Posted reels: YouTube copy only; "
            "Instagram gets the sound effects." if yt and bed else
            "🎵 No music in this preview (no tracks in the library yet; add the word beat to hear a test beat).")
    telegram.send_video(str(yt or video), caption(reel, script, style, used, sid) + "\n" + look + "\n" + tune,
                        buttons=buttons(style, sid))
    log.info("Style test sent: reel %s, style %s, %.1fs, voice %s", reel["id"], style, v["total"], used)
    return f"Sent the {style} test of reel {reel['id']} ({v['total']:.0f}s, {used}). {look}\n{tune}"


def _qc(video, v: dict, script: dict, work) -> str:
    """Huracan's picture check on the preview, the same frames and rules as a real reel. Never blocks the preview."""
    from .. import qc

    try:
        frames = qc.grab_frames(video, qc.reel_times(v), work / "qc")
        if not frames:
            return "🔍 QC: no frames to check (no ffmpeg)."
        issues = qc.review_images(frames, qc.reel_expect(script["scenes"]), "reel", "Instagram Reels, phone",
                                  "on_screen_text", "on-screen text up to 5 words")
    except Exception as e:  # noqa: BLE001 - the preview still goes out
        return f"🔍 QC: could not check ({type(e).__name__})."
    return "🔍 QC: passed." if not issues else "🔍 QC sees:\n" + qc.summary(issues)


def buttons(style: str, sid: str | None) -> list:
    """A series test only ever changes that series' look; a plain test changes the look of all new reels."""
    if sid:
        return [[("✅ Use this style", f"style:{style}:{sid}"), ("Keep the current look", f"style:keep:{sid}")]]
    return [[("✅ Use this style", f"style:{style}"), ("Keep the current look", "style:keep")]]


def caption(reel: dict, script: dict, style: str, used: str, sid: str | None) -> str:
    from .. import series

    who = f"{series.SERIES[sid]['name']} reels only" if sid else "all new reels"
    return (f"🎬 Test reel in a new style: {NAMES.get(style, style)}\n"
            f"Reel #{reel['id']}: {script.get('title', '')}\n"
            f"Voice: {used.replace('gemini:', 'Gemini ')}, emotion directed per line.\n"
            f"Only a preview, nothing gets posted. ✅ applies this look to {who}.")


def pick(arg: str) -> str:
    from .. import series

    style, _, sid = arg.partition(":")
    if sid in series.SERIES:
        name = series.SERIES[sid]["name"]
        if style == "keep":
            return f"👍 OK, {name} keeps its current look."
        if style not in motion.STYLES:
            return "I don't know that style."
        with connect() as db:
            kv_set(db, f"style:{sid}", style)
        return f"✅ Done. {name} reels will be made in the {NAMES.get(style, style).split(' (')[0]} style."
    if style == "keep":
        return "👍 OK, reels keep their current look."
    if style not in motion.STYLES:
        return "I don't know that style."
    with connect() as db:
        kv_set(db, "reel_style", style)
    return f"✅ Done. New reels will be made in the {NAMES.get(style, style).split(' (')[0]} style."
