"""Veyron, the long-form agent: one 6-10 minute YouTube deep-dive a week, built from what already works.

Flow (table `longform`, one row per video):
  topic     -> once a week: pick the best reel/guide topic, ask huayra "seo youtube" for keyword/title/tags
  planned   -> one ask_json writes the outline: titles, 6-10 chapters (scenes = narration + motion visual), description
  producing -> each run renders chapters (Kokoro voice + Remotion LongForm 1920x1080) until
               veyron.max_render_minutes_per_run is used up; finished chapters go to the media store, so the
               next run resumes where this one stopped
  awaiting_approval -> joined with ffmpeg, thumbnail made, ONE approval "veyron.publish" queued
  posted    -> uploaded to YouTube (chapters in the description), chiron asked for a teaser, 2-3 chapters
               sent to diablo as "make reel" (Shorts/Reels candidates; they go through the normal approval)
"""
from __future__ import annotations

import json
import logging
import shutil
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import bus, db, llm, media
from ..config import ROOT, settings
from ..money import ledger

log = logging.getLogger("diablo.veyron")

NAME = "Veyron"
ROLE = "Long-form: one 6-10 min YouTube deep-dive a week from the best reels, chapters, thumbnail, Shorts cut-downs"

DEFAULTS = {
    "enabled": True,
    "max_render_minutes_per_run": 25,   # wall-clock budget for chapter renders in one run
    "produce_every_hours": 20,          # at most one render session a day (GitHub Actions minutes)
    "monthly_render_minutes": 400,      # amber in health above this
    "chapters_min": 6,
    "chapters_max": 10,
    "target_minutes": 8,
    "theme": "light",
    "intro_seconds": 1.6,               # chapter title card before the narration
    "huayra_wait_hours": 20,            # wait this long for SEO titles before writing the outline alone
    "clips": 3,                         # chapters sent to diablo as Shorts/Reels candidates
    "crf": 23,
    "concurrency": None,                # Remotion --concurrency (None = Remotion default)
    "entry": "src/longform/entry.ts",
    "speed_guess": 9.0,                 # seconds of video per render minute before one was measured
    "privacy": None,                    # None = youtube.privacy
    "instagram": True,                  # also post it to the Instagram feed (owner, 2 Dec; API allows up to 15 min)
}
RENDERS = ROOT / "renders" / "longform"
SCHEMA = """
CREATE TABLE IF NOT EXISTS longform (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    week          TEXT NOT NULL,
    topic         TEXT NOT NULL,
    source        TEXT,                 -- where the topic came from (reel #id / owner / fallback)
    status        TEXT NOT NULL DEFAULT 'topic',  -- topic | planned | producing | awaiting_approval | posted | rejected | failed
    seo_json      TEXT,                 -- huayra's answer (titles / keywords)
    huayra_msg    INTEGER,
    outline_json  TEXT,
    chapters_json TEXT,                 -- [{path, seconds, render_s}] per rendered chapter (null = to do)
    video_path    TEXT,
    thumb_path    TEXT,
    seconds       REAL,
    render_s      REAL DEFAULT 0,       -- total render wall time
    approval_id   INTEGER,
    yt_video_id   TEXT,
    error         TEXT,
    created_at    TEXT,
    updated_at    TEXT,
    UNIQUE(week)
);
"""


def cfg() -> dict:
    return {**DEFAULTS, **(settings().get("veyron") or {})}


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _week(d: datetime | None = None) -> str:
    y, w, _ = (d or _now()).isocalendar()
    return f"{y}-W{w:02d}"


def _load(raw, default=None):
    if not raw:
        return default
    try:
        return json.loads(raw) if isinstance(raw, str) else raw
    except ValueError:
        return default


