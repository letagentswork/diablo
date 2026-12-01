"""Frames: Cloudflare Workers AI FLUX.1 [schnell] (free tier) + a Gemini frame check that
sends broken frames (six fingers, garbled text, wrong character) back for a redraw.

FLUX schnell on Cloudflare returns 1024x1024 images; the renderer frames them in 9:16.
About 170 "neurons" per image at 4 steps, so the free 10,000/day covers ~50 images.
"""
from __future__ import annotations

import base64
import logging
from pathlib import Path

import requests

from .. import llm
from ..agents.script import style_prompt
from ..config import ROOT, env, settings

log = logging.getLogger("diablo.images")

CF_URL = "https://api.cloudflare.com/client/v4/accounts/{account}/ai/run/{model}"

CHECK_PROMPT = """You are the frame checker for an anime-style short video. Look at this frame.
Intended scene: {visual}
Mascot that must look right whenever it appears: {mascot}

Reject the frame if any of these are true:
- extra, missing or fused fingers, limbs or eyes; melted or broken anatomy
- garbled or misspelled text, or any logo or brand mark
- it resembles a known existing anime character or costume
- the mascot is present but clearly off-model (wrong species, colours or outfit)
- it does not show the intended scene at all

Return JSON: {{"ok": bool, "problems": [str]}}"""


def _cf_errors(r) -> str:
    try:
        return "; ".join(f"{e.get('code')}: {e.get('message')}" for e in r.json().get("errors", [])) or r.text[:300]
    except ValueError:
        return r.text[:300]


def generate(prompt: str, seed: int, out_path: Path) -> Path:
    p = settings()["production"]
    url = CF_URL.format(account=env("CLOUDFLARE_ACCOUNT_ID"), model=p["image_model"])
    headers = {"Authorization": f"Bearer {env('CLOUDFLARE_API_TOKEN')}"}
    body = {"prompt": prompt[:2048], "steps": min(int(p["image_steps"]), 8), "seed": seed}
    r = requests.post(url, headers=headers, json=body, timeout=120)
    if r.status_code == 400 and "seed" in _cf_errors(r).lower():
        body.pop("seed")  # some model versions reject a seed; draw without one
        r = requests.post(url, headers=headers, json=body, timeout=120)
    if r.status_code == 429:
        raise RuntimeError("Cloudflare free image allowance used up for today (resets 00:00 UTC).")
    if r.status_code >= 400:
        hint = {400: "check CLOUDFLARE_ACCOUNT_ID (the 32-character Account ID, not your email or zone ID)",
                401: "CLOUDFLARE_API_TOKEN is wrong or expired",
                403: "CLOUDFLARE_API_TOKEN needs the 'Workers AI: Read' and 'Workers AI: Edit' permissions"}
        raise RuntimeError(f"Cloudflare image error {r.status_code}: {_cf_errors(r)}. "
                           f"Likely fix: {hint.get(r.status_code, 'see the message above')}.")
    data = r.json()
    if not data.get("success", True) or "result" not in data:
        raise RuntimeError(f"Cloudflare image error: {data.get('errors')}")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(base64.b64decode(data["result"]["image"]))
    return out_path


def frame_prompt(visual: str) -> str:
    return f"{style_prompt()} Scene: {visual}. Square composition, main subject centred and fully in frame."


def check(image_path: Path, visual: str) -> dict:
    mascot = " ".join(settings()["brand"].get("mascot", {}).get("anchor", "").split())
    try:
        return llm.ask_image_json(CHECK_PROMPT.format(visual=visual, mascot=mascot), image_path, tier="fast")
    except Exception as e:  # a checker outage should not block the reel; it still goes to you for approval
        log.warning("Frame check unavailable (%s); keeping frame", e)
        return {"ok": True, "problems": ["not checked"]}


def make_frame(visual: str, seed: int, out_path: Path) -> dict:
    """Generate one frame, redrawing with a new seed while the checker rejects it."""
    tries = settings()["production"]["max_redraws"] + 1
    report = {}
    for attempt in range(tries):
        generate(frame_prompt(visual), seed + attempt * 1000, out_path)
        report = check(out_path, visual)
        if report.get("ok"):
            return {"path": str(out_path), "attempts": attempt + 1, "problems": []}
        log.info("Frame %s rejected (%s), redrawing", out_path.name, "; ".join(report.get("problems", [])))
    return {"path": str(out_path), "attempts": tries, "problems": report.get("problems", []), "flagged": True}


SHEET_SHOTS = [
    "full body front view standing confidently, plain dark background, character reference",
    "three-quarter view, arms crossed, slight smirk, plain dark background, character reference",
    "dynamic hero pose, mint energy aura, speed lines, low camera angle",
    "close-up portrait, eyes glowing mint behind round glasses, determined expression",
]


def orbit_sheet(seed: int = 4242) -> list[str]:
    """Reference sheet for the mascot: pick the best and set brand.mascot.seed in settings.yaml."""
    out_dir = ROOT / "assets" / "mascot"
    paths = []
    for i, shot in enumerate(SHEET_SHOTS):
        path = out_dir / f"orbit-{i + 1}-seed{seed + i}.jpg"
        generate(frame_prompt(shot), seed + i, path)
        paths.append(str(path))
    return paths
