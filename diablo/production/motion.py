"""Motion-graphics renderer: script + voice timings -> Remotion props -> reel.mp4 (+ cover.jpg).

Style: flat vector explainer (cream paper, ink outlines, hard shadows, pink accent words),
built with the remotion-motion-graphics, terminal-inserts and kinetic-type skills. Free and local.
"""
from __future__ import annotations

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from ..config import ROOT, settings

log = logging.getLogger("diablo.motion")
REMOTION = ROOT / "remotion"
TYPES = {"terminal", "agents", "chat", "price", "checklist", "stat", "flipboard", "window", "flow", "compare", "orbit", "cta", "repo"}

# What the script writer may ask for. Kept short so it fits in the prompt.
CATALOG = """Each scene gets ONE animated visual (flat vector motion graphics, drawn by code, no images).
Pick the type that SHOWS what the line says. Vary them; never the same type twice in a row.
- terminal: {"type":"terminal","command":str (a real command, max 40 chars),"lines":[str x2-4, max 30 chars],"result":str (max 30 chars)}
- agents: {"type":"agents","count":int 2-12,"label":str (max 16 chars, e.g. "lead hunt hq")}
- chat: {"type":"chat","place":str,"name":str,"text":str (max 60 chars),"reply":str optional (max 40 chars)}
- price: {"type":"price","before":str,"after":str,"label":str}   (cost drops, "free", savings)
- checklist: {"type":"checklist","title":str,"items":[str x2-4, max 26 chars]}
- stat: {"type":"stat","value":number,"prefix":str,"suffix":str,"label":str (max 30 chars)}   (only true numbers)
- flipboard: {"type":"flipboard","top":str (max 9 chars),"bottom":str (max 10 chars)}   (a name or big reveal)
- window: {"type":"window","title":str,"url":str,"rows":[str x2-4, max 28 chars],"highlight":int}
- flow: {"type":"flow","nodes":[str x2-4, max 22 chars]}   (step A -> B -> C, how agents hand off)
- compare: {"type":"compare","left":{"label":str,"value":str},"right":{"label":str,"value":str}}   (before/after)
- orbit: {"type":"orbit","says":str (max 28 chars)}   (Orbit the owl mascot reacting; use at most twice)
- repo: {"type":"repo","repo":"owner/name"}   (ONLY a real GitHub repo named in the angle; stars/description are filled in from GitHub)
- cta: {"type":"cta","keyword":str}   (ONLY for the last scene)"""


def clean_visual(v, keyword: str, last: bool) -> dict:
    """Make sure a visual spec is one the renderer knows; fall back to Orbit."""
    if last:
        return {"type": "cta", "keyword": keyword}
    if not isinstance(v, dict) or v.get("type") not in TYPES or v.get("type") == "cta":
        says = v if isinstance(v, str) else ""
        return {"type": "orbit", "says": says[:28]}
    return v


def repo_facts(full_name: str) -> dict | None:
    """Live GitHub facts for a repo card (never the model's numbers). None when GitHub can't be reached."""
    import requests

    h = {"Accept": "application/vnd.github+json"}
    if os.environ.get("GITHUB_TOKEN"):
        h["Authorization"] = f"Bearer {os.environ['GITHUB_TOKEN']}"
    try:
        r = requests.get(f"https://api.github.com/repos/{full_name}", headers=h, timeout=20)
        r.raise_for_status()
        x = r.json()
    except Exception as e:  # noqa: BLE001
        log.warning("GitHub facts for %s failed: %s", full_name, e)
        return None
    return {"repo": x["full_name"], "stars": x.get("stargazers_count", 0), "about": (x.get("description") or "")[:240],
            "lang": x.get("language") or "", "license": ((x.get("license") or {}).get("spdx_id") or "").replace("NOASSERTION", ""),
            "topics": (x.get("topics") or [])[:4]}


def fill_repo(v: dict, known: dict | None) -> dict:
    """A repo visual gets real facts: the series' picked repo, else a live lookup; unknown repos become Orbit."""
    name = str(v.get("repo") or (known or {}).get("repo") or "").strip().strip("/")
    facts = known if known and (not name or name.lower() == str(known.get("repo", "")).lower()) else (
        repo_facts(name) if re.fullmatch(r"[\w.-]+/[\w.-]+", name) else None)
    if not facts:
        return {"type": "orbit", "says": name.split("/")[-1][:28]}
    return {"type": "repo", **{k: facts.get(k) for k in ("repo", "stars", "about", "lang", "license", "topics")}}


def _whole_words(text: str, limit: int) -> str:
    """Shorten on-screen text at a word boundary: a word cut in half reads as a typo (QC flagged "Stop payin")."""
    text = " ".join(text.split())
    if len(text) <= limit:
        return text
    cut = text[:limit + 1].rsplit(" ", 1)[0]
    return cut if " " in text[:limit + 1] else text[:limit]


