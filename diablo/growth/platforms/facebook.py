"""Facebook Page Reels (Graph API video_reels: start -> upload -> finish).

Docs: developers.facebook.com/docs/video-api/guides/reels-publishing
Needs a Page token with pages_show_list, pages_read_engagement, pages_manage_posts (read_insights for metrics).
Reels: 3-90 s, 9:16, >= 540x960 (1080x1920 recommended); 30 API-published reels per Page per 24 h.
"""
from __future__ import annotations

from pathlib import Path

from ... import db, meta
from ...config import env
from .base import PlatformError, clip, request

NAME = "facebook"
LIMIT = 2200            # Reels descriptions get cut in the UI long before Facebook's own limit
SECRETS = ["META_PAGE_TOKEN"]
RUPLOAD = "https://rupload.facebook.com/video-upload"


def missing() -> list[str]:
    return [] if env("META_PAGE_TOKEN", required=False) else ["META_PAGE_TOKEN"]


def page_id() -> str:
    """META_PAGE_ID if set, else asked once from the Page token (GET /me) and kept in kv."""
    pid = env("META_PAGE_ID", required=False)
    if pid:
        return pid
    with db.connect() as conn:
        pid = db.kv_get(conn, "chiron:fb_page_id")
    if not pid:
        pid = meta.get("me", {"fields": "id,name"}, token=env("META_PAGE_TOKEN"))["id"]
        with db.connect() as conn:
            db.kv_set(conn, "chiron:fb_page_id", pid)
    return pid


def post(video: Path | None, text: str, ctx: dict) -> dict:
    token = env("META_PAGE_TOKEN")
    pid = page_id()
    base = meta.base_url()
    start = request(NAME, "POST", f"{base}/{pid}/video_reels", data={"upload_phase": "start", "access_token": token})
    vid = start.get("video_id")
    if not vid:
        raise PlatformError(NAME, 200, start)
    version = base.rstrip("/").rsplit("/", 1)[-1]
    headers = {"Authorization": f"OAuth {token}"}
    if video and Path(video).exists():
        size = Path(video).stat().st_size
        with open(video, "rb") as f:
            up = request(NAME, "POST", f"{RUPLOAD}/{version}/{vid}", data=f.read(), timeout=600,
                         headers={**headers, "offset": "0", "file_size": str(size)})
    elif ctx.get("video_url"):
        up = request(NAME, "POST", f"{RUPLOAD}/{version}/{vid}", headers={**headers, "file_url": ctx["video_url"]})
    else:
        raise PlatformError(NAME, 0, "no video file or public video url")
    if not up.get("success", True):
        raise PlatformError(NAME, 200, up)
    fin = request(NAME, "POST", f"{base}/{pid}/video_reels", data={
        "access_token": token, "video_id": vid, "upload_phase": "finish", "video_state": "PUBLISHED",
        "description": clip(text, LIMIT), "title": clip(ctx.get("title") or "", 100)})
    if not fin.get("success", True):
        raise PlatformError(NAME, 200, fin)
    url = f"https://www.facebook.com/reel/{vid}"
    try:
        url = meta.get(vid, {"fields": "permalink_url"}, token=token).get("permalink_url") or url
        if url.startswith("/"):
            url = "https://www.facebook.com" + url
    except Exception:  # noqa: BLE001,S110 - permalink is a nice-to-have while the reel still processes
        pass
    return {"remote_id": vid, "url": url, "kind": "reel"}


def metrics(remote_id: str) -> dict:
    """Reel insights (needs read_insights on the Page token); falls back to likes/comments counts."""
    token = env("META_PAGE_TOKEN")
    out: dict = {}
    try:
        data = meta.get(f"{remote_id}/video_insights", token=token).get("data", [])
        for m in data:
            vals = m.get("values") or [{}]
            out[m.get("name")] = vals[-1].get("value")
    except meta.GraphError:
        pass
    try:
        got = meta.get(remote_id, {"fields": "likes.summary(true).limit(0),comments.summary(true).limit(0)"}, token=token)
        out["likes"] = got.get("likes", {}).get("summary", {}).get("total_count")
        out["comments"] = got.get("comments", {}).get("summary", {}).get("total_count")
    except meta.GraphError:
        pass
    return {k: v for k, v in out.items() if v is not None}
