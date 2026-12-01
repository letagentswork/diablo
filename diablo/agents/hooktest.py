"""Hook-testing agent: remake a reel with new hooks, post them as Instagram trial reels
(shown to non-followers only), then compare them and keep the lesson.

Flow:  plan_variants(reel) -> [render each variant: stage 2] -> post_trial(variant, video)
       -> wait evaluate_after_hours -> evaluate(reel)
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from .. import craft, llm
from ..config import settings
from ..db import connect, now, to_json
from ..publish import instagram

log = logging.getLogger("diablo.hooktest")

VARIANT_PROMPT = """You write alternative opening hooks for a faceless short video by {brand}.
The video is about: {topic}
Its current hook: "{hook}" (angle: {angle})
Its first scene: narration "{narration}" | visual "{visual}"

Write {n} NEW hooks, each with a different angle from this list (not "{angle}"): {angles}.

{checklist}

{remix}

{humanizer}

For each hook return the replacement first scene only; the rest of the video stays the same.
Return JSON: [{{"angle": str, "hook": str, "narration": str (the spoken first line, max 20 words),
"visual": str (what happens on screen from frame 0 to 3s), "on_screen_text": str (max 6 words)}}]"""


def _cfg() -> dict:
    return settings().get("hook_testing", {})


def score(m: dict) -> float:
    """One number per variant: reach-weighted by how long people watched, plus shares and saves."""
    views = m.get("views") or 0
    watch_s = (m.get("ig_reels_avg_watch_time") or 0) / 1000  # Instagram reports milliseconds
    return round(views * (1 + watch_s / 10) + 20 * (m.get("shares") or 0) + 10 * (m.get("saved") or 0), 1)


def plan_variants(reel_id: int, n: int | None = None) -> list[int]:
    n = n or _cfg().get("variants", 3)
    with connect() as db:
        parent = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        if not parent or not parent["script_json"]:
            raise ValueError(f"Reel {reel_id} has no script yet")
        script = json.loads(parent["script_json"])
        plan = json.loads(parent["plan_json"] or "{}")
        first = (script.get("scenes") or [{}])[0]
        angle = plan.get("preferred_hook_type", "unknown")

        variants = llm.ask_json(
            VARIANT_PROMPT.format(
                brand=settings()["brand"]["name"], topic=plan.get("topic"), hook=script.get("hook"),
                angle=angle, narration=first.get("narration", ""), visual=first.get("visual", ""), n=n,
                angles=", ".join(a for a in craft.HOOK_ANGLES if a != angle),
                checklist=craft.HOOK_CHECKLIST, remix=craft.HOOK_REMIX_RULES, humanizer=craft.HUMANIZER_RULES,
            ),
            tier="smart",
            max_tokens=2500,
        )[:n]

        ids = []
        for v in variants:
            new_script = json.loads(json.dumps(script))
            new_script["hook"] = v["hook"]
            new_script["scenes"][0] = {
                "narration": v["narration"], "visual": v["visual"], "on_screen_text": v.get("on_screen_text", ""),
            }
            cur = db.execute(
                """INSERT INTO reels (topic_id, keyword, status, plan_json, script_json, guide_path,
                                      parent_id, variant_hook, variant_angle, created_at, updated_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?)""",
                (parent["topic_id"], parent["keyword"], "variant_planned", parent["plan_json"], to_json(new_script),
                 parent["guide_path"], reel_id, v["hook"], v.get("angle"), now(), now()),
            )
            ids.append(cur.lastrowid)
        log.info("Planned %d hook variants for reel %d: %s", len(ids), reel_id, ids)
        return ids


def post_trial(variant_id: int, video_path: str) -> str:
    strategy = _cfg().get("graduation", "MANUAL")
    with connect() as db:
        v = db.execute("SELECT * FROM reels WHERE id=?", (variant_id,)).fetchone()
        caption = json.loads(v["script_json"]).get("caption", "")
        media_id = instagram.publish_reel(video_path, caption, trial=strategy)
        db.execute(
            "UPDATE reels SET ig_media_id=?, video_path=?, trial_strategy=?, status='trial_posted', posted_at=?, updated_at=? WHERE id=?",
            (media_id, video_path, strategy, now(), now(), variant_id),
        )
    return media_id


def evaluate(parent_id: int, force: bool = False) -> dict:
    cfg = _cfg()
    wait = timedelta(hours=cfg.get("evaluate_after_hours", 48))
    with connect() as db:
        variants = db.execute(
            "SELECT * FROM reels WHERE parent_id=? AND ig_media_id IS NOT NULL", (parent_id,)
        ).fetchall()
        if len(variants) < 2:
            return {"status": "not_enough_trials", "posted": len(variants)}
        newest = max(datetime.fromisoformat(v["posted_at"]) for v in variants)
        if not force and datetime.now(timezone.utc) - newest < wait:
            return {"status": "too_early", "check_after": (newest + wait).isoformat()}

        results = []
        for v in variants:
            m = instagram.reel_insights(v["ig_media_id"])
            s = score(m)
            db.execute("UPDATE reels SET insights_json=?, trial_score=?, updated_at=? WHERE id=?",
                       (to_json(m), s, now(), v["id"]))
            results.append({"id": v["id"], "angle": v["variant_angle"], "hook": v["variant_hook"],
                            "media_id": v["ig_media_id"], "metrics": m, "score": s})

        results.sort(key=lambda r: r["score"], reverse=True)
        if (results[0]["metrics"].get("views") or 0) < cfg.get("min_views_to_judge", 300):
            return {"status": "too_few_views", "results": results}

        win, rest = results[0], results[1:]
        runner_up = rest[0]["score"] or 1
        lift = round(win["score"] / runner_up, 2)
        db.execute("UPDATE reels SET is_winner=1, status='trial_winner' WHERE id=?", (win["id"],))
        topic = json.loads(db.execute("SELECT plan_json FROM reels WHERE id=?", (parent_id,)).fetchone()[0]).get("topic")
        lesson = (f"On '{topic}', the {win['angle']} hook \"{win['hook']}\" beat "
                  f"{', '.join(r['angle'] or '?' for r in rest)} by {lift}x "
                  f"({win['metrics'].get('views', 0)} views).")
        db.execute("INSERT INTO lessons (lesson, reel_id, created_at) VALUES (?,?,?)", (lesson, win["id"], now()))
        # Our own proven hook goes back into the hook bank for future scripts.
        db.execute(
            """INSERT INTO hooks (media_id, username, hook_text, hook_type, template, multiplier, views, source, created_at)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (win["media_id"], settings()["brand"]["instagram"], win["hook"], win["angle"], None, lift,
             win["metrics"].get("views"), "own_trial", now()),
        )
    report = {"status": "winner", "winner": win, "others": rest, "lesson": lesson}
    if cfg.get("graduation", "MANUAL") == "MANUAL":
        report["action_for_you"] = "Open this trial reel in Instagram and tap 'Share to followers' to graduate it."
    return report
