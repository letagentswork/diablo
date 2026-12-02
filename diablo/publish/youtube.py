"""YouTube Shorts publishing through the YouTube Data API v3, using plain `requests`.

Auth: OAuth 2.0 installed-app refresh token (GitHub secrets YT_CLIENT_ID, YT_CLIENT_SECRET,
YT_REFRESH_TOKEN; create it once with `python -m diablo.publish.youtube_auth`).
A vertical video up to 3 minutes long becomes a Short automatically; "#Shorts" is added as a hint.
"""
from __future__ import annotations

import json
import logging
import mimetypes
import os
import time
from typing import Any, Iterable, Mapping

import requests

from ..config import env

log = logging.getLogger("diablo.youtube")

TOKEN_URL = "https://oauth2.googleapis.com/token"
API = "https://www.googleapis.com/youtube/v3"
UPLOAD_API = "https://www.googleapis.com/upload/youtube/v3"
SCOPES = (
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)
CATEGORY_SCIENCE_TECH = "28"
TITLE_MAX = 100            # characters
DESCRIPTION_MAX = 5000     # bytes
TAGS_MAX = 500             # characters, all tags together (tags with spaces count their quotes)
CHUNK = 8 * 1024 * 1024    # 8 MiB: a multiple of 256 KiB, as the resumable protocol requires
RETRY_STATUS = {500, 502, 503, 504}
IG_HANDLE = "@letagentswork"

_token: dict[str, Any] = {}  # per-run cache: {"value": str, "expires": epoch seconds}


class YouTubeError(RuntimeError):
    def __init__(self, status: int, data: Any):
        self.status, self.data = status, data
        err = data.get("error") if isinstance(data, dict) else None
        if not isinstance(err, dict):
            err = {"message": str(err or data)}
        self.reason = ((err.get("errors") or [{}])[0] or {}).get("reason", "")
        super().__init__(f"YouTube API {status}: {self.reason} {err.get('message', '')}".replace("  ", " ").strip())


def _json(r: requests.Response) -> Any:
    try:
        return r.json()
    except ValueError:
        return {"error": {"message": (r.text or "")[:300]}}


# ---------- auth ----------

def access_token(force: bool = False) -> str:
    """Swap the refresh token for an access token, cached until a minute before expiry."""
    if not force and _token.get("value") and _token.get("expires", 0) > time.time() + 60:
        return _token["value"]
    r = requests.post(TOKEN_URL, data={
        "client_id": env("YT_CLIENT_ID"),
        "client_secret": env("YT_CLIENT_SECRET"),
        "refresh_token": env("YT_REFRESH_TOKEN"),
        "grant_type": "refresh_token",
    }, timeout=30)
    data = _json(r)
    if r.status_code >= 400 or "access_token" not in data:
        # invalid_grant = token revoked/expired: rerun youtube_auth and update the secret.
        raise YouTubeError(r.status_code, {"error": {"message": data.get("error_description") or data.get("error"),
                                                    "errors": [{"reason": data.get("error", "")}]}})
    _token.update(value=data["access_token"], expires=time.time() + int(data.get("expires_in", 3600)))
    return _token["value"]


_gtoken: dict = {}


def google_access_token(force: bool = False) -> str:
    """Access token for Drive + Gmail: the second Google login (GOOGLE_REFRESH_TOKEN), because Google won't put
    YouTube and Drive/Gmail permissions in one sign-in. Falls back to the YouTube login if it isn't set."""
    refresh = env("GOOGLE_REFRESH_TOKEN", required=False)
    if not refresh:
        return access_token(force)
    if not force and _gtoken.get("value") and _gtoken.get("expires", 0) > time.time() + 60:
        return _gtoken["value"]
    r = requests.post(TOKEN_URL, data={"client_id": env("YT_CLIENT_ID"), "client_secret": env("YT_CLIENT_SECRET"),
                                       "refresh_token": refresh, "grant_type": "refresh_token"}, timeout=30)
    data = _json(r)
    if r.status_code >= 400 or "access_token" not in data:
        raise YouTubeError(r.status_code, {"error": {"message": data.get("error_description") or data.get("error"),
                                                    "errors": [{"reason": data.get("error", "")}]}})
    _gtoken.update(value=data["access_token"], expires=time.time() + int(data.get("expires_in", 3600)))
    return _gtoken["value"]