def _norm(w: str) -> str:
    return re.sub(r"[^a-z0-9$%]", "", w.lower())


def build_props(script: dict, voiced: dict, keyword: str, audio_name: str, theme: str = "light") -> dict:
    s = settings()
    scenes = script["scenes"]
    words = [{"w": w["word"], "s": round(w["start"], 3), "e": round(w["end"], 3), "scene": w.get("scene", 0)} for w in voiced["words"]]
    beats, t = [], 0.0
    for i, (scene, dur) in enumerate(zip(scenes, voiced["durations"])):
        idx = [k for k, w in enumerate(words) if w["scene"] == i]
        accents = {_norm(a) for a in (scene.get("accent") or [])[:2] for a in str(a).split()}
        for k in idx:
            if _norm(words[k]["w"]) in accents:
                words[k]["accent"] = True
        visual = clean_visual(scene.get("visual"), keyword, i == len(scenes) - 1)
        if visual.get("type") == "repo":
            visual = fill_repo(visual, script.get("repo"))
        beats.append({
            "start": round(t, 3), "end": round(t + dur, 3),
            "section": str(scene.get("section") or "let agents work")[:28],
            "counter": str(scene.get("counter") or f"STEP {i + 1}/{len(scenes)}")[:16],
            "first": idx[0] if idx else -1, "last": idx[-1] if idx else -2,
            "visual": visual,
            "label": _whole_words(str(scene.get("on_screen_text") or scene.get("section") or ""), 30),
        })
        t += dur
    for w in words:
        w.pop("scene", None)
    return {"fps": s["production"].get("fps", 30), "audio": audio_name, "duration": voiced["total"], "words": words,
            "beats": beats, "keyword": keyword, "handle": "@" + s["brand"]["instagram"], "sfx": True,
            "theme": theme if theme in ("light", "dark") else "light", "title": str(script.get("title") or script.get("hook") or "")[:70],
            "eyebrow": str(script.get("eyebrow") or "")[:32],
            "extra": script.get("extra") if isinstance(script.get("extra"), dict) else {},
            "music_beats": [float(b) for b in (script.get("music_beats") or [])][:2000]}


def write_sfx(folder: Path) -> None:
    """Synthesise a tiny SFX kit (pop + whoosh) so nothing has to be downloaded or licensed."""
    import soundfile as sf

    folder.mkdir(parents=True, exist_ok=True)
    sr = 44100
    t = np.linspace(0, 0.09, int(sr * 0.09), endpoint=False)
    freq = 950 * np.exp(-t * 18) + 220
    pop = np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-t * 38)
    sf.write(folder / "pop.wav", (pop * 0.8).astype(np.float32), sr)
    n = int(sr * 0.42)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n)
    k = 60
    smooth = np.convolve(noise, np.ones(k) / k, mode="same")  # low-passed noise
    env = np.sin(np.linspace(0, np.pi, n)) ** 2
    sf.write(folder / "whoosh.wav", (smooth * env * 2.2).clip(-1, 1).astype(np.float32), sr)
    for name, wave in sfx_extra(sr).items():  # Countach's kit: drawn by code too, so nothing to license
        sf.write(folder / f"{name}.wav", wave.astype(np.float32), sr)


def sfx_extra(sr: int = 44100) -> dict:
    """riser (into a scene cut), hit (the cut itself), tick (a key press), ding (a ticked item / the CTA)."""
    rng = np.random.default_rng(11)
    n = int(sr * 0.9)
    t = np.arange(n) / sr
    noise = np.convolve(rng.standard_normal(n), np.ones(8) / 8, mode="same")
    sweep = np.sin(2 * np.pi * np.cumsum(300 + 1500 * (t / t[-1]) ** 2) / sr)
    riser = (noise * 0.6 + sweep * 0.25) * (t / t[-1]) ** 2.5
    m = int(sr * 0.7)
    th = np.arange(m) / sr
    hit = np.sin(2 * np.pi * np.cumsum(38 + 90 * np.exp(-th * 22)) / sr) * np.exp(-th * 6)
    hit[: int(sr * 0.02)] += rng.standard_normal(int(sr * 0.02)) * 0.5 * np.linspace(1, 0, int(sr * 0.02))
    k = int(sr * 0.035)
    tk = np.arange(k) / sr
    tick = (rng.standard_normal(k) * 0.5 + np.sin(2 * np.pi * 3200 * tk)) * np.exp(-tk * 160)
    d = int(sr * 0.8)
    td = np.arange(d) / sr
    ding = (np.sin(2 * np.pi * 1318.5 * td) + 0.4 * np.sin(2 * np.pi * 2637 * td)) * np.exp(-td * 6) * np.minimum(1, td * 400)
    out = {"riser": riser, "hit": hit, "tick": tick, "ding": ding}
    return {k_: w / (np.abs(w).max() + 1e-9) * 0.85 for k_, w in out.items()}  # peaks at -1.4 dBFS


