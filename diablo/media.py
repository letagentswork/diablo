"""Media store: finished videos and images live as assets on one GitHub Release ("media") of this
repo, so any later run (each starts on a clean server) can fetch them back to post.

The repo is PUBLIC (1 Dec 2026), so every asset here is public: only content that gets posted anyway, never
lead/client/owner data. Licensed music goes here only encrypted (production/music.py). Files up to 2 GB. Uses the workflow's GITHUB_TOKEN.
Telegram can't be the store for big files: bots may only download files up to 20 MB.
"""
from __future__ import annotations

import logging
import os
from pathlib import Path

import requests

from .config import ROOT

log = logging.getLogger("diablo.media")
TAG = "media"
_release: dict = {}


def enabled() -> bool:
    return bool(os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_REPOSITORY"))


def _h() -> dict:
    return {"Authorization": f"Bearer {os.environ['GITHUB_TOKEN']}", "Accept": "application/vnd.github+json"}


def _api(path: str) -> str:
    return f"https://api.github.com/repos/{os.environ['GITHUB_REPOSITORY']}/{path}"


def name_for(path: str | Path) -> str:
    """renders/reel-0005/reel.mp4 -> renders__reel-0005__reel.mp4 (asset names can't hold slashes)."""
    p = Path(path)
    try:
        p = p.resolve().relative_to(ROOT.resolve())
    except ValueError:
        pass
    return "__".join(p.parts)


def _get_release() -> dict:
    if _release:
        return _release
    r = requests.get(_api(f"releases/tags/{TAG}"), headers=_h(), timeout=30)
    if r.status_code == 404:
        r = requests.post(_api("releases"), headers=_h(), timeout=30,
                          json={"tag_name": TAG, "name": "Diablo media store", "body": "Rendered reels, carousels and stories.",
                                "draft": False, "prerelease": True})
    r.raise_for_status()
    _release.update(r.json())
    return _release


def _assets() -> dict[str, dict]:
    rel = _get_release()
    out, page = {}, 1
    while True:
        r = requests.get(_api(f"releases/{rel['id']}/assets"), headers=_h(), params={"per_page": 100, "page": page}, timeout=30)
        r.raise_for_status()
        batch = r.json()
        out.update({a["name"]: a for a in batch})
        if len(batch) < 100:
            return out
        page += 1


def put(path: str | Path) -> str | None:
    """Upload (or replace) a file. Returns the asset name, or None when the store isn't available."""
    if not enabled():
        return None
    path = Path(path)
    name = name_for(path)
    try:
        old = _assets().get(name)
        if old:
            requests.delete(_api(f"releases/assets/{old['id']}"), headers=_h(), timeout=30)
        upload = _get_release()["upload_url"].split("{")[0]
        with open(path, "rb") as f:
            r = requests.post(upload, params={"name": name}, data=f, timeout=600,
                              headers={**_h(), "Content-Type": "application/octet-stream"})
        r.raise_for_status()
        return name
    except Exception as e:  # noqa: BLE001
        log.warning("Media upload of %s failed: %s", path, e)
        return None


def restore(path: str | Path) -> bool:
    """Make sure the file exists locally, downloading it from the store if needed."""
    path = Path(path)
    if path.exists():
        return True
    if not enabled():
        return False
    asset = _assets().get(name_for(path))
    if not asset:
        return False
    r = requests.get(_api(f"releases/assets/{asset['id']}"), timeout=600, stream=True,
                     headers={**_h(), "Accept": "application/octet-stream"})
    r.raise_for_status()
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "wb") as f:
        for chunk in r.iter_content(1 << 20):
            f.write(chunk)
    return True


def exists(path: str | Path) -> bool:
    """Is this file safely in the store? (cheap: one asset listing, no download)"""
    if not enabled():
        return False
    try:
        return name_for(path) in _assets()
    except Exception:  # noqa: BLE001
        return False


