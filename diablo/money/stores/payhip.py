"""Payhip: public API only covers coupons and license keys (payhip.com/api-reference); no product creation
and no sales list. Sales arrive only as webhooks (paid/refunded), which a scheduled GitHub Actions run
cannot receive. So Payhip is a manual-listing store: Ultima files a browser task; sales are entered with
`ultima.record_manual_sale(...)` (or picked up later by a webhook relay). Fee: 5% on Free Forever plan
+ PayPal/Stripe processing.
"""
from __future__ import annotations

from ...config import env, settings

NAME = "payhip"
AUTO_CREATE = False


def _cfg() -> dict:
    try:
        return (settings().get("ultima") or {}).get("payhip") or {}
    except Exception:  # noqa: BLE001
        return {}


def needs() -> list[str]:
    return []


def configured() -> bool:
    """'Configured' = the owner told us the store exists (settings ultima.payhip.store_url or PAYHIP_STORE_URL)."""
    return bool(_cfg().get("store_url") or env("PAYHIP_STORE_URL", required=False))


def create_product(product: dict) -> str | None:
    return None


def list_sales(since: str) -> list[dict]:
    return []


def manual_steps(product: dict) -> str:
    return (f"Payhip: payhip.com → Products → Add new → Digital product. Title '{product['title']}', price "
            f"${product['price_usd']:g}. Upload {product['zip_path']}; cover {product['cover_path']}. "
            f"Paste the description from {product.get('copy_path', 'copy.md')}. Publish, then send the product URL "
            f"back with ultima.complete_listing(task_id, url).")
