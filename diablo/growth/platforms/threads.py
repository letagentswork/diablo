"""Threads API (graph.threads.com/v1.0): text or video post via container -> publish.

Docs: developers.facebook.com/docs/threads/posts and .../get-started/long-lived-tokens
Scopes: threads_basic, threads_content_publish (+ threads_manage_insights for metrics).
Text <= 500 chars; video MP4/H264 <= 5 min, 1 GB, must be at a public URL (we pass the IG reel's CDN url).
250 posts per profile per 24 h. Long-lived tokens last 60 days; refreshed here weekly (>= 24 h old).
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from ... import db
from ...config import env
from . import base
from .base import PlatformError, clip, request

NAME = "threads"
LIMIT = 500
SECRETS = ["THREADS_USER_ID", "THREADS_TOKEN"]
BASE = "https://graph.threads.com/v1.0"
HOST = "https://graph.threads.com"
KV = "chiron:threads_token"


def missing() -> list[str]:
    return [] if env("THREADS_TOKEN", required=False) else ["THREADS_TOKEN"]


def _fp(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()[:16]


def _state() -> dict:
    with db.connect() as conn:
        raw = db.kv_get(conn, KV)
    return json.loads(raw) if raw else {}


def token() -> str:
    """The freshest token: our refreshed copy, unless the owner put a new THREADS_TOKEN in the secrets."""
    env_tok = env("THREADS_TOKEN")
    st = _state()
    if st.get("token") and st.get("source") == _fp(env_tok):
        return st["token"]
    return env_tok


def expires_at() -> datetime | None:
    st = _state()
    if st.get("expires_at") and st.get("source") == _fp(env("THREADS_TOKEN", required=False) or ""):
        return datetime.fromisoformat(st["expires_at"])
    return None


def refresh(force: bool = False, now: datetime | None = None) -> bool:
    """th_refresh_token at most once a week. Returns True when a new token was stored."""
    env_tok = env("THREADS_TOKEN", required=False)
    if not env_tok:
        return False
    now = now or datetime.now(timezone.utc)
    st = _state()
    if st.get("source") != _fp(env_tok):
        st = {"source": _fp(env_tok), "first_seen": now.isoformat()}
    last = datetime.fromisoformat(st.get("refreshed_at") or st["first_seen"])
    if not force and now - last < timedelta(days=7):
        if "refreshed_at" not in st:
            with db.connect() as conn:
                db.kv_set(conn, KV, json.dumps(st))
        return False
    data = request(NAME, "GET", f"{HOST}/refresh_access_token",
                   params={"grant_type": "th_refresh_token", "access_token": st.get("token") or env_tok})
    st.update(token=data["access_token"], refreshed_at=now.isoformat(),
              expires_at=(now + timedelta(seconds=int(data.get("expires_in", 5184000)))).isoformat())
    with db.connect() as conn:
        db.kv_set(conn, KV, json.dumps(st))
    return True


def user_id() -> str:
    return env("THREADS_USER_ID", required=False) or request(
        NAME, "GET", f"{BASE}/me", params={"fields": "id,username", "access_token": token()})["id"]


def _wait(container: str, tok: str, tries: int = 30) -> None:
    for _ in range(tries):
        st = request(NAME, "GET", f"{BASE}/{container}", params={"fields": "status,error_message", "access_token": tok})
        if st.get("status") in ("FINISHED", "PUBLISHED"):
            return
        if st.get("status") in ("ERROR", "EXPIRED"):
            raise PlatformError(NAME, 200, st.get("error_message") or st)
        base._sleep(10)
    raise PlatformError(NAME, 0, "video container still processing after 5 min")


def _container(uid: str, params: dict, tok: str) -> str:
    c = request(NAME, "POST", f"{BASE}/{uid}/threads", data=params)["id"]
    if params["media_type"] == "VIDEO":
        _wait(c, tok)
    else:
        base._sleep(2)
    return c


def post(video: Path | None, text: str, ctx: dict) -> dict:
    """Video first, from a short-lived public copy of the reel (Meta can't fetch Instagram's CDN urls);
    if Threads still refuses the video, post the text with a link to the Instagram reel instead."""
    from ... import media

    tok, uid = token(), user_id()
    params = {"text": clip(text, LIMIT), "access_token": tok}
    text_only = {**params, "media_type": "TEXT", **({"link_attachment": ctx["link"]} if ctx.get("link") else {})}
    copy = media.public_put(video) if video else None
    video_url = copy[0] if copy else ctx.get("video_url")
    video_error = ""
    try:
        if video_url:
            try:
                c = _container(uid, {**params, "media_type": "VIDEO", "video_url": video_url}, tok)
                kind = "video"
            except PlatformError as e:
                video_error = str(e)
                c, kind = _container(uid, text_only, tok), "text"
        else:
            c, kind = _container(uid, text_only, tok), "text"
        mid = request(NAME, "POST", f"{BASE}/{uid}/threads_publish", data={"creation_id": c, "access_token": tok})["id"]
    finally:
        if copy:
            media.public_delete(copy[1])
    url = ""
    try:
        url = request(NAME, "GET", f"{BASE}/{mid}", params={"fields": "permalink", "access_token": tok}).get("permalink", "")
    except PlatformError:
        pass
    res = {"remote_id": mid, "url": url, "kind": kind}
    if video_error:
        res["note"] = f"video failed, posted link: {video_error[:150]}"
    return res


def metrics(remote_id: str) -> dict:
    data = request(NAME, "GET", f"{BASE}/{remote_id}/insights",
                   params={"metric": "views,likes,replies,reposts,quotes,shares", "access_token": token()}).get("data", [])
    return {m["name"]: (m.get("values") or [{}])[0].get("value", m.get("total_value", {}).get("value")) for m in data}