def _row(conn, lf_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM longform WHERE id=?", (lf_id,)).fetchone()
    return dict(r) if r else None


def _set(lf_id: int, **fields) -> None:
    fields["updated_at"] = db.now()
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute(f"UPDATE longform SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?", (*fields.values(), lf_id))


def mmss(seconds: float) -> str:
    s = int(round(seconds or 0))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


# ---------------------------------------------------------------- 1. topic + outline

def candidates(limit: int = 6) -> list[dict]:
    """Best posted reels (by revenue, then views), each {reel_id, title, keyword, views}."""
    try:
        from ..money import senna

        rows = senna.per_reel()
        rows.sort(key=lambda r: (-(r.get("revenue_inr") or 0), -(r.get("leads") or 0), -(r.get("views") or 0)))
        return [{"reel_id": r["reel_id"], "title": r["title"], "keyword": r["keyword"], "views": r["views"]}
                for r in rows if r.get("title")][:limit]
    except Exception as e:  # noqa: BLE001 - senna is optional
        log.info("senna.per_reel unavailable (%s); using reel insights", e)
    out = []
    with db.connect() as conn:
        for r in conn.execute("SELECT id, keyword, script_json, insights_json FROM reels WHERE status='posted'"):
            ins, script = _load(r["insights_json"], {}), _load(r["script_json"], {})
            if script.get("title"):
                out.append({"reel_id": r["id"], "title": script["title"], "keyword": r["keyword"] or "",
                            "views": int(ins.get("views") or 0)})
    out.sort(key=lambda x: -x["views"])
    return out[:limit]


def _guides(limit: int = 5) -> list[str]:
    from ..config import GUIDES_DIR

    try:
        files = sorted(Path(GUIDES_DIR).glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
        return [f.read_text(encoding="utf-8").splitlines()[0].lstrip("# ").strip() for f in files if f.stat().st_size]
    except OSError:
        return []


def plan_week(force: bool = False) -> dict | None:
    """Once per ISO week: pick the topic, create the row and ask huayra for SEO titles. Returns the row."""
    week = _week()
    with db.connect() as conn:
        ensure_tables(conn)
        if not force and conn.execute("SELECT 1 FROM longform WHERE week=?", (week,)).fetchone():
            return None
        busy = conn.execute("SELECT id FROM longform WHERE status IN ('topic','planned','producing')").fetchone()
        if busy and not force:
            return None  # finish the current video first
        owner_topic = db.kv_get(conn, "veyron:next_topic")
    cands = candidates()
    if owner_topic:
        topic, source = owner_topic, "asked"
    elif cands:
        topic, source = cands[0]["title"], f"reel #{cands[0]['reel_id']}"
    else:
        topic, source = f"Build your first AI agent: {settings()['brand']['niche']}", "fallback"
    with db.connect() as conn:
        cur = conn.execute("INSERT OR REPLACE INTO longform (week, topic, source, status, created_at, updated_at)"
                           " VALUES (?,?,?,?,?,?)", (week, topic, source, "topic", db.now(), db.now()))
        lf_id = cur.lastrowid
        db.kv_set(conn, "veyron:next_topic", "")
    # huayra answers "seo youtube" with {keyword, title, description, tags, hashtags} (no LLM call on its side)
    msg = bus.post("veyron", "huayra", "seo youtube", f"YouTube long-form deep-dive about: {topic}",
                   {"title": topic, "script": {"title": topic, "hook": topic}, "format": "youtube_long",
                    "longform_id": lf_id})
    _set(lf_id, huayra_msg=msg)
    with db.connect() as conn:
        return _row(conn, lf_id)


OUTLINE_PROMPT = """You write long-form YouTube videos for "{brand}" (@LetAgentsWork): {niche}.
Audience: {audience}
Voice: {voice}

Make ONE deep-dive video (about {minutes} minutes) on this topic, a full practical walkthrough:
TOPIC: {topic}

What already works on our Instagram (best first): {winners}
Recent free guides: {guides}
SEO input from our SEO agent (may be empty): {seo}

Rules:
- {cmin}-{cmax} chapters. Each chapter 40-90 seconds spoken = 100-220 words, split into 3-5 scenes.
- Chapter 1 is the hook + what they will build (no "hey guys", no channel intro). Last chapter: recap + one clear next step
  (comment the keyword "{keyword}" on Instagram @{ig} for the free guide, subscribe for the next build).
- Only true, checkable claims. Name real tools; show real steps; say what is free.
- Each scene: "narration" (25-55 words, spoken), "accent" (1-2 words from the narration to highlight), "visual" (ONE spec below).
{catalog}

Return JSON:
{{"topic": str, "title_options": [3-5 titles, max 70 chars, keyword first, no clickbait lies],
 "keywords": [5-8 search phrases], "tags": [10-15 YouTube tags],
 "description": "2 short paragraphs for YouTube (no timestamps, no hashtags; they are added for you)",
 "thumbnail_text": "max 4 punchy words", "thumbnail_accent": "one word of thumbnail_text",
 "chapters": [{{"title": "max 40 chars", "scenes": [{{"narration": str, "accent": [str], "visual": {{...}}}}]}}],
 "clip_chapters": [2-3 chapter numbers (1-based) that work alone as a <60s Short]}}"""


def write_outline(row: dict) -> dict:
    """One LLM call -> cleaned outline. Raises ValueError when the answer is unusable."""
    from ..production import motion

    c, s = cfg(), settings()
    seo = _load(row.get("seo_json"), {}) or {}
    winners = "; ".join(f"{x['title']} ({x['views']} views)" for x in candidates()) or "none yet"
    keyword = (s.get("content", {}).get("keyword_pool") or ["GUIDE"])[0]
    prompt = OUTLINE_PROMPT.format(
        brand=s["brand"]["name"], niche=s["brand"]["niche"], audience=s["brand"]["audience"].strip(),
        voice=s["brand"]["voice"].strip(), minutes=c["target_minutes"], topic=row["topic"], winners=winners,
        guides="; ".join(_guides()) or "none", seo=json.dumps(seo)[:1500], cmin=c["chapters_min"],
        cmax=c["chapters_max"], keyword=keyword, ig=s["brand"]["instagram"], catalog=motion.CATALOG)
    raw = llm.ask_json(prompt, tier="smart", max_tokens=16000)
    return clean_outline(raw, keyword, c["chapters_max"], seo)


def clean_outline(raw: dict, keyword: str, max_chapters: int = 10, seo: dict | None = None) -> dict:
    """Validate the LLM outline: chapters with scenes that have narration and a visual the renderer knows."""
    from ..production import motion

    if not isinstance(raw, dict):
        raise ValueError("outline is not an object")
    chapters = []
    for ch in (raw.get("chapters") or [])[:max_chapters]:
        scenes = [sc for sc in (ch.get("scenes") or []) if isinstance(sc, dict) and str(sc.get("narration") or "").strip()]
        if not scenes:
            continue
        chapters.append({"title": str(ch.get("title") or f"Part {len(chapters) + 1}")[:60],
                         "scenes": [{"narration": str(sc["narration"]).strip(),
                                     "accent": [str(a) for a in (sc.get("accent") or [])][:2],
                                     "visual": sc.get("visual")} for sc in scenes[:6]]})
    if len(chapters) < 3:
        raise ValueError(f"outline has {len(chapters)} usable chapters")
    for i, ch in enumerate(chapters):  # visuals: known types only, CTA only on the very last scene
        last_ch = i == len(chapters) - 1
        for k, sc in enumerate(ch["scenes"]):
            sc["visual"] = motion.clean_visual(sc["visual"], keyword, last_ch and k == len(ch["scenes"]) - 1)
    seo = seo or {}
    titles = [str(t)[:100] for t in (raw.get("title_options") or []) if t]  # the LLM saw huayra's keyword
    titles += [str(t)[:100] for t in [seo.get("title"), *(seo.get("title_options") or [])] if t]
    titles = list(dict.fromkeys(t.strip() for t in titles if t.strip())) or [raw.get("topic") or chapters[0]["title"]]
    seo_kw = [seo["keyword"]] if seo.get("keyword") else []
    tags = list(dict.fromkeys([*seo_kw, *(seo.get("tags") or []), *(raw.get("tags") or []), *(seo.get("keywords") or [])]))
    clips = [int(n) for n in (raw.get("clip_chapters") or []) if str(n).isdigit() and 1 <= int(n) <= len(chapters)]
    words = sum(len(sc["narration"].split()) for ch in chapters for sc in ch["scenes"])
    return {"topic": raw.get("topic") or titles[0], "title": titles[0], "title_options": titles[:5],
            "keywords": list(dict.fromkeys(str(k) for k in [*seo_kw, *(raw.get("keywords") or seo.get("keywords") or [])]))[:8],
            "tags": [str(t) for t in tags][:20], "description": str(raw.get("description") or "").strip(),
            "thumbnail_text": str(raw.get("thumbnail_text") or titles[0])[:40],
            "thumbnail_accent": str(raw.get("thumbnail_accent") or ""), "keyword": keyword,
            "chapters": chapters, "clip_chapters": clips, "words": words,
            "est_seconds": round(words / 2.6 + len(chapters) * cfg()["intro_seconds"], 1)}


def maybe_outline(row: dict) -> list[str]:
    """Write the outline once huayra answered, or after waiting huayra_wait_hours."""
    created = datetime.fromisoformat(row["created_at"])
    waited = _now() - created >= timedelta(hours=cfg()["huayra_wait_hours"])
    if not row.get("seo_json") and not waited:
        return []
    try:
        outline = write_outline(row)
    except Exception as e:  # noqa: BLE001
        _set(row["id"], error=f"outline: {e}"[:500])
        return [f"Veyron: outline failed ({e}); retrying next check"]
    _set(row["id"], outline_json=db.to_json(outline), chapters_json=json.dumps([None] * len(outline["chapters"])),
         status="producing", error=None)
    return [f"Veyron: outlined '{outline['title']}' ({len(outline['chapters'])} chapters, ~{mmss(outline['est_seconds'])})"]


# ---------------------------------------------------------------- 2. production (resumable)

def speed() -> float:
    """Measured seconds of video per render minute (moving average), or the guess."""
    with db.connect() as conn:
        v = db.kv_get(conn, "veyron:speed")
    return float(v) if v else float(cfg()["speed_guess"])


def _record_speed(seconds: float, render_s: float) -> None:
    if render_s <= 0:
        return
    new = seconds / (render_s / 60)
    with db.connect() as conn:
        old = db.kv_get(conn, "veyron:speed")
        db.kv_set(conn, "veyron:speed", f"{(0.6 * float(old) + 0.4 * new) if old else new:.2f}")


def _chapter_seconds_estimate(ch: dict) -> float:
    return sum(len(sc["narration"].split()) for sc in ch["scenes"]) / 2.6 + cfg()["intro_seconds"]


def produce(lf_id: int, budget_minutes: float | None = None, render_fn=None, bundle_fn=None) -> list[str]:
    """Render as many missing chapters as fit in the budget; when all exist, join + thumbnail + queue approval."""
    from .veyron_parts import studio

    c = cfg()
    budget = float(budget_minutes if budget_minutes is not None else c["max_render_minutes_per_run"]) * 60
    with db.connect() as conn:
        ensure_tables(conn)
        row = _row(conn, lf_id)
    outline = _load(row["outline_json"], {})
    chapters = outline["chapters"]
    state = _load(row["chapters_json"], None) or [None] * len(chapters)
    work = RENDERS / f"lf-{lf_id:03d}"
    work.mkdir(parents=True, exist_ok=True)
    for i, st in enumerate(state):  # a fresh server: fetch finished chapters back, else redo them
        if st and not media.restore(st["path"]):
            state[i] = None
    todo = [i for i, st in enumerate(state) if not st]
    lines, t0, done_now, bundle = [], time.monotonic(), 0, None
    total_render = float(row.get("render_s") or 0)
    render_fn = render_fn or studio.render_chapter
    for i in todo:
        est = _chapter_seconds_estimate(chapters[i]) / speed() * 60
        used = time.monotonic() - t0
        if done_now and used + est > budget:
            break
        try:
            if bundle is None and render_fn is studio.render_chapter:
                bundle = (bundle_fn or studio.make_bundle)(work / "bundle", c["entry"])
            res = render_fn(chapters[i], i, len(chapters), outline.get("keyword", ""), work / f"ch-{i + 1:02d}",
                            theme=c["theme"], intro=c["intro_seconds"], last_chapter=i == len(chapters) - 1,
                            crf=c["crf"], concurrency=c["concurrency"], entry=c["entry"], bundle=bundle)
        except Exception as e:  # noqa: BLE001
            _set(lf_id, chapters_json=json.dumps(state), error=f"chapter {i + 1}: {e}"[:500])
            lines.append(f"Veyron: chapter {i + 1} render failed: {str(e)[:160]}")
            break
        media.put(res["path"])
        state[i] = res
        done_now += 1
        _record_speed(res["seconds"], res["render_s"])
        total_render += res["render_s"]
        _set(lf_id, chapters_json=json.dumps(state), render_s=total_render)
    if bundle:
        shutil.rmtree(bundle, ignore_errors=True)
    left = sum(1 for st in state if not st)
    if done_now:
        lines.append(f"Veyron: rendered {done_now} chapter(s) of '{outline['title']}' ({len(chapters) - left}/{len(chapters)})")
    if left == 0:
        lines += finish(lf_id)
    return lines


def chapter_starts(state: list[dict]) -> list[float]:
    out, t = [], 0.0
    for st in state:
        out.append(t)
        t += float(st["seconds"])
    return out


def youtube_description(outline: dict, state: list[dict]) -> str:
    """Description + chapter timestamps (first at 0:00, >= 3 chapters, each >= 10 s: YouTube's chapter rules)."""
    s = settings()
    stamps = "\n".join(f"{mmss(t)} {ch['title']}" for t, ch in zip(chapter_starts(state), outline["chapters"]))
    tags = " ".join("#" + "".join(w.capitalize() for w in str(k).split())[:30] for k in (outline.get("keywords") or [])[:3])
    keyword = outline.get("keyword") or "GUIDE"
    parts = [outline.get("description") or outline["title"], "Chapters:\n" + stamps,
             f'Free guide: comment "{keyword}" on any reel on Instagram @{s["brand"]["instagram"]}.', tags]
    return "\n\n".join(p for p in parts if p).strip()


def finish(lf_id: int, concat_fn=None, thumb_fn=None) -> list[str]:
    """Join the chapters, make the thumbnail, queue the owner's approval."""
    from .veyron_parts import studio

    with db.connect() as conn:
        row = _row(conn, lf_id)
    outline, state = _load(row["outline_json"], {}), _load(row["chapters_json"], [])
    work = RENDERS / f"lf-{lf_id:03d}"
    video = (concat_fn or studio.concat)([Path(st["path"]) for st in state], work / "longform.mp4")
    thumb = (thumb_fn or studio.thumbnail)(outline["thumbnail_text"], outline.get("thumbnail_accent", ""),
                                           work / "thumb.jpg", theme=cfg()["theme"])
    media.put(video)
    media.put(thumb)
    seconds = round(sum(float(st["seconds"]) for st in state), 1)
    desc = youtube_description(outline, state)
    detail = (f"{outline['title']}  ({mmss(seconds)}, {len(state)} chapters)\nOther titles: "
              + " | ".join(outline["title_options"][1:]) + "\n\nOutline:\n"
              + "\n".join(f"{i + 1}. {ch['title']}: " + " ".join(sc["narration"] for sc in ch["scenes"])[:160]
                          for i, ch in enumerate(outline["chapters"]))
              + f"\n\nDescription:\n{desc}\n\nThumbnail: {outline['thumbnail_text']}")
    aid = ledger.queue_approval("veyron", "veyron.publish", f"Publish long video '{outline['title']}' ({mmss(seconds)})",
                                detail[:3900], {"longform_id": lf_id})
    _set(lf_id, video_path=str(video), thumb_path=str(thumb), seconds=seconds, status="awaiting_approval",
         approval_id=aid, error=None)
    return [f"Veyron: '{outline['title']}' ready ({mmss(seconds)}), waiting for your approval"]


# ---------------------------------------------------------------- 3. publish (on approval)

def upload_long(video_path: str, title: str, description: str, tags: list[str], privacy: str = "public") -> str:
    """Resumable upload of a regular (non-Short) video with the helpers in diablo.publish.youtube."""
    import mimetypes
    import os

    from ..publish import youtube as yt

    yc = settings().get("youtube") or {}
    metadata = {
        "snippet": {"title": yt.shorts_title(title), "description": yt._limit_bytes(yt._clean(description)),
                    "tags": yt._tags(tags), "categoryId": str(yc.get("category_id", yt.CATEGORY_SCIENCE_TECH)),
                    "defaultLanguage": "en", "defaultAudioLanguage": "en"},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": False, "embeddable": True,
                   "containsSyntheticMedia": True},  # AI voice: YouTube asks creators to disclose realistic synthetic media
    }
    size = os.path.getsize(video_path)
    mime = mimetypes.guess_type(video_path)[0] or "video/mp4"
    for attempt in range(2):
        session = yt._start_session(size, mime, metadata)
        try:
            return yt._send(session, video_path, size, mime, yt.CHUNK)["id"]
        except yt.YouTubeError as e:
            if e.status == 404 and attempt == 0:
                continue
            raise
    raise RuntimeError("upload did not finish")


@ledger.register_action("veyron.publish")
def publish(payload: dict, upload_fn=None) -> dict:
    """Approved: upload to YouTube, set the thumbnail (needs a verified channel), ask chiron for a teaser,
    send the clip chapters to diablo as "make reel"."""
    from ..publish import youtube as yt

    lf_id = int(payload["longform_id"])
    with db.connect() as conn:
        ensure_tables(conn)
        row = _row(conn, lf_id)
    if not row or row["status"] == "posted":
        return {"skipped": True}
    if not media.restore(row["video_path"]):
        raise RuntimeError(f"video file missing: {row['video_path']}")
    media.restore(row["thumb_path"])
    outline, state = _load(row["outline_json"], {}), _load(row["chapters_json"], [])
    c = cfg()
    privacy = c["privacy"] or (settings().get("youtube") or {}).get("privacy", "public")
    desc = youtube_description(outline, state)
    tags = [*outline.get("tags", []), "AI agents", "AI automation", "Let Agents Work"]
    vid = (upload_fn or upload_long)(row["video_path"], outline["title"], desc, tags, privacy)
    _set(lf_id, yt_video_id=vid, status="posted")
    thumb_ok = False
    try:
        thumb_ok = bool(row["thumb_path"]) and Path(row["thumb_path"]).exists() and yt.set_thumbnail(vid, row["thumb_path"])
    except Exception as e:  # noqa: BLE001 - never lose the upload over a thumbnail
        log.warning("Thumbnail failed: %s", e)
    if not thumb_ok:
        _set(lf_id, error="thumbnail not set (verify the channel by phone, then upload thumb.jpg in Studio)")
    url = f"https://youtu.be/{vid}"
    bus.post("veyron", "chiron", "cross-post teaser", f"New long video: {outline['title']} {url}",
             {"url": url, "title": outline["title"], "youtube_id": vid, "thumbnail": row["thumb_path"],
              "description": (outline.get("description") or "")[:600], "kind": "longform_teaser"})
    clips = send_clips(lf_id, outline, url)
    if c["instagram"]:
        try:
            from ..publish import instagram

            instagram.publish_reel(str(fit_for_instagram(Path(row["video_path"]))),
                                   f"{outline['title']}\n\nFull walkthrough on YouTube @LetAgentsWork")
            from .. import telegram

            telegram.send(f"📺 The long video is on Instagram too: {outline['title']}")
        except Exception as e:  # noqa: BLE001
            log.warning("Instagram long video failed: %s", e)
            from .. import telegram

            telegram.send(f"⚠️ The long video went to YouTube, but Instagram refused it: {str(e)[:200]}")
    return {"youtube_id": vid, "thumbnail": thumb_ok, "clips": clips}


def fit_for_instagram(video: Path, limit_mb: int = 290) -> Path:
    """Instagram takes up to 300 MB: a bigger file is re-encoded to fit (same length, lower bitrate)."""
    import subprocess

    if video.stat().st_size <= limit_mb * 1e6:
        return video
    from ..production.music import _seconds

    kbps = int(limit_mb * 8000 / max(1.0, _seconds(video))) - 200  # leave room for the sound
    out = video.with_name(video.stem + "-ig.mp4")
    subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-c:v", "libx264", "-b:v", f"{kbps}k",
                    "-maxrate", f"{kbps}k", "-bufsize", f"{2 * kbps}k", "-c:a", "aac", "-b:a", "160k", str(out)], check=True)
    return out


