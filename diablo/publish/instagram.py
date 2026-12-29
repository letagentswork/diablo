"""Instagram publishing through the official Graph API (Facebook Login path).

Uploads the video file directly (resumable upload), so no public video hosting is needed.
Supports trial reels: shown only to non-followers first (Meta added trial_params to the
Content Publishing API on 3 Dec 2025).
"""
from __future__ import annotations

import json
import logging
import os
import time

import requests

from .. import meta
from ..config import env

log = logging.getLogger("diablo.instagram")

TRIAL_STRATEGIES = ("MANUAL", "SS_PERFORMANCE")


_publish_token: str | None = None  # the token that worked for writes this run


def _token() -> str:
    return _publish_token or meta.access_token()


def _post(path: str, params: dict) -> dict:
    """Graph POST. Publishing can refuse the Page token ("Cannot call API for app ... on behalf of user");
    then retry once with the long-lived user token and keep using it for the rest of this run."""
    global _publish_token
    r = requests.post(f"{meta.base_url()}/{path.lstrip('/')}", data={**params, "access_token": _token()}, timeout=120)
    data = r.json()
    msg = str((data.get("error") or {}).get("message", "")) if isinstance(data, dict) else ""
    user = env("META_USER_TOKEN", required=False)
    if "error" in data and "on behalf of user" in msg and user and _token() != user:
        _publish_token = user
        r = requests.post(f"{meta.base_url()}/{path.lstrip('/')}", data={**params, "access_token": user}, timeout=120)
        data = r.json()
    if r.status_code >= 400 or "error" in data:
        raise meta.GraphError(r.status_code, data)
    return data



# ---- never post twice, and back off when Instagram blocks (8 Dec 2026: carousels #9 and #12 went up 3 times each:
# media_publish answered "Action is blocked" (403, code 4 / 2207051) but Instagram had published anyway, so every
# retry made one more copy, and the copies made the block worse).
BLOCK_HOURS = 24  # Instagram's anti-spam "Action is blocked"
LIMIT_HOURS = 1  # a plain API call limit (code 4/17/32/613) resets within the hour
BLOCK_CODES = {4, 9, 17, 32, 613}
BLOCK_SUBCODES = {2207051, 2207042}


class Blocked(RuntimeError):
    """Instagram posting is paused (anti-spam / rate limit). Not a failed try: nothing was sent."""


def _err(e) -> dict:
    payload = getattr(e, "payload", None)
    return (payload.get("error") or {}) if isinstance(payload, dict) else {}


def is_block(e) -> bool:
    err = _err(e)
    return (err.get("error_subcode") in BLOCK_SUBCODES or err.get("code") in BLOCK_CODES
            or "action is blocked" in str(e).lower() or "request limit reached" in str(e).lower())


def blocked_until():
    from datetime import datetime, timezone

    from ..db import connect, kv_get

    with connect() as db:
        raw = kv_get(db, "ig_blocked_until")
    try:
        until = datetime.fromisoformat(raw) if raw else None
    except ValueError:
        return None
    return until if until and until > datetime.now(timezone.utc) else None


def check_not_blocked() -> None:
    until = blocked_until()
    if until:
        raise Blocked(f"Instagram posting paused until {until:%d %b %H:%M} UTC (Instagram's anti-spam limit)")


def err_brief(e) -> str:
    """Meta's code/subcode/message (no token in it): safe for the public logs."""
    err = _err(e)
    return (f"code={err.get('code')} subcode={err.get('error_subcode')} "
            f"{err.get('error_user_title') or err.get('message') or str(e)[:160]}")


def is_spam_block(e) -> bool:
    """Instagram's anti-spam block (a day off), not just an hourly API call limit."""
    return _err(e).get("error_subcode") in BLOCK_SUBCODES or "action is blocked" in str(e).lower()


def block(e) -> None:
    """Pause every Instagram post (BLOCK_HOURS for an anti-spam block, LIMIT_HOURS for a call limit)."""
    from datetime import datetime, timedelta, timezone

    from ..db import connect, kv_set

    if blocked_until():
        return
    spam = is_spam_block(e)
    hours = BLOCK_HOURS if spam else LIMIT_HOURS
    until = datetime.now(timezone.utc) + timedelta(hours=hours)
    with connect() as db:
        kv_set(db, "ig_blocked_until", until.isoformat(timespec="seconds"))
    log.warning("Instagram %s (%s); pausing until %s", "blocked posting" if spam else "call limit", err_brief(e), until)
    if not spam:
        return  # resets within the hour: nothing for the owner to do
    try:
        from .. import telegram

        telegram.send(f"🛑 Instagram said 'Action is blocked' (its anti-spam limit). I've paused ALL Instagram posting "
                      f"for {BLOCK_HOURS} h, until {until + timedelta(hours=5, minutes=30):%a %H:%M} IST, so we don't "
                      "make it worse. Approved posts wait and go out after that, one at a time, never twice.")
    except Exception:  # noqa: BLE001
        pass