def _posted_reel_files(cutoff: str) -> set[str]:
    """Asset names of reels posted before `cutoff` (ISO UTC): video, YouTube copy, cover, and their posted
    carousels/stories. Nothing else (music tracks, longform, unposted reels and extras) is ever listed."""
    import json

    from .db import connect

    names: set[str] = set()
    with connect() as db:
        reels = db.execute("SELECT id, video_path, production_json FROM reels WHERE status='posted' "
                           "AND posted_at IS NOT NULL AND posted_at < ?", (cutoff,)).fetchall()
        has_extras = db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='extras'").fetchone()
        for r in reels:
            prod = json.loads(r["production_json"] or "{}")
            for p in (r["video_path"], prod.get("yt_video"), prod.get("cover")):
                if p:
                    names.add(name_for(p))
            if has_extras:
                for x in db.execute("SELECT paths_json FROM extras WHERE reel_id=? AND status='posted'", (r["id"],)):
                    names.update(name_for(p) for p in json.loads(x["paths_json"] or "[]"))
    return names


def prune(older_than_days: int = 30) -> int:
    """Delete store assets of reels posted more than `older_than_days` ago. Returns how many were deleted."""
    from datetime import datetime, timedelta, timezone

    if not enabled():
        return 0
    cutoff = (datetime.now(timezone.utc) - timedelta(days=older_than_days)).isoformat(timespec="seconds")
    old = _posted_reel_files(cutoff)
    if not old:
        return 0
    gone = 0
    for name, asset in _assets().items():
        if name in old:
            r = requests.delete(_api(f"releases/assets/{asset['id']}"), headers=_h(), timeout=30)
            if r.status_code in (204, 404):
                gone += 1
            else:
                log.warning("Couldn't delete media asset %s: %s", name, r.status_code)
    log.info("Media store: deleted %d assets of reels posted over %d days ago", gone, older_than_days)
    return gone


# ---------------------------------------------------------------- short-lived PUBLIC copies (cross-posting)
# Threads only takes a video by URL, and Meta's servers refuse Instagram's own CDN urls ("Blocked by
# fwdproxy destination filter"). So the reel goes on a release of this PUBLIC repo (outside Actions: the guides repo) just
# long enough for Threads or Instagram to fetch it, then the asset is deleted.
PUBLIC_TAG = "crosspost"


def _public_cfg() -> tuple[str, dict] | None:
    from .config import env, settings

    if enabled():  # this repo is public too, and its key is new in every run: it never expires (the guides key did, 29 Dec)
        return _api("").rstrip("/"), _h()
    repo = (settings().get("guides", {}).get("pages_repo") or "").strip().strip("/")
    tok = env("GH_GUIDES_TOKEN", required=False)
    if not repo or not tok:
        return None
    return f"https://api.github.com/repos/{repo}", {"Authorization": f"Bearer {tok}",
                                                     "Accept": "application/vnd.github+json"}


def public_put(path: str | Path) -> tuple[str, int] | None:
    """Upload a public copy. Returns (download url, asset id), or None when it can't."""
    cfg = _public_cfg()
    if not cfg or not Path(path).exists():
        return None
    api, h = cfg
    try:
        r = requests.get(f"{api}/releases/tags/{PUBLIC_TAG}", headers=h, timeout=30)
        if r.status_code == 404:
            r = requests.post(f"{api}/releases", headers=h, timeout=30, json={
                "tag_name": PUBLIC_TAG, "name": "Cross-post handoff",
                "body": "Temporary copies of reels while Threads fetches them; each is deleted right after.",
                "draft": False, "prerelease": True})
        r.raise_for_status()
        rel = r.json()
        name = name_for(path)
        for a in rel.get("assets", []):
            if a["name"] == name:
                requests.delete(f"{api}/releases/assets/{a['id']}", headers=h, timeout=30)
        with open(path, "rb") as f:
            up = requests.post(rel["upload_url"].split("{")[0], params={"name": name}, data=f, timeout=600,
                               headers={**h, "Content-Type": "video/mp4"})
        up.raise_for_status()
        asset = up.json()
        return asset["browser_download_url"], asset["id"]
    except Exception as e:  # noqa: BLE001
        log.warning("Public copy of %s failed: %s", path, e)
        return None


def public_delete(asset_id: int) -> None:
    cfg = _public_cfg()
    if not cfg:
        return
    api, h = cfg
    try:
        requests.delete(f"{api}/releases/assets/{asset_id}", headers=h, timeout=30)
    except Exception as e:  # noqa: BLE001
        log.warning("Deleting public copy %s failed: %s", asset_id, e)
