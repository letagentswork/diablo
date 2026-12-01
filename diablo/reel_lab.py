"""Reel lab: the owner shares a reel (Instagram's share button -> Telegram, a link, or the video file) and
Diablo takes it apart, suggests what Tempest can do with it, asks a few questions, then builds on his answers.

1. start(): fetch the video (Telegram file, or yt-dlp for a link), shrink it if needed, ask Gemini to watch it
   (free tier video understanding) and send the analysis + 2-3 questions. The session is kept in kv
   "reel_lab", and pa.brief() tells the Worker's chat brain about it.
2. The owner answers in chat. The brain turns his answers into `/reelbuild <answers>`.
3. build(): one LLM call turns analysis + answers into our own reel brief, queued and started at once
   (it still comes back for his Approve before anything is posted). Tweaks are just another /reelbuild.

Copying is not the goal: we take the idea and the structure, never the footage, words or branding.
"""
from __future__ import annotations

import base64
import json
import logging
import re
import shutil
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db, fmt, llm, telegram
from .config import DATA_DIR, settings

log = logging.getLogger("diablo.reel_lab")

KV = "reel_lab"
RETRY = "reel_lab_retry"  # a reel Gemini couldn't watch yet; the 2-hourly check tries again (never asks him to resend)
VIDEO_MODELS = ["gemini-flash-latest", "gemini-2.5-flash", "gemini-flash-lite-latest", "gemini-2.5-flash-lite"]
WORK = DATA_DIR / "reel_lab"
MAX_INLINE = 13 * 1024 * 1024  # Gemini takes ~20 MB per request; base64 adds a third
URL_RE = re.compile(r"https?://\S+")
REEL_LINK = re.compile(r"(instagram\.com/(reel|reels|p|tv)/|tiktok\.com/|youtube\.com/shorts/|youtu\.be/)", re.I)

ANALYSE = """You are Diablo, strategist of Tempest, the owner's group of AI-run companies:
{companies}
Watch this short video carefully (picture, on-screen text, voice, music, pacing).

Return JSON only:
{{"summary": "what happens, 2 sentences",
  "hook": "the first 2 seconds: what grabs attention",
  "structure": ["beat 1", "beat 2", "..."],
  "why_it_works": ["reason", "reason"],
  "ideas": [{{"company": "which Tempest company", "idea": "what WE could make or do with this idea (our own version,
             never copying footage, words or branding)", "effort": "low|medium|high"}}],
  "recommendation": "the single best move, one sentence",
  "questions": ["2 or 3 short questions you need answered before building (which company, angle, CTA, length...)"]}}
{caption}"""

HEARD = """You are Diablo, strategist of Tempest, the owner's group of AI-run companies:
{companies}
The owner shared a short video (reel). You cannot see the picture this time, only:
WHAT IS SAID IN IT (speech to text): {heard}
THE POST'S OWN TITLE / CAPTION: {post}
THE OWNER'S NOTE: {note}
Work only from these. Don't invent visuals; where the picture matters, ask about it in your questions.

Return JSON only:
{{"summary": "what the reel is about, 2 sentences",
  "hook": "how it seems to open",
  "structure": ["beat 1", "beat 2", "..."],
  "why_it_works": ["reason", "reason"],
  "ideas": [{{"company": "which Tempest company", "idea": "what WE could make or do with this idea (our own version,
             never copying footage, words or branding)", "effort": "low|medium|high"}}],
  "recommendation": "the single best move, one sentence",
  "questions": ["2 or 3 short questions you need answered before building"]}}"""

BUILD = """You are Diablo. The owner shared a reel; here is your analysis:
{analysis}

His answers / decisions: {answers}

Turn this into ONE reel for us to make (our own original version). Return JSON only:
{{"topic": "the reel's topic and angle in one line (max 200 chars), written as a brief for our scriptwriter",
  "for_company": "which Tempest company",
  "not_a_reel": "if his answers ask for something that is NOT a reel (an app, automation, outreach...), say what, else ''",
  "reply": "one or two sentences to him, in your voice, about what you're building"}}"""


