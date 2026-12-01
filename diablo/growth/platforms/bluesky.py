"""Bluesky (AT Protocol) with an app password: video post, or a link-card post if video fails.

Docs: docs.bsky.app (createSession, Uploading Video, Links/mentions/rich text).
Video goes to video.bsky.app with a service-auth token (aud = the account's PDS did:web, lxm = uploadBlob);
videos up to 3 min / 100 MB, daily per-account upload limits apply. Text <= 300 graphemes; links and
hashtags need facets with UTF-8 byte offsets.
"""
from __future__ import annotations

import re
import time
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

from ...config import env
from . import base
from .base import PlatformError, clip, request

NAME = "bluesky"
LIMIT = 300
SECRETS = ["BSKY_HANDLE", "BSKY_APP_PASSWORD"]
ENTRY = "https://bsky.social"
VIDEO = "https://video.bsky.app"
APPVIEW = "https://public.api.bsky.app"


def missing() -> list[str]:
    return [n for n in SECRETS if not env(n, required=False)]


def session() -> dict:
    s = request(NAME, "POST", f"{ENTRY}/xrpc/com.atproto.server.createSession",
                json={"identifier": env("BSKY_HANDLE").lstrip("@"), "password": env("BSKY_APP_PASSWORD")})
    pds = ENTRY
    for svc in (s.get("didDoc") or {}).get("service", []):
        if svc.get("id", "").endswith("atproto_pds"):
            pds = svc["serviceEndpoint"].rstrip("/")
    s["pds"] = pds
    return s


def facets(text: str) -> list[dict]:
    """Link and hashtag facets with byte offsets."""
    out = []
    for m in re.finditer(r"https?://[^\s)]+", text):
        uri = m.group(0).rstrip(".,!?")
        start = len(text[: m.start()].encode())
        out.append({"index": {"byteStart": start, "byteEnd": start + len(uri.encode())},
                    "features": [{"$type": "app.bsky.richtext.facet#link", "uri": uri}]})
    for m in re.finditer(r"(?:^|\s)(#[^\d\s]\w*)", text):
        tag = m.group(1)
        start = len(text[: m.start(1)].encode())
        out.append({"index": {"byteStart": start, "byteEnd": start + len(tag.encode())},
                    "features": [{"$type": "app.bsky.richtext.facet#tag", "tag": tag[1:]}]})
    return out


def _upload_video(s: dict, video: Path) -> dict:
    aud = "did:web:" + urlparse(s["pds"]).hostname
    auth = request(NAME, "GET", f"{s['pds']}/xrpc/com.atproto.server.getServiceAuth",
                   headers={"Authorization": f"Bearer {s['accessJwt']}"},
                   params={"aud": aud, "lxm": "com.atproto.repo.uploadBlob", "exp": int(time.time()) + 1800})["token"]
    r = request(NAME, "POST", f"{VIDEO}/xrpc/app.bsky.video.uploadVideo", raw=True, timeout=600,
                params={"did": s["did"], "name": video.name}, data=video.read_bytes(),
                headers={"Authorization": f"Bearer {auth}", "Content-Type": "video/mp4"})
    body = r.json() if r.content else {}
    job = body.get("jobStatus", body)
    if r.status_code >= 400 and not (r.status_code == 409 and job.get("jobId")):   # 409 = already uploaded
        raise PlatformError(NAME, r.status_code, body)
    for _ in range(40):
        if job.get("blob"):
            return job["blob"]
        if job.get("state") == "JOB_STATE_FAILED":
            raise PlatformError(NAME, 200, job.get("error") or job)
        base._sleep(5)
        job = request(NAME, "GET", f"{VIDEO}/xrpc/app.bsky.video.getJobStatus",
                      params={"jobId": job["jobId"]}).get("jobStatus", {})
    raise PlatformError(NAME, 0, "video still processing")


def _link_card(s: dict, ctx: dict) -> dict:
    card = {"uri": ctx["link"], "title": clip(ctx.get("title") or "Let Agents Work", 120),
            "description": clip(ctx.get("description") or "", 200)}
    if ctx.get("thumb_url"):
        try:
            img = request(NAME, "GET", ctx["thumb_url"], raw=True, timeout=60)
            if img.status_code == 200 and len(img.content) < 950_000:
                card["thumb"] = request(NAME, "POST", f"{s['pds']}/xrpc/com.atproto.repo.uploadBlob", data=img.content,
                                        headers={"Authorization": f"Bearer {s['accessJwt']}",
                                                 "Content-Type": "image/jpeg"})["blob"]
        except PlatformError:
            pass
    return {"$type": "app.bsky.embed.external", "external": card}


def post(video: Path | None, text: str, ctx: dict) -> dict:
    s = session()
    text = clip(text, LIMIT)
    embed, kind, video_error = None, "text", ""
    if video and Path(video).exists():
        try:
            embed = {"$type": "app.bsky.embed.video", "video": _upload_video(s, Path(video)),
                     "aspectRatio": {"width": 1080, "height": 1920}}
            kind = "video"
        except PlatformError as e:
            video_error = str(e)
    if embed is None and ctx.get("link"):
        embed, kind = _link_card(s, ctx), "link"
    record = {"$type": "app.bsky.feed.post", "text": text, "langs": ["en"],
              "createdAt": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")}
    if f := facets(text):
        record["facets"] = f
    if embed:
        record["embed"] = embed
    out = request(NAME, "POST", f"{s['pds']}/xrpc/com.atproto.repo.createRecord",
                  headers={"Authorization": f"Bearer {s['accessJwt']}"},
                  json={"repo": s["did"], "collection": "app.bsky.feed.post", "record": record})
    rkey = out["uri"].rsplit("/", 1)[-1]
    res = {"remote_id": out["uri"], "url": f"https://bsky.app/profile/{s.get('handle') or s['did']}/post/{rkey}",
           "kind": kind}
    if video_error:
        res["note"] = f"video failed, posted {kind}: {video_error[:150]}"
    return res


def metrics(remote_id: str) -> dict:
    posts = request(NAME, "GET", f"{APPVIEW}/xrpc/app.bsky.feed.getPosts", params={"uris": remote_id}).get("posts", [])
    if not posts:
        return {}
    p = posts[0]
    return {k: p.get(f"{k}Count", 0) for k in ("like", "repost", "reply", "quote")}
