"""Why does Instagram refuse some uploads? Every publish attempt is written down (kv ig_try:<reel>:<n>: file facts, caption
facts, route, Instagram's own words), and report() compares the refused ones with the accepted ones. It shows differences,
never a cause: with few attempts it says "not proven". No personal data, no tokens, no caption text."""
from __future__ import annotations

import json
import logging
import re
import statistics
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ..db import connect, kv_get, kv_set

log = logging.getLogger("diablo.uploads")

MIN_EACH = 8  # refused AND accepted attempts needed before a difference is worth a sentence
SHOWN = {"seconds": "length (seconds)", "mb": "file size (MB)", "kbps": "video quality (kbps)", "fps": "frames per second",
         "width": "width", "height": "height", "audio_hz": "sound rate", "caption_len": "caption length", "hashtags": "hashtags",
         "mentions": "@names in the caption", "collaborators": "collaborators invited", "hours_since_post": "hours since the last post",
         "hour": "hour of the day", "words": "spoken words"}
KINDS = {"codec": "video format", "pix_fmt": "colour format", "profile": "video profile", "audio": "sound format",
         "route": "how it was sent", "conformed": "converted for Instagram first", "trial": "Trial Reel", "style": "look",
         "theme": "theme"}


def _safe(text) -> str:
    text = re.sub(r"(access_token|OAuth)[=: ]+[^&\s\"']+", r"\1=***", str(text or ""))
    return re.sub(r"\bEAA\w{8,}", "***", text)[:200]


def probe(path) -> dict:
    """File facts from ffprobe; {"mb": ...} alone when it isn't installed or can't read the file. Never raises."""
    out: dict = {}
    try:
        out["mb"] = round(Path(path).stat().st_size / 1e6, 2)
        out.update(_ffprobe(path))
    except Exception as e:  # noqa: BLE001
        log.info("No file facts: %s", type(e).__name__)
    return out


