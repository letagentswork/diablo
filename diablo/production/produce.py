"""Production agent: script -> frames (checked) -> voice -> captions -> reel.mp4 + cover.jpg."""
from __future__ import annotations

import json
import logging
import shutil

from ..config import ROOT, settings
from ..db import connect, kv_get, kv_set, now, to_json
from . import captions, images, render, telugu, voice

log = logging.getLogger("diablo.produce")
RENDERS = ROOT / "renders"


def produce(reel_id: int, make_frame=None, voice_fn=None) -> dict:
    """Render one reel. make_frame / voice_fn can be swapped out in tests."""
    render.require_ffmpeg()
    with connect() as db:
        own = db.execute("SELECT 1 FROM reels WHERE id=? AND production_json LIKE '%\"engine\": \"camera\"%'", (reel_id,)).fetchone()
    if own:  # the owner on camera (camera.py): there is nothing to render again
        raise ValueError(f"Reel {reel_id} is the owner's own video; it can't be remade")
    if settings()["content"].get("style") == "motion" and make_frame is None:
        return produce_motion(reel_id, voice_fn)
    make_frame = make_frame or images.make_frame
    voice_fn = voice_fn or voice.voice_scenes

    with connect() as db:
        reel = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        if not reel or not reel["script_json"]:
            raise ValueError(f"Reel {reel_id} has no script")
        script = json.loads(reel["script_json"])
        scenes = script["scenes"]
        work = RENDERS / f"reel-{reel_id:04d}"
        work.mkdir(parents=True, exist_ok=True)

        # Hook variants reuse the parent's frames for every scene after the first.
        parent_dir = RENDERS / f"reel-{reel['parent_id']:04d}" if reel["parent_id"] else None
        base_seed = int(settings()["brand"].get("mascot", {}).get("seed", 4242)) + reel_id * 97
        frames, report = [], []
        for i, scene in enumerate(scenes):
            path = work / f"frame-{i:02d}.jpg"
            reused = parent_dir / f"frame-{i:02d}.jpg" if parent_dir else None
            if i > 0 and reused and reused.exists():
                shutil.copy(reused, path)
                report.append({"scene": i, "reused": True})
            else:
                info = make_frame(scene["visual"], base_seed + i, path)
                report.append({"scene": i, **info})
            frames.append(path)

        v = voice_fn(scenes, work)
        ass = captions.build_ass(v["words"], scenes, v["durations"], keyword=reel["keyword"] or "")
        video = render.assemble(frames, v["durations"], v["path"], ass, work)
        cover = render.cover(frames[0], scenes[0].get("on_screen_text") or script.get("hook", ""), work / "cover.jpg")

        flagged = [r for r in report if r.get("flagged")]
        status = "rendered" if not flagged else "needs_review"
        db.execute(
            "UPDATE reels SET video_path=?, production_json=?, status=CASE WHEN status='variant_planned' THEN 'variant_rendered' ELSE ? END, updated_at=? WHERE id=?",
            (str(video), to_json({"frames": report, "duration": v["total"], "cover": str(cover)}), status, now(), reel_id),
        )
    log.info("Rendered reel %d: %s (%.1fs)", reel_id, video, v["total"])
    return {"reel_id": reel_id, "video": str(video), "cover": str(cover), "seconds": v["total"],
            "flagged_frames": flagged, "status": status}


def pick_theme(db, reel) -> str:
    """Reels alternate light / dark. A hook-test variant keeps its parent's theme so only the hook differs."""
    if reel["parent_id"]:
        row = db.execute("SELECT production_json FROM reels WHERE id=?", (reel["parent_id"],)).fetchone()
        if row and row[0]:
            return json.loads(row[0]).get("theme", "light")
    if reel["production_json"]:  # re-rendering the same reel keeps its theme
        old = json.loads(reel["production_json"]).get("theme")
        if old:
            return old
    theme = "dark" if kv_get(db, "last_theme", "light") == "light" else "light"  # so far all reels were light
    kv_set(db, "last_theme", theme)
    return theme


VOICE_CYCLE = ["gemini:Charon", "gemini:Orus", "gemini:Zephyr", "gemini:Kore"]  # the owner's rotation (2 Dec)


def pick_voice(db, reel) -> str:
    """Voices rotate reel by reel like the theme (kv reel_voices overrides the list). A re-render or a hook-test
    variant keeps its voice; a list of one = always that voice."""
    for rid in (reel["id"], reel["parent_id"]):
        row = db.execute("SELECT production_json FROM reels WHERE id=?", (rid,)).fetchone() if rid else None
        old = json.loads(row[0]).get("voice") if row and row[0] else None
        if old:
            return old
    cycle = [v for v in (kv_get(db, "reel_voices") or ",".join(VOICE_CYCLE)).split(",") if v.strip()]
    i = (int(kv_get(db, "voice_turn", "-1")) + 1) % len(cycle)
    kv_set(db, "voice_turn", str(i))
    return cycle[i].strip()