def current() -> dict | None:
    with db.connect() as conn:
        raw = db.kv_get(conn, KV)
    if not raw:
        return None
    lab = json.loads(raw)
    at = datetime.fromisoformat(lab.get("at", "2000-01-01T00:00:00+00:00"))
    if lab.get("status") not in ("asking", "building") or datetime.now(timezone.utc) - at > timedelta(days=7):
        return None
    return lab


def _save(lab: dict) -> None:
    with db.connect() as conn:
        db.kv_set(conn, KV, json.dumps(lab))


def _companies() -> str:
    comps = (settings().get("tempest", {}) or {}).get("companies", [])
    return "\n".join(f"- {c['name']}: {c.get('what', '')} (goal: {c.get('goal', '')})" for c in comps)


def fetch_link(url: str, dest_dir: Path) -> Path | None:
    """Download a public reel with yt-dlp. None when the site refuses (Instagram often wants a login)."""
    dest_dir.mkdir(parents=True, exist_ok=True)
    out = dest_dir / "reel.%(ext)s"
    try:
        subprocess.run(["yt-dlp", "-q", "--no-playlist", "--write-info-json", "-f", "best[ext=mp4][filesize<40M]/best[filesize<40M]/best",
                        "-o", str(out), url], check=True, capture_output=True, timeout=180)
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError) as e:
        log.warning("yt-dlp could not fetch %s: %s", url, getattr(e, "stderr", b"")[-300:] if hasattr(e, "stderr") else e)
        return None
    files = sorted(f for f in dest_dir.glob("reel.*") if not f.name.endswith(".json"))
    return files[0] if files else None


def _post_text(work: Path) -> str:
    """The post's own title and caption (yt-dlp saves them beside the video)."""
    for f in work.glob("*.info.json"):
        try:
            info = json.loads(f.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        bits = [str(info.get(k) or "").strip() for k in ("title", "description")]
        return " | ".join(dict.fromkeys(b for b in bits if b))[:1500]
    return ""


def shrink(path: Path) -> Path:
    """Make the video small enough to send inline (540p, low bitrate). Returns the original if ffmpeg is missing."""
    if path.stat().st_size <= MAX_INLINE or not shutil.which("ffmpeg"):
        return path
    small = path.with_name("small.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-t", "180", "-vf", "scale=-2:540",
                    "-b:v", "500k", "-c:a", "aac", "-b:a", "48k", str(small)], check=True, timeout=300)
    return small


def analyse(video: Path, caption: str = "", post: str = "") -> dict:
    """Gemini watches the video. Tries several video models (each has its own free allowance and load)."""
    data = base64.b64encode(shrink(video).read_bytes()).decode()
    extra = (f"\nThe post's own caption: {post}" if post else "") + (f"\nThe owner's note: {caption}" if caption else "")
    prompt = ANALYSE.format(companies=_companies(), caption=extra)
    models = (settings().get("reel_lab", {}) or {}).get("models") or VIDEO_MODELS
    text = llm._gemini(prompt, "You analyse short-form video for a growth team. JSON only.", models[0], 2500, True,
                       image={"mime_type": "video/mp4", "data": data}, chain=models[1:])
    return llm.extract_json(text)


def analyse_heard(video: Path, caption: str = "", post: str = "") -> dict | None:
    """Gemini's video eye is down: work from the reel's speech (Whisper, local and free) + its caption.
    Uses the backup brain first, because Gemini is the thing that's struggling. None when there's nothing to go on."""
    heard = ""
    try:
        heard = telegram.transcribe(video)[:6000]
    except Exception as e:  # noqa: BLE001
        log.warning("Couldn't transcribe the reel: %s", e)
    if not (heard or post or caption):
        return None
    prompt = HEARD.format(companies=_companies(), heard=heard or "(no speech)", post=post or "(none)",
                          note=caption or "(none)")
    system = "You analyse short-form video for a growth team. JSON only."
    try:
        if llm.backup_ready():
            try:
                return llm.extract_json(llm._backup(prompt, system, 2500, True))
            except (RuntimeError, ValueError) as e:
                log.warning("Backup brain couldn't analyse the reel: %s", e)
        return llm.ask_json(prompt, system=system, max_tokens=2500)
    except Exception as e:  # noqa: BLE001
        log.warning("Heard-only analysis failed: %s", e)
        return None


