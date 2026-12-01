"""Assemble a 1080x1920 reel with ffmpeg: framed anime image with motion over a blurred
copy of itself, voiceover, burned-in word-by-word captions. Plus a cover image."""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

from ..config import ROOT, settings

W, H = 1080, 1920
FG, FG_Y = 1000, 420  # square frame size and its top edge


def _run(cmd: list[str], cwd: Path | None = None) -> None:
    res = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {res.stderr[-1500:]}")


def _motion(i: int, n: int) -> tuple[str, str, str]:
    """Zoom/pan expressions for zoompan. Scene 0 punches in from frame 0 (hook rule: never static)."""
    center_x, center_y = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if i == 0:
        return f"if(lt(on,12),1.30-0.22*on/12,1.08+0.04*(on-12)/{n})", center_x, center_y
    kind = i % 4
    if kind == 1:
        return f"1+0.10*on/{n}", center_x, center_y
    if kind == 2:
        return "1.10", f"(iw-iw/zoom)*on/{n}", center_y
    if kind == 3:
        return f"1.12-0.10*on/{n}", center_x, center_y
    return "1.10", center_x, f"(ih-ih/zoom)*(1-on/{n})"


def scene_clip(image: Path, seconds: float, i: int, out: Path, fps: int, border_hex: str) -> Path:
    n = max(1, round(seconds * fps))
    z, x, y = _motion(i, n)
    border = border_hex.lstrip("#")
    graph = (
        f"[0:v]scale={H}:{H},crop={W}:{H},gblur=sigma=40,eq=brightness=-0.32:saturation=0.75[bg];"
        f"[1:v]scale=2000:2000,zoompan=z='{z}':x='{x}':y='{y}':d={n}:s={FG}x{FG}:fps={fps},"
        f"pad={FG + 12}:{FG + 12}:6:6:color=0x{border}[fg];"
        f"[bg][fg]overlay={(W - FG - 12) // 2}:{FG_Y},format=yuv420p[v]"
    )
    _run([
        "ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-t", f"{seconds:.3f}", "-i", str(image), "-i", str(image),
        "-filter_complex", graph, "-map", "[v]", "-frames:v", str(n), "-r", str(fps),
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", str(out),
    ])
    return out


def assemble(frames: list[Path], durations: list[float], voice_wav: Path, ass_text: str, work: Path) -> Path:
    p = settings()["production"]
    fps = p["fps"]
    mint = settings()["brand"]["palette"]["primary"]
    durs = list(durations)
    durs[-1] += p["end_pad_seconds"]
    clips = [scene_clip(f, d, i, work / f"clip-{i:02d}.mp4", fps, mint) for i, (f, d) in enumerate(zip(frames, durs))]
    (work / "clips.txt").write_text("".join(f"file '{c.name}'\n" for c in clips))
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", "clips.txt", "-c", "copy", "video.mp4"], cwd=work)

    (work / "captions.ass").write_text(ass_text, encoding="utf-8")
    fonts = Path(os.path.relpath(ROOT / "assets" / "fonts", work)).as_posix()
    _run([
        "ffmpeg", "-y", "-loglevel", "error", "-i", "video.mp4", "-i", Path(voice_wav).name,
        "-vf", f"ass=captions.ass:fontsdir={fonts}",
        "-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", "-shortest", "reel.mp4",
    ], cwd=work)
    return work / "reel.mp4"


def cover(frame: Path, hook_text: str, out: Path) -> Path:
    """Reel cover / thumbnail: the opening frame, framed, with the hook in big mint type."""
    from PIL import Image, ImageDraw, ImageFont

    s = settings()
    pal = s["brand"]["palette"]
    img = Image.new("RGB", (W, H), pal["background"])
    art = Image.open(frame).convert("RGB").resize((FG, FG))
    ImageDraw.Draw(img).rectangle([(W - FG) // 2 - 6, 520 - 6, (W + FG) // 2 + 5, 520 + FG + 5], fill=pal["primary"])
    img.paste(art, ((W - FG) // 2, 520))
    font = ImageFont.truetype(str(ROOT / "assets" / "fonts" / "Anton-Regular.ttf"), 118)
    draw = ImageDraw.Draw(img)
    words, lines, cur = hook_text.upper().split(), [], ""
    for w in words:
        test = f"{cur} {w}".strip()
        if draw.textlength(test, font=font) > W - 140 and cur:
            lines.append(cur)
            cur = w
        else:
            cur = test
    lines.append(cur)
    y = 110
    for line in lines[:3]:
        tw = draw.textlength(line, font=font)
        draw.text(((W - tw) / 2, y), line, font=font, fill=pal["primary"], stroke_width=6, stroke_fill="#000000")
        y += 132
    handle = "@" + s["brand"]["instagram"]
    small = ImageFont.truetype(str(ROOT / "assets" / "fonts" / "Anton-Regular.ttf"), 48)
    draw.text(((W - draw.textlength(handle, font=small)) / 2, 1580), handle, font=small, fill=pal["text"])
    img.save(out, quality=92)
    return out


def require_ffmpeg() -> None:
    if not shutil.which("ffmpeg"):
        raise RuntimeError("ffmpeg is not installed. Install it (GitHub Actions: apt-get install ffmpeg).")
