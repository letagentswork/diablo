"""Study reference reels: download them, pull frames into contact sheets, transcribe the voice.

Output goes to refs/<shortcode>/ (sheet-N.jpg, frames, transcript.txt, info.json) so the style can be reviewed.
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
from pathlib import Path

import requests

from .. import meta
from ..config import ROOT

log = logging.getLogger("diablo.refs")
OUT = ROOT / "refs"


def _find(username: str, shortcode: str) -> dict | None:
    ig = meta.env("IG_USER_ID")
    after = None
    for _ in range(4):
        page = f".after({after})" if after else ""
        f = (f"business_discovery.username({username}){{media{page}.limit(50)"
             "{permalink,media_url,thumbnail_url,caption,timestamp,media_type}}")
        data = meta.get(ig, {"fields": f}).get("business_discovery", {}).get("media", {})
        for m in data.get("data", []):
            if shortcode in (m.get("permalink") or ""):
                return m
        after = data.get("paging", {}).get("cursors", {}).get("after")
        if not after:
            break
    return None


def study(url: str, username: str) -> dict:
    shortcode = re.search(r"/(?:reel|p)/([^/?]+)", url).group(1)
    out = OUT / shortcode
    out.mkdir(parents=True, exist_ok=True)
    m = _find(username, shortcode)
    if not m or not m.get("media_url"):
        info = {"url": url, "username": username, "error": "not found or no media_url (licensed audio?)", "media": m}
        (out / "info.json").write_text(json.dumps(info, indent=2))
        return info
    video = out / "video.mp4"
    video.write_bytes(requests.get(m["media_url"], timeout=120).content)
    probe = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=width,height,r_frame_rate",
                            "-of", "json", str(video)], capture_output=True, text=True).stdout
    dur = float(json.loads(probe)["format"]["duration"])
    # 1 frame every 0.75s for the first 6s (the hook), then every 2s; tiled 4x3 per sheet.
    frames = out / "frames"
    frames.mkdir(exist_ok=True)
    times = [round(i * 0.75, 2) for i in range(9)] + [6 + 2 * i for i in range(int((dur - 6) / 2) + 1)]
    for i, t in enumerate(t for t in times if t < dur):
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", str(t), "-i", str(video), "-frames:v", "1",
                        "-vf", "scale=360:-2", str(frames / f"f{i:03d}-{t:06.2f}s.jpg")], check=True)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-pattern_type", "glob", "-i", str(frames / "*.jpg"),
                    "-vf", "tile=4x3:padding=6:color=white", str(out / "sheet-%d.jpg")], check=True)
    transcript = ""
    try:
        from faster_whisper import WhisperModel

        from ..production.voice import load_16k

        segs, _ = WhisperModel("base", device="cpu", compute_type="int8").transcribe(load_16k(video))
        transcript = "\n".join(f"[{s.start:5.1f}-{s.end:5.1f}] {s.text.strip()}" for s in segs)
    except Exception as e:
        transcript = f"(transcription failed: {e})"
    (out / "transcript.txt").write_text(transcript)
    video.unlink()  # keep the repo small; frames + transcript are enough
    info = {"url": url, "username": username, "duration": dur, "probe": json.loads(probe),
            "caption": m.get("caption"), "frames": len(list(frames.glob("*.jpg")))}
    (out / "info.json").write_text(json.dumps(info, indent=2))
    return info


def run(spec: str) -> list[dict]:
    """spec: space-separated 'username:url' pairs."""
    return [study(url, user) for user, _, url in (p.partition(":") for p in spec.split())]
