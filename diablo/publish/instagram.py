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


def create_reel_container(caption: str, trial: str | None = None, cover_offset_ms: int | None = None) -> dict:
    params = {"media_type": "REELS", "upload_type": "resumable", "caption": caption}
    if trial:
        if trial not in TRIAL_STRATEGIES:
            raise ValueError(f"trial must be one of {TRIAL_STRATEGIES}")
        params["trial_params"] = json.dumps({"graduation_strategy": trial})
    else:
        params["share_to_feed"] = "true"
    if cover_offset_ms is not None:
        params["thumb_offset"] = str(cover_offset_ms)
    return _post(f"{env('IG_USER_ID')}/media", params)  # -> {"id": ..., "uri": ...}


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
        status = meta.get(container_id, {"fields": "status_code,status"}, token=_token()).get("status_code")
        if status == "FINISHED":
            return
        if status in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram could not process the video (status {status}).")
        time.sleep(every_s)
    raise TimeoutError("Instagram took too long to process the video.")


def publish_reel(video_path: str, caption: str, trial: str | None = None, cover_offset_ms: int | None = None) -> str:
    """Upload and publish a reel. Returns the published media id."""
    container = create_reel_container(caption, trial=trial, cover_offset_ms=cover_offset_ms)
    upload_video(container["uri"], video_path)
    wait_until_ready(container["id"])
    media_id = _post(f"{env('IG_USER_ID')}/media_publish", {"creation_id": container["id"]})["id"]
    log.info("Published %s reel %s", "trial" if trial else "regular", media_id)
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