def produce_motion(reel_id: int, voice_fn=None) -> dict:
    """Motion-graphics path: voice -> word timings -> Remotion render. No AI images needed."""
    from . import motion

    with connect() as db:
        reel = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        if not reel or not reel["script_json"]:
            raise ValueError(f"Reel {reel_id} has no script")
        voice_fn = voice_fn or (telugu.voice_scenes if telugu.is_telugu(reel) else voice.voice_scenes)
        script = json.loads(reel["script_json"])
        theme = pick_theme(db, reel)
        reel_voice = pick_voice(db, reel)
    work = RENDERS / f"reel-{reel_id:04d}"
    work.mkdir(parents=True, exist_ok=True)
    v = voice_fn(script["scenes"], work, voice=reel_voice)
    from .. import series as _series

    sid = _series.of_reel(reel)
    script = {**script, **_series.render_extras(reel)}  # series name above the words, the real repo for repo cards
    from . import music

    bed = music.plan_for(v, reel_id)  # Countach picks the bed before the render, so the picture moves on its beats
    script["music_beats"] = (bed or {}).get("beats") or []
    video, cover, props = motion.render(script, v, reel["keyword"] or "", work, f"{reel_id:04d}", theme,
                                        style=_series.style_for(sid))
    from .. import qc

    look = qc.review_images(qc.grab_frames(video, qc.reel_times(v), work / "qc"), qc.reel_expect(script["scenes"]),
                            "reel", "Instagram Reels, phone", "on_screen_text", "on-screen text up to 5 words")
    changed = False
    if look:
        scenes = [dict(s) for s in script["scenes"]]
        changed = qc.reel_fix(scenes, look)
        if changed:  # one redo: same voice, corrected text, rendered beside the first one (kept if this fails)
            try:
                redo = motion.render({**script, "scenes": scenes}, v, reel["keyword"] or "", work, f"{reel_id:04d}-qc",
                                     theme, style=_series.style_for(sid))
            except Exception as e:  # noqa: BLE001 - never lose a finished reel to its QC redo
                log.warning("QC re-render of reel %d failed (%s); keeping the first render", reel_id, type(e).__name__)
                redo, changed = None, False
        if changed:
            video, cover, props = redo
            script = {**script, "scenes": scenes}
            look = qc.review_images(qc.grab_frames(video, qc.reel_times(v), work / "qc2"), qc.reel_expect(scenes),
                                    "reel", "Instagram Reels, phone", "on_screen_text", "on-screen text up to 5 words")
            with connect() as db:  # keep the corrected on-screen text (the series extras are added at render only)
                saved = json.loads(db.execute("SELECT script_json FROM reels WHERE id=?", (reel_id,)).fetchone()[0])
                for a, b_ in zip(saved.get("scenes") or [], scenes):
                    a["on_screen_text"] = b_.get("on_screen_text")
                db.execute("UPDATE reels SET script_json=? WHERE id=?", (to_json(saved), reel_id))
    qc._stat("reel", "flagged" if look else ("redone" if changed else "passed"))
    visuals = [b["visual"]["type"] for b in props["beats"]]
    try:
        yt = music.with_bed(video, reel_id, bed=bed)  # YouTube copy with an Audio Library track (Instagram: no music)
    except Exception as e:  # noqa: BLE001 - the music bed is optional: a good render still posts, without music
        log.warning("Music bed for reel %d failed (%s); the YouTube copy goes out without music", reel_id, e)
        yt = None
        try:
            from .. import telegram

            telegram.send(f"🎵 Reel #{reel_id}: the music bed failed ({str(e)[:120]}); its YouTube copy goes out without music.")
        except Exception as te:  # noqa: BLE001 - the notice must not cost the reel
            log.warning("Couldn't tell the owner about the music bed: %s", te)
    with connect() as db:
        db.execute(
            "UPDATE reels SET video_path=?, production_json=?, status=CASE WHEN status='variant_planned' THEN 'variant_rendered' WHEN status IN ('needs_review','awaiting_approval','approved','posted') THEN status ELSE 'rendered' END, updated_at=? WHERE id=?",
            (str(video), to_json({"engine": "motion", "theme": theme, "voice": reel_voice, "voice_used": v.get("voice", reel_voice), "visuals": visuals, "duration": v["total"], "cover": str(cover), "frames": [], "yt_video": str(yt) if yt else None, "qc": look, "music": music.summary(bed, yt)}), now(), reel_id),
        )
    log.info("Rendered reel %d (motion, %s): %s (%.1fs) visuals=%s", reel_id, theme, video, v["total"], visuals)
    from .. import media

    media.put(video)  # so a later run (fresh server) can post it
    if yt:
        media.put(yt)
    return {"reel_id": reel_id, "video": str(video), "cover": str(cover), "seconds": v["total"], "flagged_frames": [], "status": "rendered"}
