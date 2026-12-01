"""Chiron, the distribution agent: cross-posts every Instagram reel to Facebook, Threads and Bluesky
(LinkedIn and X later, Reddit as hand-posted drafts) and pulls back basic metrics.

Flow: a reel is posted on Instagram -> tick() writes per-platform captions (one LLM call) and queues ONE
approval "chiron.crosspost" -> the owner approves in the daily digest -> each enabled, configured platform
gets the reel; results land in table `crossposts`; failures retry on later ticks (3 tries).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import db, llm, media, meta
from ..config import ROOT, settings
from ..money import ledger
from .platforms import get as platform
from .platforms import threads as threads_api
from .platforms.base import clip

log = logging.getLogger("diablo.chiron")

NAME = "Chiron"
ROLE = "Distribution: cross-posts each reel to Facebook, Threads, Bluesky (LinkedIn/X/Reddit drafts later)"

DEFAULTS = {
    "enabled": True,
    "platforms": ["facebook", "threads", "bluesky"],   # add linkedin / x / reddit to switch them on
    "auto_after_approval": False,   # True: ride on the reel's own approval, no extra digest item
    "max_attempts": 3,
    "lookback_days": 3,             # only reels posted this recently are offered (no backlog flood)
    "metrics_days": 30,
    "reddit_subreddits": ["AI_Agents", "automation", "nocode"],
    "linkedin_version": "202610",
}
PRETTY = {"facebook": "Facebook", "threads": "Threads", "bluesky": "Bluesky", "linkedin": "LinkedIn",
          "x": "X", "reddit": "Reddit"}
STYLE = {
    "facebook": "2-4 short lines, friendly, 3-5 hashtags at the end. No link (added for you).",
    "threads": "Conversational, like talking to a friend, max 400 chars, at most ONE hashtag (Threads topic). No link.",
    "bluesky": "Max 220 chars (a link is added after), plain and nerdy, 1-2 hashtags at most. No link.",
    "linkedin": "Professional first-person lesson, short paragraphs, max 1200 chars, 3 hashtags at the end. No link.",
    "x": "Max 250 chars, punchy, 1-2 hashtags, no links.",
}
LINK_IN_TEXT = {"facebook", "bluesky", "linkedin"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS crossposts (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    reel_id      INTEGER NOT NULL,
    platform     TEXT NOT NULL,
    remote_id    TEXT,
    url          TEXT,
    status       TEXT NOT NULL DEFAULT 'pending',  -- pending | waiting | posted | failed | draft
    error        TEXT,
    attempts     INTEGER DEFAULT 0,
    metrics_json TEXT,
    posted_at    TEXT,
    updated_at   TEXT,
    UNIQUE(reel_id, platform)
);
"""


def cfg() -> dict:
    return {**DEFAULTS, **(settings().get("chiron") or {})}


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _reel(reel_id: int) -> dict:
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
    if not row:
        raise KeyError(f"reel {reel_id} not found")
    return dict(row)


def _load(raw) -> dict:
    try:
        return json.loads(raw) if raw else {}
    except ValueError:
        return {}


def _sponsored(reel: dict) -> bool:
    s, p = _load(reel.get("script_json")), _load(reel.get("plan_json"))
    return bool(s.get("sponsored") or s.get("sponsor") or p.get("sponsored") or p.get("sponsor"))


def _ig(reel: dict) -> dict:
    """permalink + fresh CDN media_url/thumbnail of the IG reel (CDN urls expire, so never cached)."""
    if not reel.get("ig_media_id"):
        return {}
    try:
        return meta.get(reel["ig_media_id"], {"fields": "permalink,media_url,thumbnail_url"})
    except Exception as e:  # noqa: BLE001
        log.warning("IG media lookup failed: %s", e)
        return {}


def _link(reel: dict, ig: dict) -> str:
    try:
        from ..publish import guides
        return guides.url_for(reel["id"]) or ig.get("permalink") or ""
    except Exception:  # noqa: BLE001
        return ig.get("permalink") or ""


# ---------------------------------------------------------------- captions

