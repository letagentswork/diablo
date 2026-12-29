"""Analytics agent and learning loop: collect insights for posted reels, score them against
our own median, learn testable lessons, and send a weekly Telegram report.

Flow (daily):  collect() -> learn()      Weekly (Sun 10:00 IST): weekly_report()
"""
from __future__ import annotations

import json
import logging
import re
import statistics
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from zoneinfo import ZoneInfo

from .. import llm, meta
from ..config import settings
from ..db import connect, kv_get, kv_set, now, to_json
from ..publish import instagram
from . import hooktest

log = logging.getLogger("diablo.analytics")

LEARN_PROMPT = """You analyse the performance of our own short videos for {brand} ({niche}).
Below are our posted reels with REAL metrics (score = views*(1+avg_watch_s/10) + 20*shares + 10*saves + 5*comments;
ratio = score / our rolling median score). Top and bottom performers are marked.

{rows}

Theme averages (light vs dark): {themes}

Lessons we already have (do not repeat them):
{existing}

Write at most 3 NEW lessons that are concrete and testable in the next reels (one variable each:
hook type or hook wording, visual types, theme, length/word count, topic, posting hour).
Rules: use ONLY the numbers above, never invent or estimate numbers. If the data does not support
a lesson, return fewer (or none). Each lesson max 30 words; evidence cites reel ids and their real numbers.
Return JSON: {{"lessons": [{{"lesson": str, "evidence": str, "example_reel_id": int}}]}}"""


def _cfg() -> dict:
    return settings().get("analytics", {})


