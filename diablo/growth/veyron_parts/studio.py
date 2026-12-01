"""Veyron's studio: voice + Remotion render of one 16:9 chapter, ffmpeg join, PIL thumbnail.

Everything heavy is here so tests can swap it out. Free and local (Kokoro TTS, Remotion, ffmpeg, Pillow).
"""
from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

from ...config import ROOT, settings

W, H = 1920, 1080
THUMB = (1280, 720)
FONTS = ROOT / "remotion" / "public" / "fonts"


def chapter_props(chapter: dict, index: int, total: int, voiced: dict, keyword: str, audio_name: str | None,
                  theme: str, intro: float, last_chapter: bool, series: str) -> dict:
    """Remotion props for the LongForm composition, built on the reel's build_props (same word/beat logic)."""
    from ...production import motion

    scenes = chapter["scenes"]
    props = motion.build_props({"scenes": scenes}, voiced, keyword, audio_name or "", theme)
    for k, beat in enumerate(props["beats"]):
        is_last = last_chapter and k == len(scenes) - 1
        beat["visual"] = motion.clean_visual(scenes[k].get("visual"), keyword, is_last)
        beat["section"] = str(chapter["title"])[:28]
        beat["counter"] = f"PART {k + 1}/{len(scenes)}"
    props.update(audio=audio_name, intro=float(intro), series=series,
                 chapter={"index": index + 1, "total": total, "title": str(chapter["title"])[:60]})
    return props


def render_chapter(chapter: dict, index: int, total: int, keyword: str, work: Path, theme: str = "light",
                   intro: float = 1.6, last_chapter: bool = False, voice_fn=None, crf: int = 23,
                   concurrency: int | None = None, entry: str = "src/longform/entry.ts",
                   series: str = "full walkthrough", bundle: Path | None = None) -> dict:
    """Voice and render ONE chapter -> {"path", "seconds", "render_s"} (render_s = wall time of the Remotion render).

    With `bundle` (from make_bundle) the ~30 s webpack step is skipped: the voice goes into the bundle's public/.
    """
    from ...production import motion, voice

    motion.ensure_deps()
    work.mkdir(parents=True, exist_ok=True)
    voiced = (voice_fn or voice.voice_scenes)(chapter["scenes"], work)
    public = (Path(bundle) / "public") if bundle else motion.REMOTION / "public"
    audio_name = f"longform-{work.name}.wav"
    if not bundle:
        motion.write_sfx(public / "sfx")
    shutil.copy(voiced["path"], public / audio_name)
    props = chapter_props(chapter, index, total, voiced, keyword, audio_name, theme, intro, last_chapter, series)
    props_path = (work / "props.json").resolve()
    props_path.write_text(json.dumps(props, ensure_ascii=False, indent=1))
    out = (work / "chapter.mp4").resolve()
    args = ["render", str(Path(bundle).resolve()) if bundle else entry, "LongForm", str(out), f"--props={props_path}", "--codec=h264", f"--crf={crf}",
            "--audio-codec=aac"]
    if concurrency:
        args.append(f"--concurrency={concurrency}")
    t0 = time.monotonic()
    try:
        motion._npx(*args, timeout=3600)
    finally:
        (public / audio_name).unlink(missing_ok=True)
    return {"path": str(out), "seconds": round(voiced["total"] + intro, 3), "render_s": round(time.monotonic() - t0, 1)}


def make_bundle(out_dir: Path, entry: str = "src/longform/entry.ts") -> Path:
    """Bundle the Remotion project once per run (fonts + SFX included); chapters render from it."""
    from ...production import motion

    motion.ensure_deps()
    motion.write_sfx(motion.REMOTION / "public" / "sfx")
    out_dir = Path(out_dir).resolve()
    shutil.rmtree(out_dir, ignore_errors=True)
    motion._npx("bundle", entry, f"--out-dir={out_dir}", timeout=600)
    return out_dir


def _ff(args: list[str], cwd: Path | None = None) -> None:
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], cwd=cwd, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-1200:]}")


def concat(paths: list[Path], out: Path) -> Path:
    """Join chapter mp4s (same codec/size) without re-encoding video; audio is re-encoded to avoid gaps."""
    out.parent.mkdir(parents=True, exist_ok=True)
    lst = out.parent / "chapters.txt"
    lst.write_text("".join(f"file '{Path(p).resolve().as_posix()}'\n" for p in paths))
    _ff(["-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
         "-movflags", "+faststart", str(out)])
    return out


def cut_vertical(src: Path, start: float, seconds: float, out: Path) -> Path:
    """A 9:16 crop of a 16:9 segment (right-half visual + captions are lost, so prefer remaking via Diablo)."""
    _ff(["-ss", f"{start:.2f}", "-t", f"{min(seconds, 59):.2f}", "-i", str(src), "-vf",
         "crop=ih*9/16:ih:iw-ih*9/16-60:0,scale=1080:1920", "-c:v", "libx264", "-preset", "veryfast", "-crf", "21",
         "-c:a", "aac", str(out)])
    return out