def send_clips(lf_id: int, outline: dict, url: str = "") -> int:
    """Ask diablo to make 2-3 vertical reels from the strongest chapters (normal reel pipeline + approval)."""
    n = len(outline["chapters"])
    picks = outline.get("clip_chapters") or []
    if not picks:  # evenly spread, skipping the intro and the recap
        mid = list(range(2, n)) or list(range(1, n + 1))
        picks = [mid[int(k * len(mid) / cfg()["clips"])] for k in range(min(cfg()["clips"], len(mid)))]
    sent = 0
    for num in list(dict.fromkeys(picks))[: cfg()["clips"]]:
        ch = outline["chapters"][num - 1]
        bus.post("veyron", "diablo", "make reel", f"Short from long video chapter {num}: {ch['title']}",
                 {"topic": f"{ch['title']} ({outline['title']})", "source": "longform", "chapter": num,
                  "longform_id": lf_id, "youtube_url": url,
                  "notes": " ".join(sc["narration"] for sc in ch["scenes"])[:1500]})
        sent += 1
    return sent


# ---------------------------------------------------------------- contract

def _active() -> dict | None:
    with db.connect() as conn:
        ensure_tables(conn)
        r = conn.execute("SELECT * FROM longform WHERE status IN ('topic','producing') ORDER BY id LIMIT 1").fetchone()
        return dict(r) if r else None


