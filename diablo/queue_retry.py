"""Queue retry worker: monitors approved reels stuck for over 2 hours and triggers fallback publishing.

This can be run as a standalone script (python -m diablo.queue_retry) or integrated into
the hourly run. It forces fallback publishing (YouTube + Chiron cross-post) for approved
reels that have been waiting too long, regardless of Instagram's block status.
"""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone

from . import db
from .ceo import _post_elsewhere, _local_now
from .config import settings

log = logging.getLogger("diablo.queue_retry")

# A reel is "stuck" if it's been approved for more than this many hours without posting
STUCK_HOURS = 2


def find_stuck_reels() -> list[dict]:
    """Return approved reels that have been waiting for more than STUCK_HOURS without posting."""
    cutoff = datetime.now(timezone.utc) - timedelta(hours=STUCK_HOURS)
    with db.connect() as conn:
        rows = conn.execute("""
            SELECT id, updated_at, status
            FROM reels
            WHERE status = 'approved' AND parent_id IS NULL AND updated_at < ?
            ORDER BY id
        """, (cutoff.isoformat(timespec="seconds"),)).fetchall()
    return [dict(r) for r in rows]


def trigger_fallback_for_reel(reel_id: int) -> dict:
    """Trigger fallback publishing for a single reel. Returns the result."""
    with db.connect() as conn:
        row = conn.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
    if not row:
        return {"reel_id": reel_id, "error": "not found"}
    if row["status"] != "approved":
        return {"reel_id": reel_id, "error": f"not approved (status={row['status']})"}

    log.info("Triggering fallback publishing for reel %d (stuck > %dh)", reel_id, STUCK_HOURS)
    try:
        result = _post_elsewhere(dict(row))
        return {"reel_id": reel_id, "fallback_triggered": result}
    except Exception as e:
        log.exception("Fallback publishing failed for reel %d", reel_id)
        return {"reel_id": reel_id, "error": str(e)}


def retry_stuck_reels(force: bool = False) -> list[dict]:
    """Find and trigger fallback for all stuck approved reels.

    Args:
        force: If True, also retry reels that already had fallback triggered (elsewhere:<id> is set).

    Returns list of results per reel.
    """
    stuck = find_stuck_reels()
    if not stuck:
        log.info("No stuck approved reels found (waiting > %dh)", STUCK_HOURS)
        return []

    results = []
    for r in stuck:
        # Check if fallback was already triggered for this reel
        with db.connect() as conn:
            already = db.kv_get(conn, f"elsewhere:{r['id']}")
        if already and not force:
            results.append({"reel_id": r["id"], "skipped": "fallback already triggered"})
            continue

        res = trigger_fallback_for_reel(r["id"])
        results.append(res)

    return results


def main(force: bool = False) -> int:
    """CLI entry point: python -m diablo.queue_retry [--force]"""
    results = retry_stuck_reels(force=force)
    if results:
        for r in results:
            if "error" in r:
                print(f"❌ Reel #{r['reel_id']}: {r['error']}")
            elif "skipped" in r:
                print(f"⏭ Reel #{r['reel_id']}: {r['skipped']}")
            else:
                print(f"✅ Reel #{r['reel_id']}: fallback triggered")
    else:
        print(f"No stuck reels (approved > {STUCK_HOURS}h without posting)")
    return 0


if __name__ == "__main__":
    import argparse
    import sys

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Retry stuck approved reels via fallback publishing")
    parser.add_argument("--force", action="store_true", help="Also retry reels that already had fallback triggered")
    args = parser.parse_args()
    sys.exit(main(force=args.force))