def _fallback(script: dict) -> dict:
    tags = [t if t.startswith("#") else f"#{t}" for t in (script.get("hashtags") or [])][:5]
    body = script.get("caption") or script.get("hook") or script.get("title") or ""
    return {p: {"text": body.split("\n\n")[0], "hashtags": tags[:1 if p in ("threads", "bluesky", "x") else 5]}
            for p in STYLE}


def _captions(reel_id: int) -> dict:
    key = f"chiron:captions:{reel_id}"
    with db.connect() as conn:
        cached = db.kv_get(conn, key)
    if cached:
        return json.loads(cached)
    script = _load(_reel(reel_id).get("script_json"))
    wanted = [p for p in STYLE]
    prompt = (
        "You adapt an Instagram reel caption for other platforms for the account Let Agents Work "
        f"({settings().get('brand', {}).get('niche', 'AI agents')}). Voice: clear, practical, no hype, no "
        "'comment KEYWORD' calls (that only works on Instagram), no 'link in bio'.\n"
        + "\n".join(f"- {p}: {STYLE[p]}" for p in wanted)
        + f"\n\nReel title: {script.get('title')}\nHook: {script.get('hook')}\n"
        f"Instagram caption: {script.get('caption')}\nHashtags: {script.get('hashtags')}\n\n"
        'JSON: {"facebook": {"text": "...", "hashtags": ["#..."]}, "threads": {...}, ...} '
        "with hashtags kept OUT of text.")
    try:
        got = llm.ask_json(prompt, tier="fast", max_tokens=1500)
        out = {p: got[p] for p in wanted if isinstance(got.get(p), dict) and got[p].get("text")}
        if len(out) < len(wanted):
            out = {**_fallback(script), **out}
        else:
            with db.connect() as conn:
                db.kv_set(conn, key, json.dumps(out))
        return out
    except Exception as e:  # noqa: BLE001 - never block distribution on the LLM
        log.warning("Caption adaptation failed, using fallback: %s", e)
        return _fallback(script)


def adapt(reel_id: int, platform_name: str, link: str | None = None) -> dict:
    """Final caption for one platform: {"text", "hashtags", "link"} within the platform's limit."""
    reel = _reel(reel_id)
    mod = platform(platform_name)
    cap = _captions(reel_id).get(platform_name) or _fallback(_load(reel.get("script_json")))["facebook"]
    tags = " ".join(t if t.startswith("#") else f"#{t}" for t in cap.get("hashtags") or [])
    body = cap["text"].strip()
    if _sponsored(reel):
        body = "Ad · " + body
        tags = (tags + " #ad").strip()
    tail = f"\n\n▶ {link}" if link and platform_name in LINK_IN_TEXT else ""
    room = mod.LIMIT - len(tail) - (len(tags) + 2 if tags else 0)
    text = clip(body, max(room, 40)) + (f"\n\n{tags}" if tags else "") + tail
    return {"text": text[: mod.LIMIT], "hashtags": cap.get("hashtags") or [], "link": link or None}


# ---------------------------------------------------------------- posting

def _row(conn, reel_id: int, name: str) -> dict:
    conn.execute("INSERT OR IGNORE INTO crossposts (reel_id, platform, updated_at) VALUES (?,?,?)",
                 (reel_id, name, db.now()))
    return dict(conn.execute("SELECT * FROM crossposts WHERE reel_id=? AND platform=?", (reel_id, name)).fetchone())


def _set(reel_id: int, name: str, **fields) -> None:
    sets = ", ".join(f"{k}=?" for k in fields)
    with db.connect() as conn:
        conn.execute(f"UPDATE crossposts SET {sets}, updated_at=? WHERE reel_id=? AND platform=?",
                     (*fields.values(), db.now(), reel_id, name))


def _video(reel: dict) -> Path | None:
    vp = reel.get("video_path")
    if not vp:
        return None
    path = Path(vp) if Path(vp).is_absolute() else ROOT / vp
    try:
        return path if media.restore(path) else None
    except Exception as e:  # noqa: BLE001
        log.warning("Video restore failed: %s", e)
        return None