def _sync_approval() -> None:
    """Mirror a rejected approval onto the row."""
    with db.connect() as conn:
        ensure_tables(conn)
        ledger.ensure_tables(conn)
        for r in conn.execute("SELECT l.id FROM longform l JOIN approvals a ON a.id=l.approval_id"
                              " WHERE l.status='awaiting_approval' AND a.status='rejected'").fetchall():
            conn.execute("UPDATE longform SET status='rejected', updated_at=? WHERE id=?", (db.now(), r["id"]))


def _due_to_render() -> bool:
    with db.connect() as conn:
        last = db.kv_get(conn, "veyron:last_render")
    if not last:
        return True
    return _now() - datetime.fromisoformat(last) >= timedelta(hours=cfg()["produce_every_hours"])


def tick() -> list[str]:
    c = cfg()
    if not c["enabled"]:
        return []
    lines: list[str] = []
    _sync_approval()
    try:
        row = plan_week()
        if row:
            lines.append(f"Veyron: this week's long video: '{row['topic']}' (asked huayra for titles)")
    except Exception as e:  # noqa: BLE001
        lines.append(f"Veyron: planning failed: {e}")
    row = _active()
    if row and row["status"] == "topic":
        lines += maybe_outline(row)
        row = _active()
    if row and row["status"] == "producing" and _due_to_render():
        with db.connect() as conn:
            db.kv_set(conn, "veyron:last_render", _now().isoformat())
        try:
            lines += produce(row["id"])
        except Exception as e:  # noqa: BLE001
            _set(row["id"], error=str(e)[:500])
            lines.append(f"Veyron: production failed: {str(e)[:200]}")
    return lines


