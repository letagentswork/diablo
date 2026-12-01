"""Shared HTTP helper and error type for Chiron's platform adapters.

Every adapter module exposes:
  NAME: str, LIMIT: int (caption chars), SECRETS: list[str]
  missing() -> list[str]            env vars still needed (empty = ready)
  post(video: Path | None, text: str, ctx: dict) -> {"remote_id", "url", "kind"}
  metrics(remote_id: str) -> dict   best effort, {} when the API gives nothing
ctx carries: reel_id, link (IG permalink or guide url), video_url (public CDN url of the IG reel),
thumb_url, title, pdf (optional carousel PDF path).
"""
from __future__ import annotations

import time

import requests

from ...config import env


class PlatformError(RuntimeError):
    def __init__(self, platform: str, status: int, detail):
        self.platform, self.status, self.detail = platform, status, detail
        super().__init__(f"{platform} {status}: {str(detail)[:300]}")


def _sleep(seconds: float) -> None:  # patched in tests
    time.sleep(seconds)


def request(platform: str, method: str, url: str, *, retries: int = 3, raw: bool = False, **kw):
    """HTTP with retries on network errors, 429 and 5xx. Returns parsed JSON ({} if empty) or the Response."""
    kw.setdefault("timeout", 120)
    r = None
    for attempt in range(retries):
        try:
            r = requests.request(method, url, **kw)
        except requests.RequestException as e:
            if attempt == retries - 1:
                raise PlatformError(platform, 0, f"network: {e}")
            _sleep(2 ** attempt * 3)
            continue
        if r.status_code < 500 and r.status_code != 429:
            break
        _sleep(2 ** attempt * 3)
    if raw:
        return r
    try:
        data = r.json() if r.content else {}
    except ValueError:
        data = {"text": r.text[:300]}
    if r.status_code >= 400 or (isinstance(data, dict) and "error" in data and data.get("error")):
        raise PlatformError(platform, r.status_code, data)
    return data


def missing(*names: str) -> list[str]:
    return [n for n in names if not env(n, required=False)]


def clip(text: str, limit: int) -> str:
    """Trim to `limit` characters at a word boundary (code points >= graphemes, so it is safe for Bluesky)."""
    text = (text or "").strip()
    if len(text) <= limit:
        return text
    cut = text[: limit - 1].rsplit(" ", 1)[0].rstrip(" ,.;:-")
    return cut + "…"