def _ffprobe(path) -> dict:
    r = subprocess.run(["ffprobe", "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)],
                       capture_output=True, text=True, timeout=60)
    info = json.loads(r.stdout or "{}")
    fmt, streams = info.get("format") or {}, info.get("streams") or []
    v = next((s for s in streams if s.get("codec_type") == "video"), {})
    a = next((s for s in streams if s.get("codec_type") == "audio"), {})
    num, _, den = str(v.get("r_frame_rate") or "").partition("/")
    out = dict(seconds=round(float(fmt["duration"]), 1) if fmt.get("duration") else None,
               kbps=int(v["bit_rate"]) // 1000 if v.get("bit_rate") else None, codec=v.get("codec_name"),
               profile=v.get("profile"), pix_fmt=v.get("pix_fmt"), width=v.get("width"), height=v.get("height"),
               fps=round(int(num) / int(den or 1), 2) if num.isdigit() and int(den or 1) else None,
               audio=a.get("codec_name") or "none", audio_hz=int(a["sample_rate"]) if a.get("sample_rate") else None)
    return {k: x for k, x in out.items() if x is not None}


def caption_facts(caption: str) -> dict:
    return {"caption_len": len(caption or ""), "hashtags": len(re.findall(r"#\w+", caption or "")),
            "mentions": len(re.findall(r"@\w+", caption or ""))}


def error_facts(e: BaseException) -> dict:
    """Instagram's code, subcode and words. Upload errors come as debug_info instead of error."""
    payload = getattr(e, "payload", None)
    payload = payload if isinstance(payload, dict) else {}
    err, dbg = payload.get("error") or {}, payload.get("debug_info") or {}
    err = err if isinstance(err, dict) else {"message": err}
    out = {"kind": dbg.get("type") or err.get("type") or type(e).__name__, "http": getattr(e, "status", None),
           "code": err.get("code"), "subcode": err.get("error_subcode"),
           "says": _safe(dbg.get("message") or err.get("error_user_msg") or err.get("message") or e)}
    return {k: v for k, v in out.items() if v not in (None, "")}


def record(video_path, facts: dict, error: BaseException | None = None) -> None:
    """Never raises: writing it down must not break a post."""
    try:
        hit = re.findall(r"(?:reel|post|variant)-(\d+)", str(video_path))
        rid, at = int(hit[-1]) if hit else 0, datetime.now(timezone.utc)
        with connect() as db:
            last = db.execute("SELECT MAX(posted_at) FROM reels WHERE posted_at IS NOT NULL AND id<>?", (rid,)).fetchone()[0]
            n = db.execute("SELECT COUNT(*) FROM kv WHERE key LIKE ?", (f"ig_try:{rid}:%",)).fetchone()[0] + 1
            row = {"at": at.isoformat(timespec="seconds"), "ok": error is None, "hour": (at + timedelta(hours=5, minutes=30)).hour, **facts}
            if last:
                since = at - datetime.fromisoformat(last).replace(tzinfo=timezone.utc)
                row["hours_since_post"] = round(since.total_seconds() / 3600, 1)
            if error is not None:
                row["error"] = error_facts(error)
            kv_set(db, f"ig_try:{rid}:{n}", json.dumps(row, ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        log.warning("Upload facts not saved: %s", type(e).__name__)


def tries() -> list[dict]:
    with connect() as db:
        rows = db.execute("SELECT key, value FROM kv WHERE key LIKE 'ig_try:%'").fetchall()
    return sorted(({**json.loads(v), "reel": int(k.split(":")[1])} for k, v in rows), key=lambda r: r["at"])


def history() -> list[dict]:
    """What was stored about reels before attempts were written down: posted against 'couldn't post'."""
    def load(text) -> dict:
        try:
            out = json.loads(text or "{}")
        except ValueError:
            out = {}
        return out if isinstance(out, dict) else {}

    out = []
    with connect() as db:
        for r in db.execute("SELECT id, status, script_json, production_json FROM reels WHERE parent_id IS NULL "
                            "AND (status='post_failed' OR (status='posted' AND ig_media_id IS NOT NULL))"):
            s, p = load(r["script_json"]), load(r["production_json"])
            caption = f"{s.get('caption') or ''}\n\n{' '.join(str(t) for t in s.get('hashtags') or [])}".strip()
            out.append({"reel": r["id"], "ok": r["status"] == "posted", "seconds": p.get("duration"), "theme": p.get("theme"),
                        "style": p.get("engine"), **caption_facts(caption),
                        "words": sum(len(str(x.get("narration") or "").split()) for x in s.get("scenes") or [] if isinstance(x, dict))})
    return out


def _above(bad: list[float], good: list[float]) -> float:
    """How often a refused one is higher than an accepted one (0.5 = no difference)."""
    return sum((b > g) + 0.5 * (b == g) for b in bad for g in good) / (len(bad) * len(good))


def compare(rows: list[dict]) -> list[str]:
    """Plain lines about what differs, or why nothing can be said yet."""
    bad, good = [r for r in rows if not r["ok"]], [r for r in rows if r["ok"]]
    if min(len(bad), len(good)) < MIN_EACH:
        return [f"Not proven: not enough data yet ({len(bad)} refused, {len(good)} accepted; {MIN_EACH} of each needed)."]
    out = []
    for key, name in SHOWN.items():
        b, g = [r[key] for r in bad if r.get(key) is not None], [r[key] for r in good if r.get(key) is not None]
        if min(len(b), len(g)) >= MIN_EACH and not 0.2 < _above(b, g) < 0.8:
            out.append(f"{name}: refused {statistics.median(b):g}, accepted {statistics.median(g):g}")
    for key, name in KINDS.items():
        b, g = [r[key] for r in bad if r.get(key) is not None], [r[key] for r in good if r.get(key) is not None]
        for val in sorted({str(x) for x in b + g}):
            if min(len(b), len(g)) < MIN_EACH:
                break
            sb, sg = sum(str(x) == val for x in b) / len(b), sum(str(x) == val for x in g) / len(g)
            if sb - sg >= 0.5:
                out.append(f"{name} \"{val}\": {sb:.0%} of refused, {sg:.0%} of accepted")
    if not out:
        return [f"Nothing we measure is clearly different ({len(bad)} refused, {len(good)} accepted)."]
    return out + ["These are differences, not a proven cause."]


def report() -> str:
    """For the owner: what differs between refused and accepted uploads."""
    now_rows = tries()
    says: dict[str, int] = {}
    for r in now_rows:
        if not r["ok"]:
            e = r.get("error") or {}
            label = " ".join(str(x) for x in (e.get("kind"), e.get("code"), e.get("subcode")) if x)
            says[label] = says.get(label, 0) + 1
    lines = ["📤 Instagram uploads: refused against accepted", "", "Attempts written down since 29 Dec", *compare(now_rows)]
    if says:
        lines += ["Instagram's answers: " + ", ".join(f"{k} ({n}x)" for k, n in sorted(says.items(), key=lambda x: -x[1]))]
    return "\n".join(lines + ["", "Older reels (only what was stored)", *compare(history())])


def weekly(at: datetime | None = None) -> str | None:
    """Once a week, only if something was refused that week: one line in the evening message."""
    from .. import digest

    at = at or datetime.now(timezone.utc)
    week = f"{at:%G%V}"
    with connect() as db:
        if kv_get(db, "ig_try_week") == week:
            return None
        kv_set(db, "ig_try_week", week)
    since = (at - timedelta(days=7)).isoformat()
    rows = tries()
    bad = [r for r in rows if not r["ok"] and r["at"] >= since]
    if not bad:
        return None
    digest.note("evening", f"📤 Instagram refused {len(bad)} upload{'s' if len(bad) > 1 else ''} this week. "
                + " ".join(compare(rows)[:3]), key="ig_try")
    return "upload report"