def on_message(msg: dict) -> dict | None:
    """Requests: "long video idea" (payload.topic sets next week's topic), "status". Replies from huayra = SEO input."""
    subj = (msg.get("subject") or "").lower()
    payload = msg.get("payload") or {}
    if msg.get("kind") == "reply":
        if msg.get("sender") == "huayra":
            with db.connect() as conn:
                ensure_tables(conn)
                r = (conn.execute("SELECT id FROM longform WHERE huayra_msg=?", (msg.get("parent_id") or -1,)).fetchone()
                     or conn.execute("SELECT id FROM longform WHERE status='topic' ORDER BY id DESC LIMIT 1").fetchone())
            if r:
                _set(r["id"], seo_json=db.to_json({k: v for k, v in payload.items() if k != "text"} or {"text": msg.get("body")}))
        return None
    if "long video" in subj or "longform" in subj or "long-form" in subj:
        topic = str(payload.get("topic") or "").strip()
        if topic:
            with db.connect() as conn:
                db.kv_set(conn, "veyron:next_topic", topic[:200])
            return {"text": f"Veyron: '{topic[:80]}' is next week's long video.", "topic": topic}
        ideas = candidates(3)
        return {"text": "Veyron long-video ideas: " + ("; ".join(x["title"] for x in ideas) or "no posted reels yet"),
                "ideas": ideas}
    if "status" in subj:
        return {"text": status_line()}
    return None


