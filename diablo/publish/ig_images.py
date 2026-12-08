"""Instagram image publishing: carousels and image stories (Graph API, Facebook Login path).

Instagram fetches images itself from a PUBLIC `image_url` (JPEG, <= 8 MB); the resumable
rupload path only exists for video. To stay $0 with no extra accounts, each image is first
uploaded to the linked Facebook Page as an UNPUBLISHED photo (`POST /{page-id}/photos`,
published=false): nothing appears on the Page, Facebook serves it from its CDN, and
unpublished photos are deleted by Facebook after ~24 h (we also delete them after posting).
Needs `pages_manage_posts` on the token (see docs/integration/carousels.md).
"""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Callable

import requests

from .. import meta
from ..config import env
from .instagram import _post, check_not_blocked, publish_container, wait_until_ready

log = logging.getLogger("diablo.ig_images")
MAX_BYTES = 8 * 1024 * 1024
Hoster = Callable[[str], str]  # local path -> public https URL


def page_id() -> str:
    """META_PAGE_ID if set, else ask Graph who the Page token belongs to."""
    return env("META_PAGE_ID", required=False) or meta.get("me", {"fields": "id"})["id"]


def _check(path: str) -> None:
    p = Path(path)
    if p.suffix.lower() not in (".jpg", ".jpeg"):
        raise ValueError(f"Instagram only accepts JPEG images: {p.name}")
    if p.stat().st_size > MAX_BYTES:
        raise ValueError(f"{p.name} is over Instagram's 8 MB limit")


def host_on_page(path: str) -> tuple[str, str]:
    """Upload as an unpublished Page photo. Returns (public CDN url, photo id)."""
    with open(path, "rb") as f:
        r = requests.post(f"{meta.base_url()}/{page_id()}/photos",
                          data={"published": "false", "access_token": meta.access_token()},
                          files={"source": (Path(path).name, f, "image/jpeg")}, timeout=120)
    data = r.json()
    if r.status_code >= 400 or "error" in data:
        raise meta.GraphError(r.status_code, data)
    photo = data["id"]
    images = meta.get(photo, {"fields": "images"}).get("images") or []
    if not images:
        raise RuntimeError(f"Facebook returned no image URL for photo {photo}")
    best = max(images, key=lambda i: i.get("width", 0))  # the original-size rendition
    return best["source"], photo


def _delete(photo_id: str) -> None:
    try:
        requests.delete(f"{meta.base_url()}/{photo_id}", params={"access_token": meta.access_token()}, timeout=60)
    except requests.RequestException:
        pass  # Facebook removes unpublished photos within ~24 h anyway


def _urls(paths: list[str], hoster: Hoster | None) -> tuple[list[str], list[str]]:
    urls, temp = [], []
    for p in paths:
        _check(p)
        if hoster:
            urls.append(hoster(p))
        else:
            url, photo = host_on_page(p)
            urls.append(url)
            temp.append(photo)
    return urls, temp


def _publish(container_id: str, caption: str = "") -> str:
    wait_until_ready(container_id, timeout_s=300, every_s=5)
    return publish_container(container_id, caption)


def publish_carousel(image_paths: list[str], caption: str, hoster: Hoster | None = None) -> str:
    """2-10 JPEGs (4:5) -> one carousel post. Returns the published media id."""
    if not 2 <= len(image_paths) <= 10:
        raise ValueError("a carousel needs 2-10 images")
    check_not_blocked()
    ig = env("IG_USER_ID")
    urls, temp = _urls(image_paths, hoster)
    try:
        children = []
        for u in urls:
            c = _post(f"{ig}/media", {"image_url": u, "is_carousel_item": "true"})["id"]
            wait_until_ready(c, timeout_s=300, every_s=5)
            children.append(c)
        parent = _post(f"{ig}/media", {"media_type": "CAROUSEL", "children": ",".join(children), "caption": caption[:2200]})["id"]
        media_id = _publish(parent, caption[:2200])
    finally:
        for t in temp:
            _delete(t)
    log.info("Published carousel %s (%d slides)", media_id, len(urls))
    return media_id


def publish_story(image_path: str, hoster: Hoster | None = None) -> str:
    """One 9:16 JPEG -> one story frame. Returns the published media id.
    The API cannot add stickers (link, poll, mention), so the image carries the call to action."""
    check_not_blocked()
    urls, temp = _urls([image_path], hoster)
    try:
        c = _post(f"{env('IG_USER_ID')}/media", {"image_url": urls[0], "media_type": "STORIES"})["id"]
        media_id = _publish(c)
    finally:
        for t in temp:
            _delete(t)
    log.info("Published story %s", media_id)
    return media_id


def publishing_quota() -> dict:
    """{'quota_usage': n, 'config': {'quota_total': 100, ...}}: 100 API posts per 24 h; a carousel counts as one."""
    data = meta.get(f"{env('IG_USER_ID')}/content_publishing_limit", {"fields": "quota_usage,config"}).get("data") or [{}]
    return data[0]
