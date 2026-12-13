"""Shorts auto-segmenter: a long video's Whisper transcript -> scored high-retention moments -> a timestamped
cut list (JSON + CSV) for batch rendering of vertical reels. Free: local Whisper + the free brain pool.
Nothing is posted; the cut list is only a plan the render step reads."""
from __future__ import annotations

import csv
import json
import logging
from pathlib import Path

from ... import llm
from ...config import DATA_DIR

log = logging.getLogger("diablo.segmenter")
MIN_S, MAX_S, MAX_CUTS = 15.0, 60.0, 8


def transcript(video: Path) -> list[dict]:
    """[{start, end, text}] from local Whisper (segment timestamps)."""
    from faster_whisper import WhisperModel

    from ...production.voice import load_16k
    model = WhisperModel("base.en", device="cpu", compute_type="int8")
    segs, _ = model.transcribe(load_16k(video), language="en", vad_filter=True)
    return [{"start": round(s.start, 2), "end": round(s.end, 2), "text": s.text.strip()} for s in segs if s.text.strip()]


def score(segments: list[dict], max_cuts: int = MAX_CUTS) -> list[dict]:
    """Ask the brain to pick the strongest self-contained moments; returns raw picks."""
    lines = "\n".join(f"[{s['start']:.1f}-{s['end']:.1f}] {s['text']}" for s in segments)[:24000]
    data = llm.ask_json(
        f"Transcript of a long video, with seconds:\n{lines}\n\nPick up to {max_cuts} moments that would hold a "
        f"viewer in a vertical short ({MIN_S:.0f}-{MAX_S:.0f} s each): strong hook in the first line, one complete "
        "idea, a payoff. Use only start/end times that appear in the transcript. JSON: "
        '{"cuts":[{"start":0.0,"end":0.0,"score":1-10,"hook":"first line","reason":"why it retains"}]}',
        system="You are a short-form video editor. Honest scores; never invent times.", tier="fast", max_tokens=2000)
    return data.get("cuts", []) if isinstance(data, dict) else []


def clean(cuts: list[dict], duration: float | None = None, max_cuts: int = MAX_CUTS) -> list[dict]:
    """Keep valid, in-range, non-overlapping cuts of a Shorts length, best score first."""
    out: list[dict] = []
    for c in sorted((c for c in cuts if isinstance(c, dict)), key=lambda c: -float(c.get("score") or 0)):
        try:
            a, b = float(c["start"]), float(c["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if a < 0 or not MIN_S <= b - a <= MAX_S or (duration and b > duration + 1):
            continue
        if any(a < o["end"] and b > o["start"] for o in out):
            continue
        out.append({"start": round(a, 2), "end": round(b, 2), "score": float(c.get("score") or 0),
                    "hook": str(c.get("hook", ""))[:160], "reason": str(c.get("reason", ""))[:200]})
        if len(out) >= max_cuts:
            break
    return sorted(out, key=lambda c: c["start"])


def export(cuts: list[dict], name: str, out_dir: Path | None = None) -> Path:
    """Write <name>.cuts.json and .csv; returns the json path."""
    out_dir = out_dir or DATA_DIR / "cuts"
    out_dir.mkdir(parents=True, exist_ok=True)
    jp = out_dir / f"{name}.cuts.json"
    jp.write_text(json.dumps(cuts, indent=2), encoding="utf-8")
    with (out_dir / f"{name}.cuts.csv").open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["start", "end", "score", "hook", "reason"])
        w.writeheader()
        w.writerows(cuts)
    return jp


def run(video: Path, out_dir: Path | None = None, segments: list[dict] | None = None) -> list[dict]:
    segments = segments if segments is not None else transcript(video)
    if not segments:
        return []
    cuts = clean(score(segments), segments[-1]["end"])
    export(cuts, Path(video).stem, out_dir)
    return cuts
