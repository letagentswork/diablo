"""Razorpay (India, UPI): the owner makes one Payment Page per product in the dashboard (no create-page
endpoint in the public API reference); Ultima reads captured payments with GET /v1/payments?from=&to=&count=&skip=
(Basic auth key_id:key_secret, amounts in paise) and matches them to products by page title/notes.
Fees (standard plan): ~2% domestic incl. UPI, ~3% international, + 18% GST on the fee. Needs business KYC.
"""
from __future__ import annotations

from datetime import datetime, timezone

from ...config import env

NAME = "razorpay"
AUTO_CREATE = False
API = "https://api.razorpay.com/v1"
PAGE = 100
MAX_PAGES = 5


def needs() -> list[str]:
    return [k for k in ("RAZORPAY_KEY_ID", "RAZORPAY_KEY_SECRET") if not env(k, required=False)]


def configured() -> bool:
    return not needs()


def create_product(product: dict) -> str | None:
    return None


def _ts(iso: str) -> int:
    d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
    return int((d if d.tzinfo else d.replace(tzinfo=timezone.utc)).timestamp())


def list_sales(since: str) -> list[dict]:
    from . import StoreError, reel_from, request

    if not configured():
        return []
    auth = (env("RAZORPAY_KEY_ID"), env("RAZORPAY_KEY_SECRET"))
    out: list[dict] = []
    for page in range(MAX_PAGES):
        r = request("GET", f"{API}/payments", auth=auth,
                    params={"from": _ts(since), "count": PAGE, "skip": page * PAGE})
        if r.status_code >= 400:
            raise StoreError(f"razorpay payments: HTTP {r.status_code}")
        items = (r.json() or {}).get("items") or []
        for p in items:
            if p.get("status") not in ("captured", "refunded"):
                continue
            notes = p.get("notes") if isinstance(p.get("notes"), dict) else {}
            at = datetime.fromtimestamp(int(p.get("created_at") or 0), timezone.utc).isoformat()
            ref = notes.get("product") or notes.get("slug") or p.get("description")
            reel = reel_from(notes.get("utm_campaign"), notes.get("reel"))
            cur = (p.get("currency") or "INR").upper()
            out.append({"id": p["id"], "kind": "sale", "amount": (p.get("amount") or 0) / 100, "currency": cur,
                        "at": at, "product_ref": ref, "product_name": p.get("description"), "reel_id": reel})
            if p.get("amount_refunded"):
                out.append({"id": f"{p['id']}:refund", "kind": "refund", "amount": -p["amount_refunded"] / 100,
                            "currency": cur, "at": at, "product_ref": ref, "product_name": p.get("description"),
                            "reel_id": reel})
        if len(items) < PAGE:
            break
    return out


def manual_steps(product: dict) -> str:
    return (f"Razorpay: dashboard.razorpay.com → Payment Pages → Create → 'Digital product'. Title exactly "
            f"'{product['title']}', fixed amount ₹{product['price_inr']}. Add a hidden note field 'product' = "
            f"'{product['slug']}'. Upload {product['zip_path']} as the delivered file (or set the success "
            f"message to its download link). Publish, then ultima.complete_listing(task_id, url).")