def status_line() -> str:
    with db.connect() as conn:
        ensure_tables(conn)
        r = conn.execute("SELECT * FROM longform ORDER BY id DESC LIMIT 1").fetchone()
    if not r:
        return "Veyron: no long video yet"
    r = dict(r)
    outline = _load(r["outline_json"], {}) or {}
    title = outline.get("title") or r["topic"]
    if r["status"] == "producing":
        st = _load(r["chapters_json"], [])
        return f"Veyron: '{title}' rendering, {sum(1 for s in st if s)}/{len(st)} chapters"
    if r["status"] == "posted":
        return f"Veyron: '{title}' live https://youtu.be/{r['yt_video_id']}"
    if r["status"] == "awaiting_approval":
        return f"Veyron: '{title}' ({mmss(r['seconds'])}) waiting for your approval"
    return f"Veyron: '{title}' {r['status']}"


def morning() -> str:
    return status_line()


def sheet_tab() -> tuple[str, list[str], list[list]]:
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM longform ORDER BY id DESC LIMIT 100")]
    header = ["#", "Week", "Title", "Status", "Chapters", "Length", "Render min", "YouTube", "Topic from", "Note"]
    out = []
    for r in rows:
        o, st = _load(r["outline_json"], {}) or {}, _load(r["chapters_json"], []) or []
        out.append([r["id"], r["week"], o.get("title") or r["topic"], r["status"], f"{sum(1 for s in st if s)}/{len(st)}",
                    mmss(r["seconds"]) if r["seconds"] else "", round((r["render_s"] or 0) / 60, 1),
                    f"https://youtu.be/{r['yt_video_id']}" if r["yt_video_id"] else "", r["source"] or "",
                    (r["error"] or "")[:200]])
    return ("Long videos", header, out)