def _queue_retry(url: str | None, file_id: str | None, caption: str) -> None:
    with db.connect() as conn:
        db.kv_set(conn, RETRY, json.dumps({"url": url or "", "file_id": file_id or "", "caption": caption,
                                           "at": datetime.now(timezone.utc).isoformat(), "tries": 0}))


def _clear_retry() -> None:
    with db.connect() as conn:
        db.kv_set(conn, RETRY, "")


def retry_pending() -> bool:
    """2-hourly check: watch a reel Gemini couldn't watch earlier. Silent unless it works. True when sent."""
    with db.connect() as conn:
        raw = db.kv_get(conn, RETRY)
    if not raw:
        return False
    job = json.loads(raw)
    at = datetime.fromisoformat(job.get("at", "2000-01-01T00:00:00+00:00"))
    lab = current()
    if (datetime.now(timezone.utc) - at > timedelta(days=1) or int(job.get("tries", 0)) >= 8
            or (lab and lab.get("status") == "building")):  # too old, or he already moved on with it
        _clear_retry()
        return False
    job["tries"] = int(job.get("tries", 0)) + 1
    with db.connect() as conn:
        db.kv_set(conn, RETRY, json.dumps(job))
    return start(job.get("url") or None, job.get("file_id") or None, job.get("caption", ""), retry=True) == "asked"


def message(lab: dict, rewatched: bool = False) -> str:
    ideas = "\n".join(f"• <b>{fmt.esc(i.get('company', ''))}</b>: {fmt.esc(i.get('idea', ''))} "
                      f"<i>({fmt.esc(i.get('effort', '?'))} effort)</i>" for i in lab.get("ideas", [])[:4])
    qs = "\n".join(f"{n}. {fmt.esc(q)}" for n, q in enumerate(lab.get("questions", [])[:3], 1))
    why = "; ".join(lab.get("why_it_works", [])[:3])
    return fmt.Html(
        ("<b>🔬 Now I've watched it properly</b>\n" if rewatched else "<b>🔬 Reel dissected</b>\n")
        + ("<i>Google's video eye was overloaded, so this first take comes from what is said in the reel and its "
           "caption. I'll watch the picture at my next check and tell you if it changes anything.</i>\n\n"
           if lab.get("watched") is False else "")
        + f"{fmt.esc(lab.get('summary', ''))}\n\n"
        f"<b>Hook:</b> {fmt.esc(lab.get('hook', ''))}\n<b>Why it works:</b> {fmt.esc(why)}\n\n"
        f"<b>What Tempest can do with it</b>\n{ideas}\n\n"
        f"<b>My pick:</b> {fmt.esc(lab.get('recommendation', ''))}\n\n"
        f"<b>Before I build, tell me:</b>\n{qs}\n\n<i>Just reply in your own words.</i>")