def _carousel_pdf(reel_id: int) -> Path | None:
    """Turn the reel's rendered carousel slides (extras table) into one PDF for LinkedIn."""
    try:
        with db.connect() as conn:
            row = conn.execute("SELECT paths_json FROM extras WHERE reel_id=? AND kind='carousel' "
                               "AND paths_json IS NOT NULL ORDER BY id DESC", (reel_id,)).fetchone()
        paths = [Path(p) for p in json.loads(row["paths_json"])] if row else []
        paths = [p for p in paths if p.exists() or media.restore(p)]
        if not paths:
            return None
        from PIL import Image
        out = paths[0].parent / "carousel.pdf"
        imgs = [Image.open(p).convert("RGB") for p in paths]
        imgs[0].save(out, save_all=True, append_images=imgs[1:])
        return out
    except Exception as e:  # noqa: BLE001
        log.warning("Carousel PDF skipped: %s", e)
        return None


def post_one(reel_id: int, name: str, reel: dict | None = None, ig: dict | None = None) -> dict:
    """Post one reel to one platform (idempotent: a posted row is never re-posted)."""
    c = cfg()
    with db.connect() as conn:
        ensure_tables(conn)
        row = _row(conn, reel_id, name)
    if row["status"] in ("posted", "draft"):
        return row
    mod = platform(name)
    if name not in c["platforms"]:
        _set(reel_id, name, status="waiting", error="disabled in settings (chiron.platforms)")
        return {**row, "status": "waiting"}
    if missing := mod.missing():
        _set(reel_id, name, status="waiting", error="waiting for " + ", ".join(missing))
        return {**row, "status": "waiting"}
    if getattr(mod, "DRAFT_ONLY", False):
        _set(reel_id, name, status="waiting", error="draft-only platform")
        return {**row, "status": "waiting"}
    reel = reel or _reel(reel_id)
    ig = ig if ig is not None else _ig(reel)
    link = _link(reel, ig)
    script = _load(reel.get("script_json"))
    ctx = {"reel_id": reel_id, "link": link, "video_url": ig.get("media_url"), "thumb_url": ig.get("thumbnail_url"),
           "title": script.get("title") or f"Reel #{reel_id}", "description": script.get("hook") or "",
           "pdf": _carousel_pdf(reel_id) if name == "linkedin" else None}
    text = adapt(reel_id, name, link)["text"]
    try:
        res = mod.post(_video(reel), text, ctx)
    except Exception as e:  # noqa: BLE001 - record, retry on a later tick
        _set(reel_id, name, status="failed", error=str(e)[:500], attempts=row["attempts"] + 1)
        return {**row, "status": "failed", "error": str(e)}
    _set(reel_id, name, status="posted", remote_id=res.get("remote_id"), url=res.get("url"),
         error=res.get("note"), attempts=row["attempts"] + 1, posted_at=db.now())
    return {**row, **res, "status": "posted"}


@ledger.register_action("chiron.crosspost")
def crosspost(payload: dict) -> dict:
    """Approved: post the reel to every listed platform. Never raises for one platform's failure."""
    reel_id = int(payload["reel_id"])
    reel = _reel(reel_id)
    ig = _ig(reel)
    return {p: post_one(reel_id, p, reel, ig)["status"] for p in payload.get("platforms") or cfg()["platforms"]
            if p != "reddit"}


@ledger.register_action("chiron.reddit_draft")
def reddit_draft(payload: dict) -> None:
    """The owner posts the drafts by hand; approving just marks them handed over."""
    reel_id = int(payload["reel_id"])
    with db.connect() as conn:
        ensure_tables(conn)
        _row(conn, reel_id, "reddit")
    _set(reel_id, "reddit", status="draft", error=None, posted_at=db.now(),
         url=", ".join(f"r/{d['subreddit']}" for d in payload.get("drafts", [])))


class _NotYet(Exception):
    """No platform is connected yet; the reel is tried again on a later tick."""