def health() -> list[dict]:
    c = cfg()
    if not c["enabled"]:
        return [{"check": "Veyron", "status": "green", "detail": "off in settings", "fix": ""}]
    import os

    out = []
    miss = [k for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN") if not os.environ.get(k)]
    out.append({"check": "Veyron YouTube", "status": "amber" if miss else "green",
                "detail": ("waiting for " + ", ".join(miss)) if miss else "upload configured",
                "fix": "Run python -m diablo.publish.youtube_auth and add the 3 YT_ secrets" if miss else ""})
    tools = [t for t in ("ffmpeg", "npx") if not shutil.which(t)]
    if tools:
        out.append({"check": "Veyron render tools", "status": "amber", "detail": "missing " + ", ".join(tools),
                    "fix": "Workflow needs actions/setup-node and apt-get install ffmpeg"})
    if not media.enabled():
        out.append({"check": "Veyron media store", "status": "amber", "detail": "no GITHUB_TOKEN: chapters can't resume across runs",
                    "fix": "Give the workflow GITHUB_TOKEN with contents: write"})
    month = _now().strftime("%Y-%m")
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM longform ORDER BY id DESC LIMIT 12")]
    used = sum((r["render_s"] or 0) for r in rows if (r["updated_at"] or "").startswith(month)) / 60
    out.append({"check": "Veyron render minutes", "status": "amber" if used > c["monthly_render_minutes"] else "green",
                "detail": f"{used:.0f} min this month (speed {speed():.1f}s video/min)",
                "fix": "Lower veyron.target_minutes or raise produce_every_hours" if used > c["monthly_render_minutes"] else ""})
    for r in rows[:3]:
        if r["error"] and r["status"] in ("producing", "topic", "posted"):
            out.append({"check": f"Veyron long video #{r['id']}", "status": "amber", "detail": r["error"][:200],
                        "fix": "Check the run log; it retries on the next render session" if r["status"] != "posted"
                        else "Verify the YouTube channel (youtube.com/verify) and upload thumb.jpg by hand"})
    return out
