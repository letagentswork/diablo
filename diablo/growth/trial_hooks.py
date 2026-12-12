"""Trial Hooks Pipeline for Chiron: schedules 3 hook variation trial reels sequentially
and tracks 48-hour performance metrics to identify the winning hook.

Flow:  schedule_trial_reels(parent_reel_id) -> plans 3 hook variants -> schedules sequential posting
       -> after 48h, evaluate with Sends Per Reach (DM shares metric) -> identify winner
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from typing import Optional

from .. import db, llm, telegram
from ..config import settings
from ..db import connect as db_connect, now as db_now, to_json as db_to_json
from ..publish import instagram
from . import chiron

log = logging.getLogger("diablo.trial_hooks")

DEFAULT_VARIANTS = 3
DEFAULT_GAP_HOURS = 8  # Post each variant 8 hours apart
DEFAULT_EVALUATE_HOURS = 48  # Wait 48 hours before evaluating
DEFAULT_MIN_VIEWS = 300  # Minimum views to judge a winner


def score_trial(metrics: dict, reach: Optional[int] = None) -> float:
    """Calculate the 'Sends Per Reach' score for a trial reel.

    Uses shares as a proxy for DM sends, normalized by reach.
    Higher score = better hook.
    """
    reach_val = reach or metrics.get("reach") or 1
    shares = metrics.get("shares") or 0
    # Sends Per Reach = shares / reach (DM shares are included in 'shares')
    return round(shares / reach_val, 4)


def get_trial_metrics(reel_id: int) -> dict:
    """Get Instagram insights for a trial reel.

    Returns metrics including views, reach, shares, saves, likes, comments, watch_time.
    """
    with db_connect() as conn:
        reel = conn.execute(
            "SELECT ig_media_id, insights_json FROM reels WHERE id=?", (reel_id,)
        ).fetchone()

    if not reel or not reel["ig_media_id"]:
        return {}

    # If cached insights exist and are recent, return them
    if reel["insights_json"]:
        cached = json.loads(reel["insights_json"])
        # Cache valid for 6 hours
        cached_at = datetime.fromisoformat(cached.get("at", "2000-01-01"))
        if datetime.now(timezone.utc) - cached_at < timedelta(hours=6):
            return cached

    # Fetch fresh metrics from Instagram
    try:
        metrics = instagram.reel_insights(reel["ig_media_id"])
    except Exception as e:
        log.warning("Failed to fetch insights for reel %d: %s", reel_id, e)
        return {}

    return metrics


def schedule_trial_reels(
    parent_reel_id: int,
    variants: int = DEFAULT_VARIANTS,
    gap_hours: int = DEFAULT_GAP_HOURS,
    evaluate_after_hours: int = DEFAULT_EVALUATE_HOURS,
    min_views: int = DEFAULT_MIN_VIEWS,
) -> dict:
    """Schedule hook variation trial reels for sequential posting.

    This function:
    1. Plans N hook variants using the existing hooktest.plan_variants logic
    2. Creates a schedule for sequential posting with specified gaps
    3. Returns scheduling info for the owner to approve

    Returns a dict with:
    - parent_reel_id: the original reel
    - variant_ids: list of variant reel IDs
    - schedule: list of {variant_id, post_at, hook} for each variant
    - evaluation_time: when to check results
    """
    from diablo.agents import hooktest

    # Check if parent reel exists and has a script
    with db_connect() as conn:
        parent = conn.execute(
            "SELECT id, status, script_json, plan_json, video_path FROM reels WHERE id=?",
            (parent_reel_id,),
        ).fetchone()

    if not parent:
        return {"status": "error", "message": f"Reel {parent_reel_id} not found"}

    if parent["status"] != "posted":
        return {"status": "error", "message": f"Reel {parent_reel_id} is not posted yet"}

    if not parent["script_json"]:
        return {"status": "error", "message": f"Reel {parent_reel_id} has no script"}

    if parent["video_path"]:
        return {"status": "error", "message": f"Reel {parent_reel_id} already has a video (variants reuse it)"}

    # Check if variants already exist
    with db_connect() as conn:
        existing = list(conn.execute(
            "SELECT id, variant_hook, status FROM reels WHERE parent_id=? ORDER BY id",
            (parent_reel_id,),
        ).fetchall())

    if existing:
        return {
            "status": "error",
            "message": f"Reel {parent_reel_id} already has {len(existing)} variant(s). Use a different reel or clear existing variants.",
            "existing_variants": [{"id": r[0], "hook": r[1], "status": r[2]} for r in existing],
        }

    # Plan variants using hooktest
    try:
        variant_ids = hooktest.plan_variants(parent_reel_id, n=variants)
    except Exception as e:
        return {"status": "error", "message": f"Failed to plan variants: {e}"}

    # Build schedule
    now = datetime.now(timezone.utc)
    schedule = []
    for i, vid in enumerate(variant_ids):
        post_at = now + timedelta(hours=i * gap_hours)
        hook_data = _get_variant_hook(vid)
        schedule.append({
            "variant_id": vid,
            "post_at": post_at.isoformat(),
            "hook_preview": hook_data.get("hook", "")[:50] + "..." if hook_data.get("hook") else "N/A",
            "angle": hook_data.get("angle", "unknown"),
        })

    return {
        "status": "scheduled",
        "parent_reel_id": parent_reel_id,
        "variant_ids": variant_ids,
        "schedule": schedule,
        "evaluate_after_hours": evaluate_after_hours,
        "min_views": min_views,
        "first_post_at": (now + timedelta(hours=gap_hours)).isoformat(),
    }


def _get_variant_hook(variant_id: int) -> dict:
    """Get hook details for a variant reel."""
    with db_connect() as conn:
        reel = conn.execute(
            "SELECT variant_hook, variant_angle, script_json FROM reels WHERE id=?",
            (variant_id,),
        ).fetchone()

    if reel:
        script = json.loads(reel["script_json"] or "{}")
        return {
            "hook": reel["variant_hook"],
            "angle": reel["variant_angle"],
            "caption": script.get("caption", ""),
        }
    return {}


def send_trial_reels(parent_reel_id: int, video_path: str) -> dict:
    """Post all variants of a trial reel as Instagram trials sequentially.

    Uses the hook_testing config for graduation strategy.
    Returns results for each variant.
    """
    from diablo.agents import hooktest

    # Get all variants
    with db_connect() as conn:
        variants = list(conn.execute(
            "SELECT id, variant_hook, variant_angle, script_json FROM reels WHERE parent_id=? AND status='variant_planned'",
            (parent_reel_id,),
        ).fetchall())

    if not variants:
        # Check if already tried posting
        variants = list(db_connect().execute(
            "SELECT id, variant_hook, variant_angle, script_json, ig_media_id FROM reels WHERE parent_id=?",
            (parent_reel_id,),
        ).fetchall())

    results = {"posted": [], "skipped": [], "errors": []}

    for v in variants:
        vid, hook, angle, script_json, *rest = v

        if rest and rest[0]:  # Already has ig_media_id
            results["skipped"].append({"id": vid, "reason": "already posted", "media_id": rest[0]})
            continue

        try:
            script = json.loads(script_json)
            caption = script.get("caption", "")

            # Post as trial reel
            media_id = instagram.publish_reel(
                video_path,
                caption,
                trial=hooktest._cfg().get("graduation", "MANUAL"),
            )

            results["posted"].append({
                "variant_id": vid,
                "hook": hook,
                "angle": angle,
                "media_id": media_id,
            })
        except Exception as e:
            results["errors"].append({
                "variant_id": vid,
                "error": str(e)[:200],
            })

    return results


def find_winner(reel_id: int, force: bool = False) -> dict:
    """Evaluate trial reels and find the winner based on Sends Per Reach.

    Returns the variant with the highest shares/reach ratio.
    """
    cfg = settings().get("hook_testing", {})
    evaluate_hours = cfg.get("evaluate_after_hours", DEFAULT_EVALUATE_HOURS)
    min_views = cfg.get("min_views_to_judge", DEFAULT_MIN_VIEWS)

    with db_connect() as conn:
        variants = list(conn.execute(
            "SELECT id, variant_hook, variant_angle, ig_media_id, insights_json, posted_at "
            "FROM reels WHERE parent_id=? AND ig_media_id IS NOT NULL ORDER BY id",
            (reel_id,),
        ).fetchall())

    if len(variants) < 3:
        return {
            "status": "not_enough_variants",
            "posted": len(variants),
            "needed": 3,
        }

    # Check if 48 hours have passed since the last variant was posted
    if not force:
        try:
            last_posted = max(datetime.fromisoformat(v[5]) for v in variants)
            if datetime.now(timezone.utc) - last_posted < timedelta(hours=evaluate_hours):
                check_after = last_posted + timedelta(hours=evaluate_hours)
                return {
                    "status": "too_early",
                    "check_after": check_after.isoformat(),
                    "hours_remaining": (check_after - datetime.now(timezone.utc)).total_seconds() / 3600,
                }
        except (ValueError, TypeError):
            pass

    # Gather metrics for all variants
    results = []
    for v in variants:
        vid, hook, angle, media_id, insights_json, posted_at = v

        metrics = json.loads(insights_json) if insights_json else {}
        if not metrics:
            metrics = get_trial_metrics(vid)
            # Cache the metrics
            with db_connect() as conn:
                conn.execute(
                    "UPDATE reels SET insights_json=?, updated_at=? WHERE id=?",
                    (db_to_json({**metrics, "at": db_now()}), db_now(), vid),
                )

        if not metrics:
            continue

        views = metrics.get("views") or 0
        reach = metrics.get("reach") or 1

        # Score using shares per reach (proxy for Sends Per Reach)
        score = score_trial(metrics, reach)

        results.append({
            "id": vid,
            "hook": hook,
            "angle": angle,
            "views": views,
            "reach": reach,
            "shares": metrics.get("shares", 0),
            "saves": metrics.get("saved", 0),
            "score": score,
            "media_id": media_id,
        })

    if len(results) < 2:
        return {
            "status": "insufficient_data",
            "results": results,
        }

    # Sort by score descending
    results.sort(key=lambda r: r["score"], reverse=True)

    win, rest = results[0], results[1:]

    # Check minimum views threshold
    if win["views"] < min_views:
        return {
            "status": "too_few_views",
            "min_views_required": min_views,
            "winner_views": win["views"],
            "results": results,
        }

    # Calculate lift over runner-up
    runner_up = rest[0]["score"] if rest else 1
    lift = round(win["score"] / runner_up, 2) if runner_up else 1

    # Mark winner
    with db_connect() as conn:
        conn.execute(
            "UPDATE reels SET is_winner=1, status='trial_winner', trial_score=?, updated_at=? WHERE id=?",
            (win["score"], db_now(), win["id"]),
        )

    # Record lesson
    topic = ""
    with db_connect() as conn:
        parent = conn.execute("SELECT plan_json FROM reels WHERE id=?", (reel_id,)).fetchone()
        if parent and parent["plan_json"]:
            plan = json.loads(parent["plan_json"])
            topic = plan.get("topic", "untitled")

    lesson = (
        f"Trial results for '{topic}': the {win['angle']} hook \"{win['hook']}\" "
        f"won with {win['shares']} shares / {win['reach']:,} reach = {win['score']:.4f} "
        f"(lift: {lift}x vs runner-up)."
    )

    with db_connect() as conn:
        conn.execute(
            "INSERT INTO lessons (lesson, reel_id, created_at) VALUES (?,?,?)",
            (lesson, win["id"], db_now()),
        )

    return {
        "status": "winner",
        "winner": win,
        "others": rest,
        "lift": lift,
        "lesson": lesson,
        "can_graduate": True,  # Owner can now share this to followers
    }


def run_pipeline(parent_reel_id: int, auto_post: bool = True) -> dict:
    """Run the complete trial reels pipeline.

    1. Schedule variants if not already done
    2. Post variants sequentially (if auto_post and videos exist)
    3. Evaluate after 48 hours
    4. Notify owner with results
    """
    results = {"parent_reel_id": parent_reel_id}

    # Step 1: Schedule variants if needed
    schedule = schedule_trial_reels(parent_reel_id)
    results["scheduling"] = schedule

    if schedule["status"] == "error":
        return results

    variant_ids = schedule.get("variant_ids", [])
    if not variant_ids:
        return results

    # Step 2: Get or use existing video path
    with db_connect() as conn:
        parent = conn.execute("SELECT video_path FROM reels WHERE id=?", (parent_reel_id,)).fetchone()

    video_path = parent["video_path"] if parent else None

    if video_path and auto_post:
        # Post trial reels
        post_results = send_trial_reels(parent_reel_id, video_path)
        results["posting"] = post_results

    # Step 3: Try to evaluate
    evaluation = find_winner(parent_reel_id)
    results["evaluation"] = evaluation

    return results


def check_pending_trials() -> list[str]:
    """Check for reels that have variants scheduled but not yet posted.

    Returns list of actions the owner can take.
    """
    with db_connect() as conn:
        # Find posted reels with planned variants that haven't been posted
        pending = list(conn.execute(
            """SELECT p.id, p.status, v.id as variant_id, v.variant_hook
               FROM reels p
               JOIN reels v ON v.parent_id = p.id
               WHERE p.status = 'posted' AND v.status = 'variant_planned'
               ORDER BY p.id""",
        ).fetchall())

    lines = []
    for p_id, p_status, v_id, v_hook in pending:
        with db_connect() as conn:
            parent = conn.execute("SELECT script_json FROM reels WHERE id=?", (p_id,)).fetchone()

        if parent and parent["script_json"]:
            script = json.loads(parent["script_json"])
            topic = script.get("title", f"Reel #{p_id}")
            lines.append(
                f"trial-hooks: Reel '{topic}' (#{p_id}) has pending variants. "
                f"Run: python -m diablo trial-hooks --reel {p_id} --post"
            )

    return lines


def tick_trial_evaluation() -> list[str]:
    """Periodic evaluation of trial reels (run from hourly check).

    Posts next pending variant, evaluates completed trials, notifies owner.
    """
    lines = []
    conn = None

    try:
        # Find reels with variants ready to be posted
        conn = db_connect()
        pending = list(conn.execute(
            """SELECT DISTINCT p.id, p.video_path
               FROM reels p
               JOIN reels v ON v.parent_id = p.id
               WHERE p.status = 'posted' AND p.video_path IS NOT NULL
               AND v.status = 'variant_planned' AND v.ig_media_id IS NULL
               ORDER BY p.id""",
        ).fetchall())

        for p_id, video_path in pending:
            try:
                # Post the next pending variant
                results = send_trial_reels(p_id, video_path)
                if results["posted"]:
                    for r in results["posted"]:
                        lines.append(f"Trial hook posted: variant #{r['variant_id']} (hook: '{r['hook'][:40]}...')")
            except Exception as e:
                lines.append(f"Trial hooks for reel #{p_id} failed: {e}")

        # Evaluate completed trials (48 hours after last post)
        completed = list(conn.execute(
            """SELECT DISTINCT p.id
               FROM reels p
               JOIN reels v ON v.parent_id = p.id
               WHERE v.status = 'trial_posted' AND v.ig_media_id IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM lessons WHERE reel_id = v.id AND created_at > datetime('now', '-12 hours'))""",
        ).fetchall())

        for (p_id,) in completed:
            try:
                eval_result = find_winner(p_id, force=True)
                if eval_result["status"] == "winner":
                    winner = eval_result["winner"]
                    # Notify owner
                    msg = (
                        f"🏆 Trial Reel Winner for #{p_id}\n\n"
                        f"Hook: \"{winner['hook']}\"\n"
                        f"Angle: {winner['angle']}\n"
                        f"Shares/Reach: {winner['score']} ({winner['shares']} shares / {winner['reach']:,} reach)\n\n"
                        f"👉 Tap 'Share to followers' to publish this hook to your main feed."
                    )
                    telegram.send(msg)
                    lines.append(f"Trial winner for reel #{p_id}: '{winner['hook'][:50]}...'")
                elif eval_result["status"] == "too_few_views":
                    lines.append(f"Trial #{p_id}: not enough views to judge ({eval_result.get('winner_views', 0)}/{eval_result['min_views_required']})")
            except Exception as e:
                lines.append(f"Evaluation for reel #{p_id} failed: {e}")
    finally:
        if conn:
            conn.close()

    return lines