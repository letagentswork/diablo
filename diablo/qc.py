"""Quality control: agent Huracan checks everything public before the owner sees it, and redoes what is off.

Owner, 12 Dec 2026: "add a quality control agent for any public facing things, if it's not up to the mark, let it
redo the things, i found many editing errors". Real misses it was built for: reel 61 promised "4 lighting styles"
and showed 3, reel 60 promised "four tools" and named none clearly, reel 58 said the same line twice.

Two looks, each with ONE redo, then whatever is still wrong goes on the owner's approval card (never silently):
- words (`review_script`, `review_text`): rules first (placeholders, broken characters, "the the", near-duplicate
  lines, CTA keyword mismatch), then a strict-editor LLM pass (promised counts delivered, typos, on-screen text
  matching the voice). Redo = `fix_script` / `fix_text` (editor rewrites only what is listed, same shape).
- pictures (`review_images`): frames of the finished reel or the carousel slides go to Gemini vision (text cut off,
  overlapping, misspelt, broken mid-word, blank frames). Redo = shorter text on that scene/slide + re-render (reels
  reuse the recorded voice, so no new voice quota).
Never blocks on its own failure: if the brain is down, the rule checks still run and the work goes on.
"""
from __future__ import annotations

import difflib
import json
import logging
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

from . import db, llm

log = logging.getLogger("diablo.qc")

NAME = "Huracan"
ROLE = "Quality control: checks every reel, carousel and post before it goes public, redoes what is off"

PLACEHOLDER = re.compile(r"\[(?:name|first name|company|city|your [^\]]*|insert[^\]]*|link|x)\]|\{\{?[a-z_]+\}?\}|"
                         r"lorem ipsum|\bTODO\b|\bTBD\b|as an ai\b|<[a-z]+>", re.I)
BROKEN = re.compile("â€|Ã[\u0080-¿]|�|\\\\n|&amp;|&#\\d+;")
REPEAT = re.compile(r"\b([a-z]{2,})\s+\1\b", re.I)
NUM_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}

SCRIPT_QC = """You are the strictest copy editor at a short-video studio. Find REAL errors in this reel script, not
style preferences. Check:
1. A promised number ("4 tools", "three steps") is delivered exactly: that many distinct items, each named.
2. No two scenes say the same thing (repeated idea or near-identical line).
3. Each scene's on_screen_text is a correct short summary of ITS narration (no typos, no wrong word, no cut-off).
4. Spelling, grammar, capitalisation of product names (e.g. ChatGPT, GitHub, YouTube), numbers consistent.
5. The CTA keyword is the same word in the last narration, its on-screen text and the caption.
6. Steps are in a sensible order and each is concrete; the hook's promise is paid off.
Script JSON:
{script}
Return JSON {{"passed": true|false, "issues": ["scene N: what is wrong -> the exact fix"]}}. passed=true when
there is nothing a careful viewer would call a mistake."""

FIX_SCRIPT = """Fix ONLY these problems in the reel script, change nothing else, keep every fact as it is:
{issues}
If a promised count is not delivered, change the number in the hook/caption/on-screen text to match what IS
delivered (never invent extra items). Keep the same number of scenes and the same JSON keys.
Script JSON:
{script}
Return the corrected script JSON."""

TEXT_QC = """You are the strictest copy editor. Find REAL errors in this {kind} that will be published: typos,
grammar, wrong or inconsistent numbers, a promised list that is not delivered, repeated sentences, sentences cut
off, leftover placeholders, wrong capitalisation of product names. Not style preferences.
Text:
{text}
Return JSON {{"passed": true|false, "issues": ["what is wrong -> the exact fix"]}}."""

FIX_TEXT = """Fix ONLY these problems in the {kind} below; change nothing else, keep every fact and the layout:
{issues}
Text:
{text}
Return JSON {{"text": "the corrected text"}}."""

