"""Diablo sees and hears a video without Google's video model: claude-video's `watch` (vendored, MIT,
diablo/vendor/watch) picks the key frames with ffmpeg (scene changes, near-duplicates dropped) and Diablo's own
Whisper (free, local) writes down what is said; then a vision brain looks at the frames together.

Used by the reel lab when every Gemini video model is busy (before falling back to speech only), and by anything
that needs to know what is in a clip. Free: ffmpeg + Whisper on the runner, images to Gemini's free tier.
"""
from __future__ import annotations

import base64
import logging
import re
import subprocess
import sys
import tempfile
from pathlib import Path

log = logging.getLogger("diablo.watch")
VENDOR = Path(__file__).parent / "vendor" / "watch" / "watch.py"
FRAME_LINE = re.compile(r"^- `(?P<path>[^`]+\.jpg)` \(t=(?P<t>[\d:]+)")
IMAGE_MODELS = ["gemini-flash-lite-latest", "gemini-flash-latest", "gemma-4-31b-it"]


def _secs(t: str) -> float:
    s = 0.0
    for part in t.split(":"):
        s = s * 60 + float(part)
    return s


def frames(video: Path, max_frames: int = 10, out_dir: Path | None = None) -> list[tuple[float, Path]]:
    """[(seconds, frame.jpg)] in order. [] when ffmpeg/the tool isn't available."""
    out_dir = out_dir or Path(tempfile.mkdtemp(prefix="watch-"))
    cmd = [sys.executable, str(VENDOR), str(video), "--engine", "local", "--detail", "efficient",
           "--max-frames", str(max_frames), "--resolution", "512", "--no-whisper", "--out-dir", str(out_dir)]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    except (OSError, subprocess.TimeoutExpired) as e:
        log.warning("watch couldn't run: %s", e)
        return []
    out = []
    for line in (r.stdout or "").splitlines():
        m = FRAME_LINE.match(line.strip())
        if m and Path(m["path"]).is_file():
            out.append((_secs(m["t"]), Path(m["path"])))
    if not out:
        log.warning("watch found no frames (exit %s): %s", r.returncode, (r.stderr or "")[-300:])
    return out


def see(video: Path, prompt: str, system: str = "You analyse short-form video for a growth team. JSON only.",
        max_frames: int = 10) -> dict | None:
    """Look at the video's key frames (in order, with timestamps) + hear its speech, answer `prompt` as JSON."""
    from . import llm, telegram

    shots = frames(video, max_frames)
    if not shots:
        return None
    try:
        heard = telegram.transcribe(video)[:5000]
    except Exception as e:  # noqa: BLE001
        log.info("No transcript: %s", e)
        heard = ""
    images = [{"mime_type": "image/jpeg", "data": base64.b64encode(p.read_bytes()).decode()} for _, p in shots]
    when = ", ".join(f"frame {n} at {int(t // 60)}:{int(t % 60):02d}" for n, (t, _) in enumerate(shots, 1))
    full = (f"{prompt}\n\nYOU ARE SEEING {len(shots)} KEY FRAMES OF THE VIDEO, IN ORDER ({when}).\n"
            f"WHAT IS SAID IN IT (speech to text): {heard or '(no speech found)'}")
    text = llm._gemini(full, system, IMAGE_MODELS[0], 2500, True, image=images, chain=IMAGE_MODELS)
    return llm.extract_json(text)
