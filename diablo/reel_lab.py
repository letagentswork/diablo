"""Reel lab: the owner shares a reel (Instagram's share button -> Telegram, a link, or the video file) so Tempest
can LEARN from it. Not to re-make the reel: Diablo finds the skill, agent, plugin, tool or workflow behind it and
plans our own version (which company, which agent, do we already have it, what happens once we do).

1. start(): fetch the video (Telegram file, or yt-dlp for a link), let Gemini watch it (several free models; if all
   are down, Whisper + caption via the free brain pool, and a second look later) and send the plan + 2-3 questions.
   The prompt carries what Tempest already has (pa.capabilities) and the owner's standing instructions (pa.notes,
   synced from the chat brain). The session is kept in kv "reel_lab"; the chat brain sees it.
2. The owner answers in chat. The brain turns his answers into `/reelbuild <answers>`.
3. build(): his choices become jobs for Diablo's engineer (engineer.queue); a reel is made only if he asked for one.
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

# What the owner wants from a shared reel (his words, 1 Dec 2026): not a copy to re-make, but what Tempest can
# LEARN from it: the skill, agent, plugin, tool or workflow behind it, who gets it, do we have it, what it changes.
LEARN = """You are Diablo, strategist and chief engineer of Tempest, the owner's group of AI-run companies:
{companies}

WHAT TEMPEST ALREADY HAS:
{capabilities}

{notes}

The owner shared this reel so Tempest can LEARN from it, not to re-make the reel. Find the technique, skill, tool,
agent, plugin, workflow or system behind it and plan how we build OUR OWN version into Tempest.
Example of the thinking he wants: a reel shows a Claude skill that finds why some videos go viral -> we build that
skill, give it to an agent, it takes reels from our research agent and writes new scripts and topics from what it
learned -> more viral reels for Let Agents Work.
{source}

Return JSON only:
{{"summary": "what the reel shows, 2 sentences",
  "lesson": "the technique/skill/tool behind it, in one sentence",
  "builds": [{{"name": "short name of what we build",
              "kind": "skill|agent|plugin|tool|workflow|automation",
              "company": "which Tempest company benefits",
              "agent": "which existing agent gets it (from the list), or 'new agent: <name idea>'",
              "have_it": "yes / partly / no, and what we already have that is close",
              "impact": "what happens once we have it, with numbers if you can",
              "how": "how we build it at $0, 1-2 sentences",
              "effort": "low|medium|high"}}],
  "content_lesson": "one line: what our own reels can learn from how THIS reel is made (hook, format), or ''",
  "recommendation": "which build first and why, one sentence",
  "questions": ["2 or 3 short questions you need answered before building"]}}