LOOK_QC = """These are {n} images from a {kind} we are about to publish ({where}), in order. The intended text:
{expect}
Check each image like a picky video editor: text cut off at an edge or overflowing its box, words broken in the
middle across lines, overlapping elements, misspelt or wrong words versus the intended text, blank/black or frozen
frames, text too small or low-contrast to read on a phone. Ignore taste.
Return JSON {{"passed": true|false, "issues": [{{"item": <number of the scene/slide as listed, or null>,
"problem": "...", "fix_text": "a shorter or corrected text for that item, or empty"}}]}}."""


def _stat(kind: str, outcome: str) -> None:
    day = datetime.now(timezone.utc).date().isoformat()
    try:
        with db.connect() as conn:
            s = json.loads(db.kv_get(conn, f"qc_stats:{day}") or "{}")
            s[outcome] = s.get(outcome, 0) + 1
            s.setdefault("kinds", {})[kind] = s["kinds"].get(kind, 0) + 1
            db.kv_set(conn, f"qc_stats:{day}", json.dumps(s))
    except Exception:  # noqa: BLE001 - bookkeeping never costs a reel
        pass


def lint(text: str) -> list[str]:
    """Rule checks that need no brain."""
    text = str(text or "")
    out = []
    for m in PLACEHOLDER.finditer(text):
        out.append(f"leftover placeholder '{m.group(0)}'")
    if BROKEN.search(text):
        out.append("broken characters (encoding junk or a literal \\n)")
    for m in REPEAT.finditer(text):
        out.append(f"repeated word '{m.group(0)}'")
    if text.count("(") != text.count(")"):
        out.append("unbalanced brackets")
    return out[:6]


def _dupes(lines: list[str], label: str = "scene") -> list[str]:
    out, norm = [], [re.sub(r"[^a-z0-9 ]", "", str(x).lower()) for x in lines]
    for i in range(len(norm)):
        for j in range(i + 1, len(norm)):
            if norm[i] and norm[j] and difflib.SequenceMatcher(None, norm[i], norm[j]).ratio() >= 0.8:
                out.append(f"{label} {i + 1} and {label} {j + 1} say nearly the same thing")
    return out[:3]


def _promised(text: str) -> int | None:
    m = re.search(r"\b(\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\s+(?:free\s+|simple\s+|ai\s+|new\s+)*"
                  r"(?:tools|steps|ways|styles|apps|prompts|agents|tips|mistakes|repos|sites|hacks|things|ideas)\b",
                  str(text).lower())
    if not m:
        return None
    n = m.group(1)
    return int(n) if n.isdigit() else NUM_WORDS[n]


def rules_script(script: dict) -> list[str]:
    scenes = script.get("scenes") or []
    out = []
    for i, s in enumerate(scenes, 1):
        for k in ("narration", "on_screen_text"):
            out += [f"scene {i} {k}: {x}" for x in lint(s.get(k))]
    out += [f"caption: {x}" for x in lint(script.get("caption"))]
    out += _dupes([s.get("narration", "") for s in scenes])
    kw = re.findall(r"(?i:comment)\s+([A-Z][A-Z0-9]{2,})\b", " ".join(str(s.get("narration", "")) for s in scenes[-2:]) + " "
                    + str(script.get("caption") or ""))
    if len(set(kw)) > 1:
        out.append(f"CTA keyword differs between narration and caption: {', '.join(sorted(set(kw)))}")
    return out


def review_script(script: dict) -> list[str]:
    """Problems in a reel script ([] = good). Rule checks + the strict-editor brain (skipped if no brain answers)."""
    issues = rules_script(script)
    slim = {"caption": script.get("caption"), "scenes": [{"narration": s.get("narration"),
            "on_screen_text": s.get("on_screen_text")} for s in script.get("scenes") or []]}
    try:
        out = llm.ask_json(SCRIPT_QC.format(script=json.dumps(slim, ensure_ascii=False)), tier="fast", max_tokens=900)
        if isinstance(out, dict) and not out.get("passed", True):
            issues += [str(x)[:240] for x in (out.get("issues") or [])][:6]
    except Exception as e:  # noqa: BLE001
        log.info("QC brain unavailable for a script (%s); rule checks only", type(e).__name__)
    return issues