def _call(method: str, url: str, retries: int = 3, **kw) -> requests.Response:
    """Authorised request; refreshes the token once on 401 and retries 5xx/429 with backoff."""
    base_headers = kw.pop("headers", {})
    timeout = kw.pop("timeout", 60)
    refreshed, r = False, None
    for attempt in range(retries + 1):
        headers = {**base_headers, "Authorization": f"Bearer {access_token()}"}
        try:
            r = requests.request(method, url, headers=headers, timeout=timeout, **kw)
        except (requests.ConnectionError, requests.Timeout):
            if attempt == retries:
                raise
            time.sleep(2 ** attempt)
            continue
        if r.status_code == 401 and not refreshed:
            refreshed = True
            access_token(force=True)
            continue
        if (r.status_code in RETRY_STATUS or r.status_code == 429) and attempt < retries:
            time.sleep(2 ** attempt)
            continue
        if r.status_code >= 400:
            raise YouTubeError(r.status_code, _json(r))
        return r
    raise YouTubeError(r.status_code if r is not None else 0, _json(r) if r is not None else {})


def api(method: str, path: str, params: dict | None = None, body: dict | None = None) -> dict:
    """Call a Data API v3 endpoint, e.g. api("GET", "videos", {"part": "statistics", "id": "x"})."""
    r = _call(method, f"{API}/{path.lstrip('/')}", params=params, json=body)
    return _json(r) if r.content else {}


# ---------- metadata ----------

def _clean(text: str) -> str:
    return (text or "").replace("<", "").replace(">", "").strip()


def shorts_title(title: str) -> str:
    """Strip < > (refused by YouTube) and cut to 100 characters on a word boundary."""
    t = " ".join(_clean(title).split()) or "Let Agents Work"
    if len(t) <= TITLE_MAX:
        return t
    cut = t[: TITLE_MAX - 1].rsplit(" ", 1)[0]
    return cut.rstrip(" ,.:;-") + "…"


def _tags(words: Iterable[str]) -> list[str]:
    out, total = [], 0
    for w in words:
        tag = _clean(str(w)).lstrip("#").strip()
        if not tag or tag.lower() in (t.lower() for t in out):
            continue
        cost = len(tag) + (2 if " " in tag else 0) + (1 if out else 0)  # quotes + comma
        if total + cost > TAGS_MAX:
            break
        out.append(tag)
        total += cost
    return out


def _limit_bytes(text: str, limit: int = DESCRIPTION_MAX) -> str:
    raw = text.encode("utf-8")
    return text if len(raw) <= limit else raw[:limit].decode("utf-8", "ignore").rstrip()


def build_metadata(reel_row: Mapping, guide_url: str | None = None) -> tuple[str, str, list[str]]:
    """(title, description, tags) for a `reels` row (sqlite Row or dict).

    Description = caption + the comment-keyword guide CTA (+ guide URL) + hashtags, with #Shorts first.
    """
    row = dict(reel_row)
    script = row.get("script_json") or {}
    if isinstance(script, str):
        script = json.loads(script or "{}")
    title = shorts_title(script.get("title") or script.get("hook") or row.get("keyword") or "")
    if row.get("id"):
        from .. import series

        label = series.part_label(row["id"], count=False)  # numbered when it went out on Instagram
        if label and len(title) + len(label) + 3 <= 100:
            title = f"{title} | {label}"

    hashtags = script.get("hashtags") or []
    if isinstance(hashtags, str):
        hashtags = hashtags.replace(",", " ").split()
    tags = ["#" + t.lstrip("#") for t in hashtags if t.strip("# ")]
    if not any(t.lower() == "#shorts" for t in tags):
        tags.insert(0, "#Shorts")

    parts = [_clean(script.get("caption") or script.get("hook") or "")]
    keyword = (row.get("keyword") or "").strip()
    if keyword:
        cta = f'Comment "{keyword.upper()}" on Instagram {IG_HANDLE} for the free guide.'
        if guide_url:
            cta += f"\nOr grab it here: {guide_url}"
        parts.append(_clean(cta))
    elif guide_url:
        parts.append(f"Free guide: {guide_url}")
    parts.append(" ".join(dict.fromkeys(tags)))  # YouTube shows the first 3 hashtags above the title
    description = _limit_bytes("\n\n".join(p for p in parts if p))

    words = [t.lstrip("#") for t in tags if t.lower() != "#shorts"]
    words += ["AI agents", "AI automation", "Let Agents Work"]
    return title, description, _tags(words)