def _browser_args() -> list[str]:
    b = os.environ.get("REMOTION_BROWSER")
    return [f"--browser-executable={b}"] if b else []


def _npx(*args: str, timeout: int = 1500) -> None:
    cmd = ["npx", "remotion", *args, *_browser_args(), "--log=error"]
    r = subprocess.run(cmd, cwd=REMOTION, capture_output=True, text=True, timeout=timeout)
    if r.returncode:
        raise RuntimeError(f"Remotion failed: {(r.stderr or r.stdout)[-1500:]}")


def ensure_deps() -> None:
    if not shutil.which("npx"):
        raise RuntimeError("Node.js is needed for motion graphics (npx not found).")
    if not (REMOTION / "node_modules").exists():
        subprocess.run(["npm", "ci", "--no-audit", "--no-fund"], cwd=REMOTION, check=True)


STYLES = {"explainer": "Reel", "pipeline": "Pipeline", "info": "Info", "showcase": "Showcase", "map": "CompanyMap",
          "glow": "Glow"}  # reel style -> Remotion composition


def reel_style() -> str:
    """The owner's pick (kv reel_style, set by the "Use this style" tap), else settings production.reel_style."""
    try:
        from ..db import connect, kv_get

        with connect() as db:
            picked = kv_get(db, "reel_style")
        if picked in STYLES:
            return picked
    except Exception:  # noqa: BLE001 - no memory (tests): the default
        pass
    return settings()["production"].get("reel_style", "explainer")


def loudnorm(video: Path) -> None:
    """Master the sound like the reference reels (about -14 LUFS, peaks under -1 dB); video stream untouched."""
    out = video.with_name(video.stem + "-ln.mp4")
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-c:v", "copy", "-af",
                        "loudnorm=I=-14:TP=-1.0:LRA=11", "-ar", "48000", "-c:a", "aac", "-b:a", "192k", str(out)],
                       capture_output=True, text=True)
    if r.returncode == 0 and out.exists():
        out.replace(video)
    else:
        log.warning("loudnorm skipped: %s", (r.stderr or "")[-200:])


def render(script: dict, voiced: dict, keyword: str, work: Path, tag: str, theme: str = "light",
           style: str | None = None) -> tuple[Path, Path, dict]:
    ensure_deps()
    public = REMOTION / "public"
    audio_name = f"voice-{tag}.wav"
    shutil.copy(voiced["path"], public / audio_name)
    write_sfx(public / "sfx")
    props = build_props(script, voiced, keyword, audio_name, theme)
    site = Path(str(script.get("site_html") or ""))
    site_name = f"site-{tag}.html"
    if script.get("site_html") and site.is_file():  # Showcase: our demo site, served to the render's browser
        shutil.copy(site, public / site_name)
        props["site"] = site_name
    props_path = (work / "props.json").resolve()
    video = (work / "reel.mp4").resolve()
    cover = (work / "cover.jpg").resolve()
    comp = STYLES.get(style or reel_style(), "Reel")
    try:
        try:
            _draw(comp, props, props_path, video, cover)
        except Exception as e:  # noqa: BLE001 - a new look must never cost the reel: fall back to the classic one
            if comp == "Reel" or isinstance(e, subprocess.TimeoutExpired):  # a stuck render would only double the wait
                raise
            log.warning("%s render failed, falling back to the classic look: %s", comp, str(e)[-300:])
            _tell(f"⚠️ The {comp} look failed to render ({str(e)[-120:]}). I made this reel in the classic look instead.")
            comp = "Reel"
            _draw(comp, props, props_path, video, cover)
    finally:
        (public / audio_name).unlink(missing_ok=True)
        (public / site_name).unlink(missing_ok=True)
    return video, cover, props


def _draw(comp: str, props: dict, props_path: Path, video: Path, cover: Path) -> None:
    props["style"] = comp
    props_path.write_text(json.dumps(props, ensure_ascii=False, indent=1))
    _npx("render", "src/index.ts", comp, str(video), f"--props={props_path}", "--codec=h264", "--crf=21", timeout=1200)  # keeps reels small enough for Telegram previews
    loudnorm(video)
    # Cover: the hook headline fully on screen, just before the first scene ends.
    first = props["beats"][0]
    cover_t = max(0.5, first["end"] - 0.35)
    _npx("still", "src/index.ts", comp, str(cover), f"--props={props_path}", f"--frame={int(cover_t * props['fps'])}",
         "--image-format=jpeg", "--overwrite", timeout=300)


def _tell(text: str) -> None:
    try:
        from .. import telegram

        telegram.send(text)
    except Exception:  # noqa: BLE001 - no Telegram (tests, local): the log line is enough
        pass
