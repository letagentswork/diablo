"""Store adapters for Ultima. One small module per store, same interface:

- NAME (str), AUTO_CREATE (bool: the store's API can create a product with its file)
- configured() -> bool                      account/keys present
- create_product(product: dict) -> str|None public product URL, or None = "manual upload needed"
- list_sales(since: str) -> list[dict]      since = ISO time; each sale:
      {"id", "kind": "sale"|"refund", "amount", "currency", "at", "product_ref", "reel_id"}
- manual_steps(product) -> str              browser steps for the lead when create_product returns None
- needs() -> list[str]                      env vars still missing (for status lines/health)

`product` is a dict: id, slug, title, tier, price_usd, price_inr, description_md, description_html,
summary, zip_path, pdf_path, cover_path, cover_square_path, cover_url.
"""
from __future__ import annotations

import re
import time

import requests

from . import gumroad, payhip, razorpay

ALL = {m.NAME: m for m in (gumroad, payhip, razorpay)}

_REEL_RE = (re.compile(r"reel[-_](\d+)", re.I), re.compile(r"/guides/(\d{3,5})-", re.I))


class StoreError(RuntimeError):
    pass


def request(method: str, url: str, tries: int = 3, **kw) -> requests.Response:
    """HTTP with small retries on network errors / 429 / 5xx. Never logs credentials."""
    kw.setdefault("timeout", 60)
    for attempt in range(tries):
        try:
            r = requests.request(method, url, **kw)
        except requests.RequestException as e:
            if attempt == tries - 1:
                raise StoreError(f"{method} {url.split('?')[0]} failed: {type(e).__name__}") from None
        else:
            if r.status_code not in (429, 500, 502, 503, 504) or attempt == tries - 1:
                return r
        time.sleep(2 * (attempt + 1))
    raise StoreError("unreachable")  # pragma: no cover


def reel_from(*texts) -> int | None:
    """Reel id from a UTM value ('reel-12') or a guides-site referrer ('/guides/0012-inbox/')."""
    for t in texts:
        if not t:
            continue
        for rx in _REEL_RE:
            m = rx.search(str(t))
            if m:
                return int(m.group(1))
    return None