def _queue(reel: dict) -> list[str]:
    c, rid = cfg(), reel["id"]
    plats = [p for p in c["platforms"] if p != "reddit"]
    lines = []
    if plats and all(platform(p).missing() for p in plats) and "reddit" not in c["platforms"]:
        raise _NotYet  # nothing connected yet: ask later instead of queuing a cross-post that can't run
    if plats:
        if c["auto_after_approval"]:
            res = crosspost({"reel_id": rid, "platforms": plats})
            lines.append(f"Chiron: reel #{rid} → " + ", ".join(f"{PRETTY[p]} {s}" for p, s in res.items()))
        else:
            ig = _ig(reel)
            link = _link(reel, ig)
            detail = "\n\n".join(f"— {PRETTY[p]}{'' if not platform(p).missing() else ' (waiting for ' + ', '.join(platform(p).missing()) + ')'}:\n"
                                 f"{adapt(rid, p, link)['text']}" for p in plats)
            ledger.queue_approval("chiron", "chiron.crosspost",
                                  f"Cross-post reel #{rid} to " + ", ".join(PRETTY[p] for p in plats),
                                  detail, {"reel_id": rid, "platforms": plats})
            lines.append(f"Chiron: queued cross-post of reel #{rid}")
    if "reddit" in c["platforms"]:
        from .platforms import reddit
        drafts = reddit.drafts(_load(reel.get("script_json")), c["reddit_subreddits"], _link(reel, {}))
        detail = "Post these yourself (Diablo never posts to Reddit). Check each sub's rules first.\n\n" + "\n\n".join(
            f"r/{d['subreddit']}\nTITLE: {d['title']}\n\n{d['body']}" for d in drafts)
        ledger.queue_approval("chiron", "chiron.reddit_draft",
                              f"Reddit drafts for reel #{rid} (" + ", ".join(f"r/{d['subreddit']}" for d in drafts) + ")",
                              detail, {"reel_id": rid, "drafts": drafts})
    return lines


def _retry() -> list[str]:
    c, lines = cfg(), []
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM crossposts WHERE status IN ('failed','waiting','pending') AND attempts < ?",
            (c["max_attempts"],))]
    for r in rows:
        mod = platform(r["platform"])
        if r["platform"] not in c["platforms"] or mod.missing() or getattr(mod, "DRAFT_ONLY", False):
            continue
        st = post_one(r["reel_id"], r["platform"])["status"]
        lines.append(f"Chiron: retry reel #{r['reel_id']} on {PRETTY[r['platform']]}: {st}")
    return lines