def _norm(text: str) -> str:
    return " ".join(str(text or "").lower().split())[:80]


def recent_post(caption: str, since) -> str | None:
    """The id of a post already on the profile with this caption, published at/after `since` (UTC datetime)."""
    from datetime import datetime, timedelta

    key = _norm(caption)
    if not key:
        return None
    data = meta.get(f"{env('IG_USER_ID')}/media", {"fields": "id,caption,timestamp", "limit": "15"},
                    token=_token()).get("data", [])
    for m in data:
        try:
            ts = datetime.strptime(m.get("timestamp", ""), "%Y-%m-%dT%H:%M:%S%z")
        except ValueError:
            continue
        if ts >= since - timedelta(minutes=5) and key in " ".join(str(m.get("caption") or "").lower().split()):
            return m["id"]
    return None


def publish_container(container_id: str, caption: str = "") -> str:
    """media_publish, made safe: on any error, look at the profile first (Instagram sometimes publishes AND returns an
    error); a block pauses all posting instead of retrying."""
    from datetime import datetime, timezone

    started = datetime.now(timezone.utc)
    check_not_blocked()
    try:
        return _post(f"{env('IG_USER_ID')}/media_publish", {"creation_id": container_id})["id"]
    except Exception as e:
        time.sleep(8)
        try:
            hit = recent_post(caption, started)
        except Exception:  # noqa: BLE001
            hit = None
        if is_block(e):
            block(e)
        if hit:
            log.warning("media_publish errored (%s) but the post is live (%s): not retrying", err_brief(e), hit)
            return hit
        raise


def create_reel_container(caption: str, trial: str | None = None, cover_offset_ms: int | None = None,
                          video_url: str | None = None) -> dict:
    params = {"media_type": "REELS", "caption": caption,
              **({"video_url": video_url} if video_url else {"upload_type": "resumable"})}
    if trial:
        if trial not in TRIAL_STRATEGIES:
            raise ValueError(f"trial must be one of {TRIAL_STRATEGIES}")
        params["trial_params"] = json.dumps({"graduation_strategy": trial})
    else:
        params["share_to_feed"] = "true"
    if cover_offset_ms is not None:
        params["thumb_offset"] = str(cover_offset_ms)
    collab = [] if trial else collaborators()
    if collab:  # a container isn't public yet, so a refused invite just means: make it again without one
        try:
            return _post(f"{env('IG_USER_ID')}/media", {**params, "collaborators": json.dumps(collab)})
        except meta.GraphError as e:
            if is_spam_block(e) or _err(e).get("code") in (4, 17, 32, 613):  # a limit: a second call now only hurts
                raise
            log.warning("Collaborator invite refused (%s): posting the reel without it", err_brief(e))
    return _post(f"{env('IG_USER_ID')}/media", params)  # -> {"id": ..., "uri": ...}


def collaborators() -> list[str]:
    """Accounts invited as collaborators on regular reels (settings brand.collaborators, max 3; never on trial reels,
    which only go to non-followers). The invited account accepts in its own app; until then the reel is ours only."""
    from ..config import settings

    names = [str(n).strip().lstrip("@") for n in (settings()["brand"].get("collaborators") or []) if str(n).strip()]
    return names[:3]


def upload_video(upload_uri: str, video_path: str) -> None:
    size = os.path.getsize(video_path)
    with open(video_path, "rb") as f:
        r = requests.post(
            upload_uri,
            headers={"Authorization": f"OAuth {_token()}", "offset": "0", "file_size": str(size)},
            data=f,
            timeout=600,
        )
    if r.status_code >= 400:
        raise meta.GraphError(r.status_code, r.json() if r.content else {})


def wait_until_ready(container_id: str, timeout_s: int = 900, every_s: int = 10) -> None:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        got = meta.get(container_id, {"fields": "status_code,status"}, token=_token())
        status = got.get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video (status {status}). {got.get('status') or ''}".strip())
        time.sleep(every_s)
    raise TimeoutError("Instagram took too long to process the video.")