# ---------- upload ----------

def _start_session(size: int, mime: str, metadata: dict) -> str:
    r = _call("POST", f"{UPLOAD_API}/videos",
              params={"uploadType": "resumable", "part": "snippet,status"},
              headers={"Content-Type": "application/json; charset=UTF-8",
                       "X-Upload-Content-Length": str(size), "X-Upload-Content-Type": mime},
              data=json.dumps(metadata))
    location = r.headers.get("Location")
    if not location:
        raise YouTubeError(r.status_code, {"error": {"message": "no upload session URI returned"}})
    return location


def _upload_status(session: str, size: int) -> tuple[int | None, dict]:
    """Ask how many bytes YouTube holds: (next offset, {}) or (None, video) if the upload already finished."""
    r = requests.put(session, headers={"Authorization": f"Bearer {access_token()}",
                                       "Content-Length": "0", "Content-Range": f"bytes */{size}"}, timeout=60)
    if r.status_code in (200, 201):
        return None, _json(r)
    if r.status_code == 308:
        rng = r.headers.get("Range")
        return (int(rng.rsplit("-", 1)[1]) + 1 if rng else 0), {}
    raise YouTubeError(r.status_code, _json(r))


def _send(session: str, path: str, size: int, mime: str, chunk: int, max_errors: int = 6) -> dict:
    offset, errors = 0, 0
    with open(path, "rb") as f:
        while True:
            f.seek(offset)
            data = f.read(chunk)
            end = offset + len(data) - 1
            headers = {"Authorization": f"Bearer {access_token()}", "Content-Type": mime,
                       "Content-Length": str(len(data)), "Content-Range": f"bytes {offset}-{end}/{size}"}
            try:
                r = requests.put(session, headers=headers, data=data, timeout=600)
                status = r.status_code
            except (requests.ConnectionError, requests.Timeout):
                r, status = None, 0
            if status in (200, 201):
                return _json(r)
            if status == 308:
                rng = r.headers.get("Range")
                offset = int(rng.rsplit("-", 1)[1]) + 1 if rng else 0
                errors = 0
                continue
            if status == 0 or status in RETRY_STATUS or status == 401:
                errors += 1
                if errors > max_errors:
                    raise YouTubeError(status, {"error": {"message": "upload kept failing"}})
                if status == 401:
                    access_token(force=True)
                retry_after = r.headers.get("Retry-After") if r is not None else None
                time.sleep(float(retry_after) if retry_after and retry_after.isdigit() else min(2 ** errors, 60))
                got, video = _upload_status(session, size)
                if got is None:  # it finished after all
                    return video
                offset = got
                continue
            raise YouTubeError(status, _json(r))  # 404 = session expired, other 4xx = permanent


def upload_short(video_path: str, title: str, description: str, tags: list[str] | None = None,
                 made_for_kids: bool = False, privacy: str = "public",
                 category_id: str = CATEGORY_SCIENCE_TECH, synthetic_media: bool = False,
                 chunk_size: int = CHUNK) -> str:
    """Upload a vertical video of 3 minutes or less as a Short. Returns the video id.

    Resumable, chunked upload; retries 5xx and dropped connections from the last confirmed byte,
    and restarts the session once if it expired (404). Costs about 100 quota units, drawn from the
    separate upload bucket of 100 calls a day.
    """
    if privacy not in ("public", "unlisted", "private"):
        raise ValueError("privacy must be public, unlisted or private")
    if chunk_size % (256 * 1024):
        raise ValueError("chunk_size must be a multiple of 256 KiB")
    title = shorts_title(title)
    description = _clean(description)
    if "#shorts" not in (title + " " + description).lower():
        description = (description + "\n\n#Shorts").strip()
    metadata = {
        "snippet": {"title": title, "description": _limit_bytes(description),
                    "tags": _tags(tags or []), "categoryId": str(category_id)},
        "status": {"privacyStatus": privacy, "selfDeclaredMadeForKids": bool(made_for_kids),
                   "embeddable": True, "containsSyntheticMedia": bool(synthetic_media)},
    }
    size = os.path.getsize(video_path)
    mime = mimetypes.guess_type(video_path)[0] or "video/mp4"
    for attempt in range(2):
        session = _start_session(size, mime, metadata)
        try:
            video = _send(session, video_path, size, mime, chunk_size)
            break
        except YouTubeError as e:
            if e.status == 404 and attempt == 0:
                log.warning("Upload session expired; starting a new one")
                continue
            raise
    video_id = video["id"]
    log.info("Uploaded YouTube Short %s (%s)", video_id, privacy)
    return video_id