Check WHAT TEMPEST ALREADY HAS carefully before answering have_it (say what we have and what's missing).
Give 2 to 4 builds, best first. Only $0 options (free tiers, open source). Never copy their footage, words or brand."""

WATCH_SOURCE = "Watch the video carefully (picture, on-screen text, voice). {caption}"
HEARD_SOURCE = """You cannot see the picture this time, only:
WHAT IS SAID IN IT (speech to text): {heard}
THE POST'S OWN TITLE / CAPTION: {post}
THE OWNER'S NOTE: {note}
Work only from these; where the picture matters, ask about it in your questions."""

BUILD = """You are Diablo, chief engineer of Tempest. The owner shared reels to LEARN from. The open ones, numbered,
with your plan for each and what is ALREADY with your engineer (never queue those again):
{labs}

WHAT TEMPEST ALREADY HAS:
{capabilities}

{notes}

His message now: {answers}

Work out which reel he means (a count like "all two" or "all three" matches the reel with that many builds; if
unclear, the newest). Turn his choices into concrete work. Return JSON only:
{{"lab": the reel's number,
  "jobs": [{{"what": "one precise engineering job for Diablo's engineer: what to build, which agent gets it, inputs,
             outputs, where it plugs in (e.g. 'Add a viral-pattern skill to the research agent: ...'). Max 600 chars"}}],
  "reel_topic": "ONLY if he explicitly asked for a reel to be made: the topic, else ''",
  "owner_steps": ["things only he can do (an account, a key, a payment), else empty"],
  "reply": "one or two short sentences to him, in your voice, plain words: what you're building"}}
Usually 1-3 jobs, none that repeats work already with the engineer. Respect his standing instructions."""


def _fresh(lab: dict) -> bool:
    at = datetime.fromisoformat(lab.get("at", "2000-01-01T00:00:00+00:00"))
    return lab.get("status") in ("asking", "building") and datetime.now(timezone.utc) - at <= timedelta(days=7)


def open_labs() -> list[dict]:
    """Every reel he shared in the last 7 days that still has work in it, oldest first (one kv row each)."""
    with db.connect() as conn:
        rows = conn.execute("SELECT value FROM kv WHERE key LIKE ? ORDER BY key", (KV + ":%",)).fetchall()
        latest = db.kv_get(conn, KV)
    labs = [json.loads(v) for (v,) in rows]
    if latest and not labs:  # memory from before reels had their own rows
        labs = [json.loads(latest)]
    return [lab for lab in labs if _fresh(lab)]


def current() -> dict | None:
    """The newest open reel."""
    labs = open_labs()
    return labs[-1] if labs else None


def _lab_key(lab: dict) -> str:
    return KV + ":" + re.sub(r"\D", "", lab.get("at", ""))[:14]


def _save(lab: dict) -> None:
    with db.connect() as conn:
        db.kv_set(conn, KV, json.dumps(lab))  # the newest, for older readers
        db.kv_set(conn, _lab_key(lab), json.dumps(lab))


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


def _context() -> dict:
    from . import pa

    try:
        caps = pa.capabilities()
    except Exception:  # noqa: BLE001
        caps = pa.SYSTEMS
    return {"companies": _companies(), "capabilities": caps, "notes": pa.notes_text()}


def _learn_prompt(source: str) -> str:
    return LEARN.format(source=source, **_context())


def analyse(video: Path, caption: str = "", post: str = "") -> dict:
    """Gemini watches the video. Tries several video models (each has its own free allowance and load)."""
    data = base64.b64encode(shrink(video).read_bytes()).decode()
    extra = (f"\nThe post's own caption: {post}" if post else "") + (
        f"\nTHE OWNER'S INSTRUCTION WITH THIS REEL (he already decided: your first build must be exactly this, "
        f"adapted to Tempest; ask nothing about it): {caption}" if is_instruction(caption)
        else f"\nThe owner's note: {caption}" if caption else "")
    prompt = _learn_prompt(WATCH_SOURCE.format(caption=extra))
    models = (settings().get("reel_lab", {}) or {}).get("models") or VIDEO_MODELS
    text = llm._gemini(prompt, "You analyse short-form video for a growth team. JSON only.", models[0], 2500, True,
                       image={"mime_type": "video/mp4", "data": data}, chain=models[1:])
    return llm.extract_json(text)


def analyse_seen(video: Path, caption: str = "", post: str = "") -> dict | None:
    """Google's video model is busy: claude-video's watch picks the key frames, Whisper hears the speech, and an
    image model looks at the frames in order. None when that fails too."""
    from . import watch

    extra = (f"\nThe post's own caption: {post}" if post else "") + (
        f"\nTHE OWNER'S INSTRUCTION WITH THIS REEL (build exactly this first; ask nothing about it): {caption}"
        if is_instruction(caption) else f"\nThe owner's note: {caption}" if caption else "")
    try:
        return watch.see(video, _learn_prompt("Study the key frames and the speech below." + extra))
    except Exception as e:  # noqa: BLE001
        log.warning("Frame-by-frame look failed: %s", e)
        return None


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
    prompt = _learn_prompt(HEARD_SOURCE.format(heard=heard or "(no speech)", post=post or "(none)",
                                               note=caption or "(none)"))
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
    """Phone-first: one line per build in view; the why/how folded under each (tap to expand)."""
    e = fmt.esc
    out = ["<b>🔬 Watched it properly now</b>" if rewatched else "<b>🔬 What we can learn from this reel</b>"]
    if lab.get("watched") is False:
        out.append("<i>(From its speech and caption; Google's video eye was busy. I'll watch it later.)</i>")
    out += [str(fmt.gist(lab.get("summary", ""), 180)), "", f"💡 <b>Lesson:</b> {fmt.gist(lab.get('lesson', ''), 160)}",
            "", "<b>What we can build</b>"]
    for n, b in enumerate(lab.get("builds", [])[:4], 1):
        have = str(b.get("have_it", ""))
        out.append(f"{n}. <b>{e(b.get('name', ''))}</b> → {e(b.get('agent', ''))} ({e(b.get('company', ''))})")
        out.append(f"    Have it? {e(have[:70] + ('…' if len(have) > 70 else ''))} · {e(b.get('effort', '?'))} effort")
        out.append(str(fmt.fold("", [f"If we have it: {b.get('impact', '')}", f"How: {b.get('how', '')}",
                                     *([f"Have it? {have}"] if len(have) > 70 else [])])))
    if lab.get("content_lesson"):
        out += ["", f"🎬 <b>For our reels:</b> {fmt.gist(lab['content_lesson'], 140)}"]
    out += ["", f"⭐ <b>My pick:</b> {fmt.gist(lab.get('recommendation', ''), 160)}"]
    qs = lab.get("questions", [])[:2]
    if qs:
        out += ["", "<b>❓ Tell me</b>", *(f"{n}. {e(q)}" for n, q in enumerate(qs, 1))]
    out.append("<i>Reply in your own words, e.g. \"build 1 and 3\".</i>")
    return fmt.Html("\n".join(out))


def _short(what: str, words: int = 9) -> str:
    """A job in a few words for the phone ("Build Enzo's Open-Source AI Tool Radar: ..." -> the part before ':')."""
    head = what.split(":")[0] if ":" in what[:90] else what
    w = head.split()
    return " ".join(w[:words]) + ("…" if len(w) > words else "")


def build(answers: str) -> str:
    """Owner answered: his choices become engineer jobs (and a reel only if he asked for one)."""
    labs = open_labs()
    if not labs:
        return "I have no shared reel open right now. Send me one first, and I'll take it apart."
    from . import engineer

    queued = {j["id"]: j for j in engineer.jobs()}
    listed = []
    for n, lab in enumerate(labs, 1):
        keep = {k: lab.get(k) for k in ("summary", "builds")}
        keep["already_with_engineer"] = [queued[i]["what"][:200] for d in lab.get("builds_done") or []
                                         for i in d.get("jobs", []) if i in queued]
        listed.append(f"REEL {n} ({len(lab.get('builds') or [])} builds): " + json.dumps(keep, ensure_ascii=False)[:3000])
    ctx = _context()
    plan = llm.ask_json(BUILD.format(labs="\n\n".join(listed), answers=answers[:1500],
                                     capabilities=ctx["capabilities"], notes=ctx["notes"]), max_tokens=2500)
    try:
        lab = labs[int(plan.get("lab") or len(labs)) - 1]
    except (ValueError, TypeError, IndexError):
        lab = labs[-1]
    jobs = [str(j.get("what") or "").strip() for j in (plan.get("jobs") or []) if isinstance(j, dict)]
    jobs = [j for j in jobs if j][:3]
    made = [engineer.queue(j, "reel_lab", detail=f"From a reel the owner shared: {lab.get('summary', '')[:400]}")
            for j in jobs]
    topic = str(plan.get("reel_topic") or "").strip()[:280]
    started = None
    if topic:
        with db.connect() as conn:
            q = json.loads(db.kv_get(conn, "queue", "[]"))
            if topic not in q:
                db.kv_set(conn, "queue", json.dumps(q + [topic]))
        from .ceo import start_make_now

        started = start_make_now()
    lab["status"] = "building"
    lab["builds_done"] = (lab.get("builds_done") or []) + [
        {"answers": answers[:500], "jobs": [j["id"] for j in made], "reel": topic,
         "at": datetime.now(timezone.utc).isoformat()}]
    _save(lab)
    msg = str(plan.get("reply") or "On it.").strip()
    made = [j for j in made if j["status"] != "exists"]
    if made:
        msg += "\n\n🛠 With my engineer:\n" + "\n".join(f"#{j['id']} {_short(j['what'])}" for j in made)
        msg += "\nSafe ones ship once tests pass; risky ones come to you."
    if topic:
        msg += "\n\n🎬 Reel: " + topic + (" (started now)" if started else " (queued)")
    steps = [str(s) for s in (plan.get("owner_steps") or []) if s]
    if steps:
        msg += "\n\n👤 Your part:\n" + "\n".join(f"{n}. {s}" for n, s in enumerate(steps, 1))
    if not made and not topic and not steps:
        msg += "\n\nTell me which of the builds you want, and I'll hand it to my engineer."
    return msg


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
            lab = analyse_seen(video, caption, post)  # claude-video: key frames + speech, any vision model
            if lab:
                lab["watched"] = True
            else:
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
    lab.update(url=url or "", status="asking", at=datetime.now(timezone.utc).isoformat())
    _save(lab)
    if is_instruction(caption) and not retry:  # he said what he wants: build it, don't ask him questions
        lab["questions"] = []
        _save(lab)
        reply = build(caption)
        telegram.send(f"\U0001f52c Watched it. {str(lab.get('lesson', ''))[:220]}\n\nDoing what you asked: {caption[:200]}\n\n{reply}")
        return "building"
    telegram.send(message(lab, rewatched=retry))
    return "asked"


ACTION_WORDS = ("create", "build", "make", "add", "do ", "set up", "setup", "implement", "copy", "clone", "replicate",
                "recreate", "integrate", "put ", "turn ", "use this", "like this", "like the reel", "same as", "for our")


def is_instruction(text: str) -> bool:
    """The owner's words with a reel tell Diablo what to build (vs. a bare link or 'look at this')."""
    t = " " + " ".join(str(text or "").lower().split()) + " "
    return len(t.split()) >= 4 and any(w in t for w in ACTION_WORDS)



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