def fix_script(script: dict, issues: list[str]) -> dict:
    """One editor pass on the listed problems. Falls back to the original if the shape breaks."""
    try:
        out = llm.ask_json(FIX_SCRIPT.format(issues="\n".join(f"- {i}" for i in issues),
                                             script=json.dumps(script, ensure_ascii=False)), tier="smart", max_tokens=3500)
    except Exception as e:  # noqa: BLE001
        log.info("QC fix unavailable (%s)", type(e).__name__)
        return script
    if not isinstance(out, dict) or len(out.get("scenes") or []) != len(script.get("scenes") or []):
        return script
    fixed = {**script, "caption": out.get("caption") or script.get("caption"), "hook": out.get("hook") or script.get("hook")}
    fixed["scenes"] = [{**old, **{k: new[k] for k in ("narration", "on_screen_text") if isinstance(new, dict) and new.get(k)}}
                       for old, new in zip(script["scenes"], out["scenes"])]
    return fixed


def check_script(script: dict) -> tuple[dict, list[str]]:
    """Review -> one redo -> review. Returns (script, problems still left)."""
    issues = review_script(script)
    if not issues:
        _stat("script", "passed")
        return script, []
    fixed = fix_script(script, issues)
    left = review_script(fixed) if fixed is not script else issues
    _stat("script", "redone" if len(left) < len(issues) else "flagged")
    log.info("QC script: %d problems, %d after the redo", len(issues), len(left))
    return fixed, left


def check_text(text: str, kind: str = "post") -> tuple[str, list[str]]:
    """Same for one piece of text (a LinkedIn post, a caption). Returns (text, problems still left)."""
    def review(t: str) -> list[str]:
        issues = lint(t)
        try:
            out = llm.ask_json(TEXT_QC.format(kind=kind, text=t[:4000]), tier="fast", max_tokens=700)
            if isinstance(out, dict) and not out.get("passed", True):
                issues += [str(x)[:240] for x in (out.get("issues") or [])][:6]
        except Exception as e:  # noqa: BLE001
            log.info("QC brain unavailable for a %s (%s)", kind, type(e).__name__)
        return issues

    issues = review(text)
    if not issues:
        _stat(kind, "passed")
        return text, []
    try:
        out = llm.ask_json(FIX_TEXT.format(kind=kind, issues="\n".join(f"- {i}" for i in issues), text=text),
                           tier="smart", max_tokens=2500)
        fixed = str((out or {}).get("text") or "").strip()
    except Exception:  # noqa: BLE001
        fixed = ""
    if not fixed or len(fixed) < len(text) * 0.6:  # a fix that throws half the post away is no fix
        _stat(kind, "flagged")
        return text, issues
    left = review(fixed)
    _stat(kind, "redone" if len(left) < len(issues) else "flagged")
    return fixed, left


def grab_frames(video: str | Path, times: list[float], out_dir: Path) -> list[Path]:
    """One small JPG per time (seconds). [] without ffmpeg."""
    out_dir.mkdir(parents=True, exist_ok=True)
    shots = []
    for i, t in enumerate(times):
        f = out_dir / f"qc-{i:02d}.jpg"
        try:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{max(t, 0):.2f}", "-i", str(video),
                            "-frames:v", "1", "-vf", "scale=540:-2", "-q:v", "4", str(f)],
                           check=True, capture_output=True, timeout=60)
            shots.append(f)
        except (OSError, subprocess.SubprocessError):
            return []
    return shots