def start(url: str | None = None, file_id: str | None = None, caption: str = "", retry: bool = False) -> str:
    """Owner shared a reel. Returns 'asked' | 'later' | 'need_file' | 'failed'.
    retry=True is the 2-hourly second look: it only speaks up when Gemini really watched it."""
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    work = WORK / stamp
    try:
        if file_id:
            video = telegram.download(file_id, work / "reel.mp4")
        else:
            video = fetch_link(url or "", work)
        if not video:
            if not retry:
                telegram.send("Kufufu… Instagram guards its doors and wouldn't let me fetch that one. Send me the video "
                              "itself: in Instagram tap ⋯ → Download (or save it), then share the file here.")
            return "need_file"
        post = _post_text(work)
        try:
            lab = analyse(video, caption, post)
            lab["watched"] = True
        except Exception as e:  # noqa: BLE001 - Gemini busy or out of quota: never make him resend
            log.warning("Gemini couldn't watch the reel: %s", e)
            if retry:
                return "failed"
            _queue_retry(url, file_id, caption)
            lab = analyse_heard(video, caption, post)
            if not lab:
                telegram.send("Kufufu… Google's video eye is overloaded right now, so I can't watch it yet. I've kept "
                              "the reel and will take it apart at my next check (within about 30 minutes). "
                              "No need to send it again.")
                return "later"
            lab["watched"] = False
    except Exception as e:  # noqa: BLE001
        log.warning("Reel lab failed: %s", e)
        if retry:
            return "failed"
        _queue_retry(url, file_id, caption)
        telegram.send(f"⚠️ Something tripped while fetching that reel ({str(e)[:150]}). I've kept it and will try "
                      "again at my next check. No need to send it again.")
        return "later"
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if lab.get("watched"):
        _clear_retry()
    lab.update(url=url or "", status="asking", at=datetime.now(timezone.utc).isoformat(), builds=[])
    _save(lab)
    telegram.send(message(lab, rewatched=retry))
    return "asked"


def build(answers: str) -> str:
    """Owner answered (or asked for a tweak). Queues our own reel and starts it now."""
    lab = current()
    if not lab:
        return "I have no shared reel open right now. Send me one first, and I'll dissect it."
    keep = {k: lab.get(k) for k in ("summary", "hook", "structure", "why_it_works", "ideas", "recommendation")}
    plan = llm.ask_json(BUILD.format(analysis=json.dumps(keep, ensure_ascii=False)[:4000], answers=answers[:1500]))
    topic = str(plan.get("topic") or "").strip()[:280]
    if not topic:
        return "Forgive me, I couldn't turn that into a reel brief. Tell me the angle in one line?"
    with db.connect() as conn:
        q = json.loads(db.kv_get(conn, "queue", "[]"))
        if topic not in q:
            db.kv_set(conn, "queue", json.dumps(q + [topic]))
    from .ceo import start_make_now

    started = start_make_now()
    lab["status"] = "building"
    lab["builds"] = (lab.get("builds") or []) + [{"answers": answers[:500], "topic": topic, "at": datetime.now(timezone.utc).isoformat()}]
    _save(lab)
    msg = str(plan.get("reply") or f"Building: {topic}").strip()
    msg += "\n\n🛠 " + ("Started now; it comes to you for approval in about 10 minutes."
                        if started else "It's in the queue; you'll get it for approval soon.")
    if plan.get("not_a_reel"):
        from . import engineer

        job = engineer.queue(str(plan["not_a_reel"]), "reel_lab")
        msg += (f"\n\nAlso: {plan['not_a_reel']}. That needs real building, so my engineer has it (job #{job['id']}); "
                "safe changes ship on their own, risky ones come to you for a tap.")
    return msg


def from_message(m: dict) -> dict | None:
    """A Telegram message -> a reel_lab action, or None when it isn't a shared reel."""
    caption = (m.get("caption") or "").strip()
    vid = m.get("video") or m.get("video_note") or m.get("animation")
    doc = m.get("document") or {}
    if not vid and str(doc.get("mime_type", "")).startswith("video/"):
        vid = doc
    if vid and vid.get("file_id"):
        return {"type": "reel_lab", "file_id": vid["file_id"], "arg": caption}
    text = (m.get("text") or caption).strip()
    if REEL_LINK.search(text):
        link = next((u for u in URL_RE.findall(text) if REEL_LINK.search(u)), "")
        return {"type": "reel_lab", "url": link.rstrip(").,"), "arg": " ".join(URL_RE.sub("", text).split())}
    return None