def conform(video_path: str) -> str:
    """A copy in Instagram's exact Reels spec: H.264 High yuv420p with bt709 tags, 30 fps, AAC 48 kHz stereo, moov
    first. Our renders had 96 kHz audio (loudnorm) and sRGB colour tags: Instagram failed 11 of 20 reels with
    'ProcessingFailedError'. Falls back to the original if ffmpeg isn't there."""
    import subprocess
    from pathlib import Path

    src = Path(video_path)
    out = src.with_name(src.stem + "-ig.mp4")
    try:
        r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(src), "-map", "0:v:0", "-map", "0:a:0?",
                            "-c:v", "libx264", "-preset", "veryfast", "-profile:v", "high", "-level", "4.1",
                            "-vf", "setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709,format=yuv420p",
                            "-r", "30", "-g", "60", "-b:v", "4M", "-maxrate", "6M", "-bufsize", "8M",
                            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
                            "-c:a", "aac", "-ar", "48000", "-ac", "2", "-b:a", "128k", "-movflags", "+faststart", str(out)],
                           capture_output=True, text=True)
    except OSError as e:  # no ffmpeg here
        log.warning("Couldn't conform the reel for Instagram: %s", e)
        return str(src)
    if r.returncode or not out.exists() or out.stat().st_size < 10_000:
        log.warning("Couldn't conform the reel for Instagram: %s", (r.stderr or "")[-200:])
        return str(src)
    return str(out)


def publish_reel(video_path: str, caption: str, trial: str | None = None, cover_offset_ms: int | None = None) -> str:
    """Upload and publish a reel. Returns the published media id."""
    from . import uploads

    check_not_blocked()
    video = conform(video_path)
    facts = {**uploads.probe(video), **uploads.caption_facts(caption), "conformed": str(video) != str(video_path),
             "trial": bool(trial), "collaborators": 0 if trial else len(collaborators()), "route": "hosted" if trial else "direct"}
    try:
        media_id = _send_reel(video, caption, trial, cover_offset_ms, facts, video_path)
    except Exception as e:
        uploads.record(video_path, facts, e)
        raise
    uploads.record(video_path, facts)
    log.info("Published %s reel %s", "trial" if trial else "regular", media_id)
    return media_id


def _send_reel(video: str, caption: str, trial: str | None, cover_offset_ms: int | None, facts: dict, video_path: str) -> str:
    """Container, upload, publish. facts["route"] ends as the route that was used last."""
    from . import uploads

    copy = None
    if trial:  # Meta's trial example uses video_url; resumable uploads were seen posting a NORMAL reel to followers
        from .. import media

        copy = media.public_put(video)
        if not copy:
            raise RuntimeError("trial reel needs a hosted copy and none could be made")
        container = create_reel_container(caption, trial=trial, cover_offset_ms=cover_offset_ms, video_url=copy[0])
    else:
        container = create_reel_container(caption, trial=trial, cover_offset_ms=cover_offset_ms)
    try:
        if trial:
            wait_until_ready(container["id"])
        else:
            try:
                upload_video(container["uri"], video)
                wait_until_ready(container["id"])
            except meta.GraphError as e:
                # Direct uploads failed with rupload ProcessingFailedError from 8 Dec (not the file: the same reels fail
                # and pass on retries). Second route: Instagram fetches a short-lived public copy itself (as Threads).
                if "ProcessingFailedError" not in str(e):
                    raise
                from .. import media

                copy = media.public_put(video)
                if not copy:
                    raise
                log.warning("Direct reel upload refused (ProcessingFailedError); Instagram fetches a hosted copy instead")
                uploads.record(video_path, facts, e)
                facts["route"] = "hosted"
                container = create_reel_container(caption, cover_offset_ms=cover_offset_ms, video_url=copy[0])
                wait_until_ready(container["id"])
        media_id = publish_container(container["id"], caption)
    finally:
        if copy:
            from .. import media

            media.public_delete(copy[1])
    return media_id


REEL_METRICS = ["views", "reach", "saved", "shares", "comments", "likes", "ig_reels_avg_watch_time"]


def reel_insights(media_id: str) -> dict:
    """Return {metric: value}. Skips metrics Instagram refuses instead of failing."""
    out: dict = {}
    try:
        data = meta.get(f"{media_id}/insights", {"metric": ",".join(REEL_METRICS)}).get("data", [])
    except meta.GraphError:
        data = []
        for m in REEL_METRICS:  # one bad metric fails the batch: retry one by one
            try:
                data += meta.get(f"{media_id}/insights", {"metric": m}).get("data", [])
            except meta.GraphError:
                continue
    for item in data:
        values = item.get("values") or [{}]
        out[item["name"]] = values[0].get("value", item.get("total_value", {}).get("value"))
    return out
