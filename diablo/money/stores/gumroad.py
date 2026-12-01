"""Gumroad (API v2, https://gumroad.com/api): the only store here whose API creates a full product.

Create: POST /v2/files/presign -> PUT parts to S3 (keep ETags) -> POST /v2/files/complete -> file_url;
POST /v2/products (name, price in cents, description HTML, custom_permalink, files[][url]) -> product.short_url;
POST /v2/products/:id/covers (public image url). Sales: GET /v2/sales?after=YYYY-MM-DD&page_key=...
Token scopes: edit_products, view_sales. Fee 10% + $0.50 per sale (direct link); INR bank payout for India.
"""
from __future__ import annotations

import math
from datetime import datetime, timezone
from pathlib import Path

from ...config import env

NAME = "gumroad"
AUTO_CREATE = True
API = "https://api.gumroad.com/v2"
MAX_PAGES = 5


def needs() -> list[str]:
    return [] if env("GUMROAD_TOKEN", required=False) else ["GUMROAD_TOKEN"]


def configured() -> bool:
    return not needs()


def _h() -> dict:
    return {"Authorization": f"Bearer {env('GUMROAD_TOKEN')}"}


def _call(method: str, path: str, **kw) -> dict:
    from . import StoreError, request

    r = request(method, f"{API}{path}", headers=_h(), **kw)
    try:
        data = r.json()
    except ValueError:
        data = {}
    if r.status_code >= 400 or not data.get("success", False):
        raise StoreError(f"gumroad {method} {path}: HTTP {r.status_code} {str(data.get('message', ''))[:120]}")
    return data


def upload_file(path: Path) -> str:
    """Multipart upload through Gumroad's presigned S3 URLs. Returns the file_url to attach."""
    from . import StoreError, request

    size = path.stat().st_size
    pre = _call("POST", "/files/presign", data={"filename": path.name, "file_size": size})
    parts = sorted(pre.get("parts") or [], key=lambda p: p["part_number"])
    if not parts:
        raise StoreError("gumroad presign returned no parts")
    chunk = math.ceil(size / len(parts)) or 1
    done = []
    with open(path, "rb") as f:
        for p in parts:
            r = request("PUT", p["presigned_url"], data=f.read(chunk), timeout=300)
            if r.status_code >= 400:
                raise StoreError(f"gumroad part {p['part_number']} upload: HTTP {r.status_code}")
            done.append({"part_number": p["part_number"], "etag": r.headers.get("ETag", "").strip('"')})
    out = _call("POST", "/files/complete", json={"upload_id": pre["upload_id"], "key": pre["key"], "parts": done})
    return out.get("file_url") or pre["file_url"]


def create_product(product: dict) -> str | None:
    if not configured():
        return None
    file_url = upload_file(Path(product["zip_path"]))
    body = {"name": product["title"], "price": int(round(product["price_usd"] * 100)), "price_currency_type": "usd",
            "description": product.get("description_html") or product.get("description_md", ""),
            "custom_permalink": product["slug"], "custom_summary": product.get("summary", "")[:200],
            "files": [{"url": file_url}], "published": True}
    data = _call("POST", "/products", json=body)
    p = data.get("product") or {}
    if product.get("cover_url") and p.get("id"):
        try:
            _call("POST", f"/products/{p['id']}/covers", data={"url": product["cover_url"]})
        except Exception:  # noqa: BLE001 - a missing cover must not undo the listing
            pass
    return p.get("short_url") or (f"https://gumroad.com/l/{p['custom_permalink']}" if p.get("custom_permalink") else None)


def retire(store_url: str, product: dict) -> bool:
    """Unpublish (PUT /products/:id/disable). Finds the id by permalink."""
    if not configured():
        return False
    for p in _call("GET", "/products").get("products") or []:
        if p.get("custom_permalink") == product["slug"] or (p.get("short_url") and p["short_url"] == store_url):
            _call("PUT", f"/products/{p['id']}/disable")
            return True
    return False


def list_sales(since: str) -> list[dict]:
    from . import reel_from

    if not configured():
        return []
    after = since[:10]
    params: dict = {"after": after}
    out: list[dict] = []
    for _ in range(MAX_PAGES):
        data = _call("GET", "/sales", params=params)
        for s in data.get("sales") or []:
            cents = s.get("price") or 0
            at = s.get("created_at") or datetime.now(timezone.utc).isoformat()
            ref = s.get("custom_permalink") or s.get("permalink") or s.get("product_permalink") or s.get("product_name")
            reel = reel_from(s.get("utm_campaign"), s.get("utm_content"), s.get("referrer"))
            cur = (s.get("currency") or "usd").upper()
            out.append({"id": str(s["id"]), "kind": "sale", "amount": cents / 100, "currency": cur, "at": at,
                        "product_ref": ref, "product_name": s.get("product_name"), "reel_id": reel})
            refunded = (s.get("refunded_cents") or (cents if s.get("refunded") else 0)) or 0
            if refunded:
                out.append({"id": f"{s['id']}:refund", "kind": "refund", "amount": -refunded / 100, "currency": cur,
                            "at": at, "product_ref": ref, "product_name": s.get("product_name"), "reel_id": reel})
        if not data.get("next_page_key"):
            break
        params = {"after": after, "page_key": data["next_page_key"]}
    return out


def manual_steps(product: dict) -> str:
    return ("Gumroad: connect GUMROAD_TOKEN and Ultima lists it automatically; or by hand: gumroad.com/products/new "
            f"→ Digital product '{product['title']}' at ${product['price_usd']:g} → upload {product['zip_path']} "
            f"and cover {product['cover_path']} → Publish.")
