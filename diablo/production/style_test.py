"""A style test: re-render a real reel in a new look and send it to the owner as a PREVIEW (never the posting
approval). His "Use this style" tap only switches kv reel_style; reels after that are made in the new look."""
from __future__ import annotations

import json
import logging

from .. import telegram
from ..config import ROOT
from ..db import connect, kv_set
from . import motion, voice

log = logging.getLogger("diablo.style_test")
NAMES = {"pipeline": "Pipeline (agent nodes on a dark canvas, camera glides node to node)",
         "explainer": "Explainer (the current light/dark cards)"}


def _reel(reel_id: int | None) -> dict | None:
    with connect() as db:
        q = ("SELECT * FROM reels WHERE id=?", (reel_id,)) if reel_id else (
            "SELECT * FROM reels WHERE script_json IS NOT NULL AND status != 'posted' ORDER BY id DESC LIMIT 1", ())
        row = db.execute(*q).fetchone()
    return dict(row) if row else None


def run(arg: str = "", style: str = "pipeline", gemini_voice: str = "gemini:Puck") -> str:
    reel = _reel(int(arg) if arg.strip().isdigit() else None)
    if not reel:
        return "No scripted reel to test the style on."
    script = json.loads(reel["script_json"])
    work = ROOT / "renders" / f"style-test-{reel['id']:04d}"
    work.mkdir(parents=True, exist_ok=True)
    v = voice.voice_scenes(script["scenes"], work, voice=gemini_voice)
    video, _cover, props = motion.render(script, v, reel["keyword"] or "", work, f"st{reel['id']:04d}", "dark", style=style)
    from .. import media

    media.put(video)  # so the render can be downloaded and checked later
    used = v.get("voice", gemini_voice)
    caption = (f"🎬 Test reel in the new style: {NAMES.get(style, style)}\n"
               f"Reel #{reel['id']}: {script.get('title', '')}\n"
               f"Voice: {used.replace('gemini:', 'Gemini ')}, emotion directed per line. Music: none yet "
               f"(waiting for your pick of a music source).\n"
               f"This is only a preview, nothing gets posted. Tap ✅ to make new reels in this style.")
    telegram.send_video(str(video), caption, buttons=[[("✅ Use this style", f"style:{style}"),
                                                        ("Keep the old one", "style:explainer")]])
    log.info("Style test sent: reel %s, style %s, %.1fs, voice %s", reel["id"], style, v["total"], used)
    return f"Sent the {style} test of reel {reel['id']} ({v['total']:.0f}s, {used})."


def pick(style: str) -> str:
    if style not in motion.STYLES:
        return "I don't know that style."
    with connect() as db:
        kv_set(db, "reel_style", style)
    return f"✅ Done. New reels will be made in the {NAMES.get(style, style).split(' (')[0]} style."