def review_images(images: list[Path], expect: list[str], kind: str, where: str) -> list[dict]:
    """Vision check. Returns issues [{item, problem, fix_text}] ([] = looks right or no brain to look)."""
    import base64

    if not images:
        return []
    parts = [{"mime_type": "image/jpeg", "data": base64.b64encode(Path(p).read_bytes()).decode()} for p in images[:10]]
    prompt = LOOK_QC.format(n=len(parts), kind=kind, where=where,
                            expect="\n".join(f"{i}. {t}" for i, t in enumerate(expect, 1)) or "(not given)")
    try:
        from .config import settings

        text = llm._gemini(prompt + "\n\nReply with valid JSON only.", "You check images carefully and honestly.",
                           settings()["models"]["fast"], 1200, True, image=parts)
        out = llm.extract_json(text)
    except Exception as e:  # noqa: BLE001 - no eyes today: the words were still checked
        log.info("QC vision unavailable (%s)", type(e).__name__)
        return []
    if not isinstance(out, dict) or out.get("passed", True):
        return []
    return [i for i in (out.get("issues") or []) if isinstance(i, dict) and i.get("problem")][:8]


def reel_times(voice: dict) -> list[float]:
    """The middle of each scene (where its on-screen text is fully in)."""
    t, out = 0.0, []
    for d in voice.get("durations") or []:
        out.append(t + d * 0.6)
        t += d
    return out or [voice.get("total", 30) * f for f in (0.1, 0.3, 0.5, 0.7, 0.9)]


def summary(issues: list) -> str:
    """One line per problem for the approval card."""
    return "\n".join("• " + (f"#{i.get('item')}: {i.get('problem')}" if isinstance(i, dict) and i.get("item")
                             else str(i.get("problem") if isinstance(i, dict) else i))[:160] for i in issues[:4])


def morning() -> str:
    day = datetime.now(timezone.utc).date().isoformat()
    with db.connect() as conn:
        s = json.loads(db.kv_get(conn, f"qc_stats:{day}") or "{}")
    n = s.get("passed", 0) + s.get("redone", 0) + s.get("flagged", 0)
    return (f"🔍 {NAME} (QC): {n} checked today, {s.get('redone', 0)} redone, {s.get('flagged', 0)} sent to you with notes"
            if n else "")


def _apply(slides: list[dict], issues: list[dict]) -> bool:
    """Put the editor's corrected/shorter text on the slides it names. True if anything changed."""
    changed = False
    for i in issues:
        n = i.get("item")
        if not isinstance(n, int) or not 1 <= n <= len(slides):
            continue
        s = slides[n - 1]
        if str(i.get("fix_text") or "").strip():
            s["headline"] = str(i["fix_text"]).strip()[:90]
            changed = True
        if s.get("body") and re.search(r"cut|overflow|edge|too long|small|crowd", str(i.get("problem")), re.I):
            words = s["body"].split()
            s["body"] = " ".join(words[: max(4, int(len(words) * 0.6))]).rstrip(",;:") + ("" if len(words) < 6 else ".")
            changed = True
    return changed


def check_slides(slides: list[dict], render, kind: str = "carousel") -> tuple[list[dict], list, list[dict]]:
    """Text rules on every slide, render, look at the images, one redo (fixed text + re-render).
    render(slides) -> image paths. Returns (slides, paths, problems still left)."""
    for s in slides:  # rule fixes need no brain: drop doubled words and junk before anything is drawn
        for k in ("headline", "body"):
            if s.get(k):
                s[k] = REPEAT.sub(r"\1", BROKEN.sub("", str(s[k])))
    expect = [" | ".join(str(s.get(k)) for k in ("headline", "body") if s.get(k)) for s in slides]
    issues = [{"item": None, "problem": d} for d in _dupes(expect, "slide")]
    paths = render(slides)
    issues += review_images(paths, expect, kind, "Instagram/LinkedIn, phone screen")
    if not issues:
        _stat(kind, "passed")
        return slides, paths, []
    if _apply(slides, issues):
        paths = render(slides)
        expect = [" | ".join(str(s.get(k)) for k in ("headline", "body") if s.get(k)) for s in slides]
        left = review_images(paths, expect, kind, "Instagram/LinkedIn, phone screen")
        _stat(kind, "redone" if len(left) < len(issues) else "flagged")
        return slides, paths, left
    _stat(kind, "flagged")
    return slides, paths, issues