def publish(reel_row: Mapping, guide_url: str | None = None, privacy: str = "public") -> str:
    """Upload the reel row's video_path with metadata from build_metadata(). Returns the video id."""
    row = dict(reel_row)
    if not row.get("video_path"):
        raise ValueError(f"reel {row.get('id')} has no video_path")
    title, description, tags = build_metadata(row, guide_url)
    return upload_short(row["video_path"], title, description, tags, privacy=privacy)


def set_thumbnail(video_id: str, image_path: str) -> bool:
    """Set a custom thumbnail (JPEG/PNG, max 50 MB; 9:16 suits Shorts). Returns False instead of failing
    when the channel is not verified (403) or the video is still processing. Costs 50 units."""
    mime = mimetypes.guess_type(image_path)[0] or "image/jpeg"
    with open(image_path, "rb") as f:
        data = f.read()
    try:
        _call("POST", f"{UPLOAD_API}/thumbnails/set", params={"videoId": video_id, "uploadType": "media"},
              headers={"Content-Type": mime}, data=data, timeout=120)
        return True
    except YouTubeError as e:
        if e.status in (400, 403, 404, 409, 429):
            log.warning("Thumbnail skipped for %s: %s (custom thumbnails need a phone-verified channel)",
                        video_id, e)
            return False
        raise


# ---------- stats and comments ----------

def video_stats(video_ids: Iterable[str]) -> dict[str, dict[str, int]]:
    """{video_id: {views, likes, comments}} via videos.list (1 unit per 50 ids). Unknown ids are left out."""
    ids = [v for v in dict.fromkeys(video_ids) if v]
    out: dict[str, dict[str, int]] = {}
    for i in range(0, len(ids), 50):
        data = api("GET", "videos", {"part": "statistics", "id": ",".join(ids[i:i + 50]), "maxResults": 50})
        for item in data.get("items", []):
            s = item.get("statistics", {})
            out[item["id"]] = {"views": int(s.get("viewCount", 0)), "likes": int(s.get("likeCount", 0)),
                               "comments": int(s.get("commentCount", 0))}
    return out


def list_recent_comments(video_id: str, max_results: int = 50, page_token: str | None = None) -> list[dict]:
    """Newest top-level comments: [{id, author, author_channel_id, text, published_at, like_count, reply_count,
    can_reply}]. `id` is what reply_to_comment() takes. Returns [] when comments are disabled."""
    params = {"part": "snippet", "videoId": video_id, "order": "time", "textFormat": "plainText",
              "maxResults": max(1, min(max_results, 100))}
    if page_token:
        params["pageToken"] = page_token
    try:
        data = api("GET", "commentThreads", params)
    except YouTubeError as e:
        if e.status == 403 and e.reason == "commentsDisabled":
            return []
        raise
    out = []
    for item in data.get("items", []):
        sn = item.get("snippet", {})
        top = sn.get("topLevelComment", {})
        c = top.get("snippet", {})
        out.append({
            "id": top.get("id") or item.get("id"),
            "thread_id": item.get("id"),
            "author": c.get("authorDisplayName"),
            "author_channel_id": (c.get("authorChannelId") or {}).get("value"),
            "text": c.get("textDisplay") or c.get("textOriginal") or "",
            "published_at": c.get("publishedAt"),
            "like_count": int(c.get("likeCount", 0)),
            "reply_count": int(sn.get("totalReplyCount", 0)),
            "can_reply": bool(sn.get("canReply", True)),
        })
    return out


def reply_to_comment(parent_id: str, text: str) -> str:
    """Reply to a top-level comment as the channel. Returns the new comment id. Costs 50 units."""
    text = (text or "").strip()
    if not text:
        raise ValueError("reply text is empty")
    data = api("POST", "comments", {"part": "snippet"}, {"snippet": {"parentId": parent_id, "textOriginal": text}})
    return data["id"]