def ensure_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS metrics_history (
               id INTEGER PRIMARY KEY AUTOINCREMENT,
               reel_id INTEGER NOT NULL,
               platform TEXT NOT NULL,     -- instagram | youtube
               fetched_at TEXT NOT NULL,
               json TEXT NOT NULL)"""
    )
    conn.execute("CREATE INDEX IF NOT EXISTS ix_metrics_history_reel ON metrics_history (reel_id, fetched_at)")


def _dt(s: str | None) -> datetime | None:
    if not s:
        return None
    d = datetime.fromisoformat(s)
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _loads(s: str | None) -> dict:
    try:
        return json.loads(s) if s else {}
    except (TypeError, ValueError):
        return {}


def _needs_fetch(reel, ins: dict, min_age: timedelta, refresh: timedelta, at: datetime) -> bool:
    """Fetch when old enough and: never fetched, or still inside the refresh window and last fetch
    was 20h+ ago, or one final fetch once the window closes."""
    posted = _dt(reel["posted_at"])
    if not posted or at - posted < min_age:
        return False
    fetched = _dt(ins.get("fetched_at"))
    if not fetched:
        return True
    if at - posted <= refresh:
        return at - fetched >= timedelta(hours=20)
    return fetched < posted + refresh  # last snapshot was taken before the window closed


def _youtube_stats(ids: list[str]) -> dict[str, dict]:
    """{video_id: {views, likes, comments}} from diablo.publish.youtube if it exists; {} otherwise."""
    if not ids:
        return {}
    try:
        from ..publish import youtube  # built by the YouTube department; optional
        if not hasattr(youtube, "video_stats"):
            return {}
        raw = youtube.video_stats(ids)
    except Exception as e:  # missing module, auth, quota: never block Instagram analytics
        log.warning("YouTube stats unavailable: %s", e)
        return {}
    if isinstance(raw, list):
        raw = {r.get("id"): r for r in raw if isinstance(r, dict)}
    out = {}
    for vid, s in (raw or {}).items():
        s = s.get("statistics", s) if isinstance(s, dict) else {}
        out[vid] = {k: int(s.get(src) or 0) for k, src in
                    (("views", "views" if "views" in s else "viewCount"),
                     ("likes", "likes" if "likes" in s else "likeCount"),
                     ("comments", "comments" if "comments" in s else "commentCount"))}
    return out


def collect(min_age_hours: float | None = None) -> list[dict]:
    """Fetch insights for posted reels that need them. Returns [{reel_id, metrics}] for updated reels."""
    cfg = _cfg()
    min_age = timedelta(hours=cfg.get("min_age_hours", 3) if min_age_hours is None else min_age_hours)
    refresh = timedelta(days=cfg.get("refresh_days", 7))
    at = datetime.now(timezone.utc)
    updated = []
    with connect() as db:
        ensure_tables(db)
        reels = db.execute(
            "SELECT * FROM reels WHERE status='posted' AND ig_media_id IS NOT NULL AND posted_at IS NOT NULL"
        ).fetchall()
        due = [(r, _loads(r["insights_json"])) for r in reels]
        due = [(r, ins) for r, ins in due if _needs_fetch(r, ins, min_age, refresh, at)]
        yt = _youtube_stats([r["yt_video_id"] for r, _ in due if r["yt_video_id"]])
        stamp = now()
        for r, old in due:
            try:
                ig = instagram.reel_insights(r["ig_media_id"])
            except Exception as e:  # one deleted/broken media must not stop the rest
                log.warning("Insights failed for reel %d (%s): %s", r["id"], r["ig_media_id"], e)
                continue
            m = {**ig, "fetched_at": stamp}
            if old.get("permalink"):
                m["permalink"] = old["permalink"]
            db.execute("INSERT INTO metrics_history (reel_id, platform, fetched_at, json) VALUES (?,?,?,?)",
                       (r["id"], "instagram", stamp, json.dumps(ig)))
            if r["yt_video_id"] in yt:
                m["youtube"] = yt[r["yt_video_id"]]
                db.execute("INSERT INTO metrics_history (reel_id, platform, fetched_at, json) VALUES (?,?,?,?)",
                           (r["id"], "youtube", stamp, json.dumps(m["youtube"])))
            elif old.get("youtube"):
                m["youtube"] = old["youtube"]
            m["score"] = score(m)
            db.execute("UPDATE reels SET insights_json=?, updated_at=? WHERE id=?", (to_json(m), stamp, r["id"]))
            updated.append({"reel_id": r["id"], "metrics": m})
    log.info("Collected insights for %d reel(s)", len(updated))
    return updated


def totals(m: dict) -> dict:
    """Instagram + YouTube combined counts."""
    yt = m.get("youtube") or {}
    return {
        "views": (m.get("views") or 0) + (yt.get("views") or 0),
        "reach": m.get("reach") or 0,
        "saved": m.get("saved") or 0,
        "shares": m.get("shares") or 0,
        "comments": (m.get("comments") or 0) + (yt.get("comments") or 0),
        "likes": (m.get("likes") or 0) + (yt.get("likes") or 0),
    }


def score(m: dict) -> float:
    """hooktest.score on combined views (IG avg watch time as the multiplier), plus 5 per comment."""
    t = totals(m)
    base = hooktest.score({**m, "views": t["views"]})
    return round(base + 5 * t["comments"], 1)


def _features(r) -> dict:
    plan, script, prod = _loads(r["plan_json"]), _loads(r["script_json"]), _loads(r["production_json"])
    m = _loads(r["insights_json"])
    posted = _dt(r["posted_at"])
    hour = posted.astimezone(ZoneInfo(settings().get("timezone", "Asia/Kolkata"))).hour if posted else None
    words = sum(len((s.get("narration") or "").split()) for s in script.get("scenes") or [])
    return {
        "id": r["id"], "topic": plan.get("topic"), "angle": plan.get("angle"),
        "series": plan.get("series"), "hook_type": plan.get("preferred_hook_type"), "hook": script.get("hook"),
        "theme": prod.get("theme"), "visuals": prod.get("visuals") or [],
        "seconds": round(prod["duration"], 1) if prod.get("duration") else None, "words": words or None,
        "hour_ist": hour, "posted_at": r["posted_at"], "ig_media_id": r["ig_media_id"],
        "yt_video_id": r["yt_video_id"], "metrics": m, "totals": totals(m), "score": score(m),
        "watch_s": round((m.get("ig_reels_avg_watch_time") or 0) / 1000, 1),
    }


def performance(min_hours: float = 0) -> list[dict]:
    """Every posted reel with insights (posted >= min_hours ago), oldest first, with ratio vs the
    rolling median score of the previous `analytics.median_window` reels (None for the first)."""
    window = _cfg().get("median_window", 20)
    cutoff = datetime.now(timezone.utc) - timedelta(hours=min_hours)
    with connect() as db:
        rows = db.execute(
            "SELECT * FROM reels WHERE status='posted' AND insights_json IS NOT NULL AND posted_at IS NOT NULL "
            "ORDER BY posted_at"
        ).fetchall()
    out = [_features(r) for r in rows if _dt(r["posted_at"]) <= cutoff and _loads(r["insights_json"]).get("fetched_at")]
    for i, f in enumerate(out):
        prev = [p["score"] for p in out[max(0, i - window):i]]
        if not prev:  # first reel: compare with the ones after it so it still gets a ratio
            prev = [p["score"] for p in out[1:window + 1]]
        med = statistics.median(prev) if prev else 0
        f["ratio"] = round(f["score"] / med, 2) if med else None
    return out


def theme_averages(reels: list[dict]) -> dict:
    """{"light": {"reels", "avg_views", "avg_score", "avg_watch_s"}, "dark": {...}} (only themes we have)."""
    out = {}
    for theme in ("light", "dark"):
        rs = [r for r in reels if r["theme"] == theme]
        if rs:
            out[theme] = {"reels": len(rs),
                          "avg_views": round(statistics.mean(r["totals"]["views"] for r in rs)),
                          "avg_score": round(statistics.mean(r["score"] for r in rs), 1),
                          "avg_watch_s": round(statistics.mean(r["watch_s"] for r in rs), 1)}
    return out


def _norm(s: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9 ]+", " ", s.lower()).split())


def is_duplicate(lesson: str, existing: list[str], threshold: float = 0.75) -> bool:
    """Near-duplicate check: character similarity or word overlap of normalized text."""
    a = _norm(lesson)
    wa = set(a.split())
    for e in existing:
        b = _norm(e)
        wb = set(b.split())
        jacc = len(wa & wb) / len(wa | wb) if wa | wb else 1
        if SequenceMatcher(None, a, b).ratio() >= threshold or jacc >= 0.6:
            return True
    return False


def _row_text(r: dict, tag: str) -> str:
    t = r["totals"]
    return (f"[{tag}] reel {r['id']} | score {r['score']} | ratio {r['ratio']} | views {t['views']} | "
            f"reach {t['reach']} | avg watch {r['watch_s']}s | shares {t['shares']} | saves {t['saved']} | "
            f"comments {t['comments']} | topic: {r['topic']} | angle: {r['angle']} | hook type: {r['hook_type']} | "
            f"hook: \"{r['hook']}\" | theme: {r['theme']} | visuals: {', '.join(r['visuals']) or '?'} | "
            f"{r['seconds']}s, {r['words']} words | posted {r['hour_ist']}:00 IST")


def learn(force: bool = False) -> list[str]:
    """Compare top vs bottom performers and store up to 3 new lessons. Returns the lessons added."""
    min_reels = _cfg().get("min_reels_to_learn", 3)
    reels = performance(min_hours=_cfg().get("collect_after_hours", 48))
    if len(reels) < min_reels:
        log.info("Learn skipped: %d reel(s) with %dh+ of data (need %d)", len(reels),
                 _cfg().get("collect_after_hours", 48), min_reels)
        return []
    sig = ",".join(str(r["id"]) for r in reels)
    with connect() as db:
        if not force and kv_get(db, "analytics_learn_sig") == sig:
            return []  # nothing new to learn from since last time
        existing = [r["lesson"] for r in db.execute("SELECT lesson FROM lessons ORDER BY id DESC LIMIT 60")]

    ranked = sorted(reels, key=lambda r: r["score"], reverse=True)
    k = max(1, len(ranked) // 3)
    top, bottom = ranked[:k], ranked[-k:]
    rows = [_row_text(r, "TOP" if r in top else "BOTTOM" if r in bottom else "MID") for r in ranked]
    out = llm.ask_json(
        LEARN_PROMPT.format(
            brand=settings()["brand"]["name"], niche=settings()["brand"]["niche"], rows="\n".join(rows),
            themes=json.dumps(theme_averages(reels)) or "{}",
            existing="\n".join(f"- {e}" for e in existing) or "- (none yet)",
        ),
        tier="smart",
        max_tokens=1500,
    )
    items = out.get("lessons", []) if isinstance(out, dict) else out if isinstance(out, list) else []
    ids = {r["id"] for r in reels}
    added: list[str] = []
    with connect() as db:
        for it in items[:3]:
            text = (it.get("lesson") or "").strip() if isinstance(it, dict) else ""
            if not text or is_duplicate(text, existing + added):
                continue
            if it.get("evidence"):
                text = f"{text} (evidence: {it['evidence'].strip()})"
            rid = it.get("example_reel_id") if it.get("example_reel_id") in ids else top[0]["id"]
            db.execute("INSERT INTO lessons (lesson, reel_id, created_at) VALUES (?,?,?)", (text, rid, now()))
            added.append(text)
        kv_set(db, "analytics_learn_sig", sig)
    log.info("Learned %d new lesson(s)", len(added))
    return added


def topic_boosts(min_ratio: float = 1.5) -> dict:
    """Patterns that over-performed, for strategy to prefer. Pure data, no side effects:
    {"topics": [{topic, angle, hook_type, theme, ratio, reel_id}], "hook_types": {type: avg ratio},
     "angles": {...}, "themes": {...}, "words": [frequent topic words among over-performers]}"""
    reels = [r for r in performance(min_hours=_cfg().get("collect_after_hours", 48)) if r["ratio"] is not None]

    def avg_by(key: str) -> dict:
        groups: dict[str, list[float]] = {}
        for r in reels:
            if r[key]:
                groups.setdefault(r[key], []).append(r["ratio"])
        return {k: round(statistics.mean(v), 2) for k, v in sorted(groups.items())}

    over = sorted((r for r in reels if r["ratio"] >= min_ratio), key=lambda r: r["ratio"], reverse=True)
    stop = {"the", "a", "an", "and", "or", "to", "of", "for", "in", "on", "with", "your", "you", "my", "that",
            "this", "how", "ai", "is", "it", "by", "from", "at"}
    counts: dict[str, int] = {}
    for r in over:
        for w in set(_norm(r["topic"] or "").split()) - stop:
            counts[w] = counts.get(w, 0) + 1
    return {
        "topics": [{"topic": r["topic"], "angle": r["angle"], "hook_type": r["hook_type"], "theme": r["theme"],
                    "ratio": r["ratio"], "reel_id": r["id"]} for r in over],
        "hook_types": avg_by("hook_type"), "angles": avg_by("angle"), "themes": avg_by("theme"),
        "words": [w for w, c in sorted(counts.items(), key=lambda x: (-x[1], x[0])) if c >= 2 or len(over) == 1][:10],
        "reels_judged": len(reels),
    }


def permalink(reel_id: int) -> str | None:
    """Instagram permalink, fetched once from Graph and cached in insights_json; YouTube link as fallback."""
    with connect() as db:
        r = db.execute("SELECT ig_media_id, yt_video_id, insights_json FROM reels WHERE id=?", (reel_id,)).fetchone()
        if not r:
            return None
        ins = _loads(r["insights_json"])
        if ins.get("permalink"):
            return ins["permalink"]
        if r["ig_media_id"]:
            try:
                link = meta.get(r["ig_media_id"], {"fields": "permalink"}).get("permalink")
            except Exception as e:
                log.warning("Permalink failed for reel %d: %s", reel_id, e)
                link = None
            if link:
                ins["permalink"] = link
                db.execute("UPDATE reels SET insights_json=? WHERE id=?", (to_json(ins), reel_id))
                return link
        return f"https://youtube.com/shorts/{r['yt_video_id']}" if r["yt_video_id"] else None


def _fmt(n: float) -> str:
    return f"{n / 1000:.1f}k" if n >= 10000 else f"{int(n):,}"


def _line(r: dict) -> str:
    t = r["totals"]
    ratio = f", {r['ratio']}x our median" if r["ratio"] else ""
    link = permalink(r["id"])
    return (f"#{r['id']} {r['topic'] or r['hook'] or ''}\n"
            f"   {_fmt(t['views'])} views, {r['watch_s']}s avg watch, {t['shares']} shares, {t['saved']} saves, "
            f"score {r['score']}{ratio}" + (f"\n   {link}" if link else ""))


def weekly_report() -> str:
    """Plain-text (no Markdown) Telegram report for the last 7 days."""
    since = datetime.now(timezone.utc) - timedelta(days=7)
    with connect() as db:
        posted = db.execute("SELECT COUNT(*) FROM reels WHERE status='posted' AND posted_at >= ?",
                            (since.isoformat(timespec="seconds"),)).fetchone()[0]
        lessons = [r["lesson"] for r in db.execute(
            "SELECT lesson FROM lessons WHERE created_at >= ? ORDER BY id", (since.isoformat(timespec="seconds"),))]
    allr = performance()
    week = [r for r in allr if _dt(r["posted_at"]) >= since]
    lines = ["📊 Let Agents Work: weekly report", f"🗓 Last 7 days: {posted} reel(s) posted"]
    if not week:
        lines.append("No insights yet for this week's reels." if posted else
                     "Nothing posted this week, so there is nothing to measure yet.")
    else:
        tot = {k: sum(r["totals"][k] for r in week) for k in ("views", "reach", "saved", "shares", "comments")}
        lines += [f"👀 Views {_fmt(tot['views'])} | 📣 Reach {_fmt(tot['reach'])}",
                  f"💾 Saves {tot['saved']} | 🔁 Shares {tot['shares']} | 💬 Comments {tot['comments']}"]
        ranked = sorted(week, key=lambda r: r["score"], reverse=True)
        lines += ["", "🏆 Best", _line(ranked[0])]
        if len(ranked) > 1:
            lines += ["🐢 Worst", _line(ranked[-1])]
        else:
            lines.append("(Only one reel with data, so no best vs worst yet.)")

    themes = theme_averages(allr)
    lines += ["", "🎨 Light vs dark (all reels so far)"]
    if themes:
        for name, emoji in (("light", "☀️"), ("dark", "🌙")):
            t = themes.get(name)
            lines.append(f"{emoji} {name}: " + (f"{t['reels']} reel(s), avg {_fmt(t['avg_views'])} views, "
                                                 f"{t['avg_watch_s']}s watch, score {t['avg_score']}"
                                                 if t else "no reels with data yet"))
    else:
        lines.append("No reels with data yet.")

    lines += ["", "🧠 Lessons learned this week"]
    lines += [f"• {l}" for l in lessons] or ["None yet (needs 3+ reels with 48h of data)."]
    lines += ["", "👉 Suggestion: " + _suggestion(allr, themes, lessons)]
    return "\n".join(lines)


def _suggestion(reels: list[dict], themes: dict, lessons: list[str]) -> str:
    if len(reels) < 3:
        return "Keep posting daily; Diablo starts comparing reels once 3 have 48h of data."
    light, dark = themes.get("light"), themes.get("dark")
    if light and dark and min(light["reels"], dark["reels"]) >= 2:
        hi, lo = ("light", "dark") if light["avg_score"] >= dark["avg_score"] else ("dark", "light")
        a, b = themes[hi]["avg_score"], themes[lo]["avg_score"] or 1
        if a / b >= 1.3:
            return f"The {hi} theme scores {round(a / b, 1)}x the {lo} theme on average. Try 2 {hi} reels in a row next week."
    if lessons:
        return f"Test this week's first lesson on the next reel: {lessons[0].split(' (evidence')[0]}"
    best = max(reels, key=lambda r: r["score"])
    return f"Remake the angle of our best reel (#{best['id']}, {best['topic']}) with a new hook as a trial reel."