def retry_failed() -> list[str]:
    """Owner-approved one-off (manual job `crosspost-retry`): give failed cross-posts a fresh set of
    attempts. Facebook needs the video file itself, so a reel whose file was never saved is set aside."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute("SELECT reel_id, platform FROM crossposts WHERE status='failed'")]
    lines = []
    for r in rows:
        if r["platform"] == "facebook" and _video(_reel(r["reel_id"])) is None:
            _set(r["reel_id"], "facebook", status="skipped", error="video file was never saved; Facebook can't take it")
            lines.append(f"Chiron: reel #{r['reel_id']} on Facebook skipped (no saved video)")
            continue
        _set(r["reel_id"], r["platform"], attempts=0)
    return lines + _retry()


def collect_metrics(force: bool = False) -> int:
    """Once a day: basic metrics for recent posted cross-posts into crossposts.metrics_json."""
    today = _now().date().isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        if not force and db.kv_get(conn, "chiron:metrics_day") == today:
            return 0
        db.kv_set(conn, "chiron:metrics_day", today)
        since = (_now() - timedelta(days=cfg()["metrics_days"])).isoformat()
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM crossposts WHERE status='posted' AND remote_id IS NOT NULL AND posted_at >= ?", (since,))]
    n = 0
    for r in rows:
        mod = platform(r["platform"])
        if mod.missing():
            continue
        try:
            m = mod.metrics(r["remote_id"])
        except Exception as e:  # noqa: BLE001
            log.info("Metrics for %s %s failed: %s", r["platform"], r["remote_id"], e)
            continue
        if m:
            _set(r["reel_id"], r["platform"], metrics_json=json.dumps({**m, "at": db.now()}))
            n += 1
    return n


def tick() -> list[str]:
    c = cfg()
    if not c["enabled"]:
        return []
    lines: list[str] = []
    since = (_now() - timedelta(days=c["lookback_days"])).isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        reels = [dict(r) for r in conn.execute(
            "SELECT * FROM reels WHERE status='posted' AND ig_media_id IS NOT NULL AND posted_at >= ? ORDER BY id",
            (since,))]
        fresh = [r for r in reels if not db.kv_get(conn, f"chiron:queued:{r['id']}")]
    for r in fresh:
        try:
            lines += _queue(r)
            with db.connect() as conn:
                db.kv_set(conn, f"chiron:queued:{r['id']}", db.now())
        except _NotYet:
            continue
        except Exception as e:  # noqa: BLE001
            lines.append(f"Chiron: could not queue reel #{r['id']}: {e}")
    lines += _retry()
    if "threads" in c["platforms"] and not threads_api.missing():
        try:
            if threads_api.refresh():
                lines.append("Chiron: refreshed the Threads token (60 more days)")
        except Exception as e:  # noqa: BLE001
            lines.append(f"Chiron: Threads token refresh failed: {e}")
    try:
        if n := collect_metrics():
            lines.append(f"Chiron: metrics updated for {n} cross-post(s)")
    except Exception as e:  # noqa: BLE001
        log.warning("Chiron metrics failed: %s", e)
    return lines


# ---------------------------------------------------------------- reporting

def _waiting() -> list[str]:
    return [f"{PRETTY[p]} waiting for {', '.join(m)}" for p in cfg()["platforms"] if (m := platform(p).missing())]


def morning() -> str:
    with db.connect() as conn:
        ensure_tables(conn)
        last = conn.execute("SELECT reel_id FROM crossposts WHERE platform != 'reddit' ORDER BY reel_id DESC").fetchone()
        rows = [dict(r) for r in conn.execute("SELECT * FROM crossposts WHERE reel_id=?", (last["reel_id"],))] if last else []
    posted = [r for r in rows if r["status"] == "posted"]
    failed = [PRETTY[r["platform"]] for r in rows if r["status"] == "failed"]
    parts = [f"reel #{last['reel_id']} on {len(posted)} platform{'s' if len(posted) != 1 else ''}" if last
             else "no cross-posts yet"]
    if failed:
        parts.append("failed: " + ", ".join(failed))
    parts += _waiting()
    return "Chiron: " + " · ".join(parts)


def _metric_summary(raw) -> str:
    m = _load(raw)
    keys = ("views", "blue_reels_play_count", "likes", "like", "reposts", "repost", "replies", "reply", "shares", "comments")
    return ", ".join(f"{k}={m[k]}" for k in keys if k in m)


def sheet_tab() -> tuple[str, list[str], list[list]]:
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM crossposts ORDER BY reel_id DESC, platform LIMIT 300")]
    header = ["Reel", "Platform", "Status", "URL", "Posted at", "Tries", "Metrics", "Note"]
    return ("Cross-posts", header, [[r["reel_id"], PRETTY.get(r["platform"], r["platform"]), r["status"], r["url"] or "",
                                     r["posted_at"] or "", r["attempts"], _metric_summary(r["metrics_json"]),
                                     (r["error"] or "")[:200]] for r in rows])


FIX = {
    "META_PAGE_TOKEN": "Re-run `python -m diablo setup-meta` with a token that has pages_manage_posts (docs/integration/chiron.md)",
    "THREADS_TOKEN": "Create the Threads use case and a long-lived token (docs/integration/chiron.md, Threads)",
    "BSKY_HANDLE": "Add BSKY_HANDLE and BSKY_APP_PASSWORD secrets (docs/integration/chiron.md, Bluesky)",
    "BSKY_APP_PASSWORD": "Bluesky > Settings > Privacy and security > App passwords",
    "LINKEDIN_TOKEN": "Add the Share on LinkedIn product and an OAuth token (docs/integration/chiron.md)",
    "X_ACCESS_TOKEN": "X API is paid; leave X off unless you choose to pay",
}


def health() -> list[dict]:
    c, out = cfg(), []
    if not c["enabled"]:
        return [{"check": "Chiron", "status": "green", "detail": "off in settings", "fix": ""}]
    for p in c["platforms"]:
        mod = platform(p)
        m = mod.missing()
        if m:
            out.append({"check": f"Chiron {PRETTY[p]}", "status": "amber", "detail": "waiting for " + ", ".join(m),
                        "fix": FIX.get(m[0], "see docs/integration/chiron.md")})
        elif getattr(mod, "PAID", False):
            out.append({"check": f"Chiron {PRETTY[p]}", "status": "amber",
                        "detail": "X API is pay-per-use (~$0.015/post): breaks the $0 rule", "fix": "Remove x from chiron.platforms"})
        else:
            out.append({"check": f"Chiron {PRETTY[p]}", "status": "green", "detail": "configured", "fix": ""})
    if "threads" in c["platforms"] and not threads_api.missing():
        exp = threads_api.expires_at()
        if exp:
            left = (exp - _now()).days
            if left < 0:
                out.append({"check": "Chiron Threads token", "status": "red", "detail": "expired",
                            "fix": "Make a new long-lived Threads token and update THREADS_TOKEN"})
            elif left < 10:
                out.append({"check": "Chiron Threads token", "status": "amber", "detail": f"expires in {left} days",
                            "fix": "Check the Chiron tick log for refresh errors; else make a new THREADS_TOKEN"})
    with db.connect() as conn:
        ensure_tables(conn)
        stuck = [dict(r) for r in conn.execute("SELECT * FROM crossposts WHERE status='failed' AND attempts >= ?",
                                               (c["max_attempts"],))]
    for r in stuck:
        fix = "Check the error; approve a new cross-post or post by hand"
        err = (r["error"] or "").lower()
        if r["platform"] == "facebook" and ("permission" in err or "(#200)" in err or "code=200" in err):
            fix = "Add pages_manage_posts to the Page token (docs/integration/chiron.md, Facebook)"
        out.append({"check": f"Chiron {PRETTY[r['platform']]} reel #{r['reel_id']}", "status": "amber",
                    "detail": f"failed {r['attempts']}x: {(r['error'] or '')[:150]}", "fix": fix})
    return out


# ---------------------------------------------------------------- team bus

def on_message(msg: dict) -> dict | None:
    """Team asks: 'crosspost' {reel_id} -> queue the cross-post approval for a posted reel now (no waiting)."""
    if msg.get("kind") not in ("request", "handoff"):
        return None
    subj, p = (msg.get("subject") or "").lower(), msg.get("payload") or {}
    if "crosspost" in subj or "cross-post" in subj:
        if not str(p.get("reel_id", "")).isdigit():
            return {"text": "Send payload {\"reel_id\": <id>}."}
        rid = int(p["reel_id"])
        with db.connect() as conn:
            ensure_tables(conn)
            if db.kv_get(conn, f"chiron:queued:{rid}"):
                return {"text": f"Reel #{rid} is already queued for cross-posting.", "queued": False}
        try:
            reel = _reel(rid)
        except KeyError:
            return {"text": f"No reel #{rid}.", "queued": False}
        if reel.get("status") != "posted":
            return {"text": f"Reel #{rid} isn't posted yet; I cross-post it after it goes live.", "queued": False}
        try:
            lines = _queue(reel)
        except _NotYet:
            return {"text": "No cross-post platform is connected yet (see the owner checklist).", "queued": False}
        with db.connect() as conn:
            db.kv_set(conn, f"chiron:queued:{rid}", db.now())
        return {"text": "; ".join(lines) or f"Reel #{rid} handled.", "queued": True}
    return {"text": "Chiron can answer: 'crosspost' {reel_id}."}