def probe_seconds(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def _font(name: str, size: int, variation: str | None = None):
    from PIL import ImageFont

    try:
        f = ImageFont.truetype(str(FONTS / name), size)
        if variation:
            try:  # variable fonts: weight axis (Space Grotesk 300-700, JetBrains Mono 100-800)
                f.set_variation_by_axes([700 if variation == "Bold" else 400])
            except Exception:  # noqa: BLE001 - static font
                pass
        return f
    except OSError:
        return ImageFont.truetype(str(ROOT / "assets" / "fonts" / "Anton-Regular.ttf"), size)


def _owl(draw, cx: int, cy: int, r: int, ink: str, shadow: str) -> None:
    """Orbit-ish flat owl head: white blob, ear tufts, round black glasses, amber eyes, orange beak."""
    draw.ellipse([cx - r + 12, cy - r + 12, cx + r + 12, cy + r + 12], fill=shadow)
    for sx in (-1, 1):
        draw.polygon([(cx + sx * r * 0.55, cy - r * 0.75), (cx + sx * r * 0.85, cy - r * 1.25), (cx + sx * r * 0.2, cy - r * 0.9)],
                     fill="#FFFFFF", outline=ink, width=7)
    draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill="#FFFFFF", outline=ink, width=8)
    g = int(r * 0.36)
    for sx in (-1, 1):
        ex = cx + sx * int(r * 0.4)
        draw.ellipse([ex - g, cy - g - 10, ex + g, cy + g - 10], fill="#FFB547", outline=ink, width=12)
        draw.ellipse([ex - g // 3, cy - g // 3 - 10, ex + g // 3, cy + g // 3 - 10], fill=ink)
    draw.line([cx - int(r * 0.4) + g, cy - 10, cx + int(r * 0.4) - g, cy - 10], fill=ink, width=10)
    draw.polygon([(cx - 18, cy + g - 4), (cx + 18, cy + g - 4), (cx, cy + g + 34)], fill="#FF8A3D", outline=ink, width=5)


def thumbnail(text: str, accent: str, out: Path, label: str = "FULL WALKTHROUGH", theme: str = "light") -> Path:
    """1280x720 brand thumbnail: dot-grid paper, huge bold text (one pink accent word), Orbit, mint tag."""
    from PIL import Image, ImageDraw

    dark = theme == "dark"
    paper, ink = ("#0A0A0A", "#EDEDED") if dark else ("#F6F4EE", "#0A0A0A")
    pink, mint, shadow = "#FF3D7F", "#3DFFB3", ("#3DFFB3" if dark else "#0A0A0A")
    w, h = THUMB
    img = Image.new("RGB", (w, h), paper)
    d = ImageDraw.Draw(img)
    for y in range(12, h, 32):
        for x in range(12, w, 32):
            d.ellipse([x - 2, y - 2, x + 2, y + 2], fill="#262626" if dark else "#D9D4C7")
    # accent shapes: pink ring + mint block (Orbit-ish orbit marks)
    d.ellipse([820, -120, 1380, 440], outline=pink, width=26)
    d.rectangle([0, h - 26, w, h], fill=pink)
    _owl(d, 1040, 440, 170, "#0A0A0A", shadow)

    words = (text or "Let agents work").upper().split()[:6]
    acc = (accent or words[-1]).upper()
    size = 150
    while size > 70:
        font = _font("SpaceGrotesk.ttf", size, "Bold")
        lines, cur = [], ""
        for wd in words:
            test = f"{cur} {wd}".strip()
            if d.textlength(test, font=font) > 760 and cur:
                lines.append(cur)
                cur = wd
            else:
                cur = test
        lines.append(cur)
        if len(lines) <= 3 and len(lines) * size * 1.02 < 520:
            break
        size -= 10
    y = 150 if len(lines) < 3 else 110
    for line in lines:
        x = 60
        for wd in line.split():
            col = pink if wd.strip(".,!?") == acc.strip(".,!?") else ink
            if col == pink:
                d.text((x + 6, y + 6), wd, font=font, fill=shadow)
            d.text((x, y), wd, font=font, fill=col)
            x += d.textlength(wd + " ", font=font)
        y += int(size * 1.02)
    tag = _font("JetBrainsMono.ttf", 34, "Bold")
    tw = d.textlength(label, font=tag)
    d.rectangle([60 + 8, 600 + 8, 60 + tw + 48 + 8, 662 + 8], fill=shadow)
    d.rectangle([60, 600, 60 + tw + 48, 662], fill=mint, outline="#0A0A0A", width=4)
    d.text((84, 609), label, font=tag, fill="#0A0A0A")
    img.save(out, quality=92)
    return out


def default_speed() -> float:
    """Seconds of video per render minute to assume before anything was measured."""
    return float((settings().get("veyron") or {}).get("speed_guess", 9.0))
