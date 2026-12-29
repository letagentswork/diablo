"""Hook-testing agent: remake a reel with new hooks, post them as Instagram trial reels
(shown to non-followers only), then compare them and keep the lesson.

Flow:  plan_variants(reel) -> [render each variant: stage 2] -> post_trial(variant, video)
       -> wait evaluate_after_hours -> evaluate(reel)
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .. import craft, llm
from ..config import settings
from ..db import connect, kv_set, now, to_json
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


# ------------------------------------------------------------ weekly driver (13 Dec 2026)
# The morning line said "hook tests are on" but nothing ever started one (0 tests in 12 days), and the owner asked
# twice for Trial Reels hook tests + a sends-per-reach monitor. Once a week: best recent reel -> 3 new hooks -> his
# tap (trial reels are public) -> manual job `hooktest` renders + posts them -> evaluate() after 48 h (ceo.hourly).

def _views(ins: dict) -> int:
    return int(ins.get("views") or ins.get("plays") or 0)


def pick() -> int | None:
    """Best posted reel of the last 21 days that hasn't been hook-tested (most views on Instagram)."""
    since = (datetime.now(timezone.utc) - timedelta(days=21)).isoformat()
    with connect() as db:
        rows = db.execute("""SELECT id, insights_json FROM reels WHERE status='posted' AND parent_id IS NULL
                             AND ig_media_id IS NOT NULL AND posted_at >= ? AND script_json IS NOT NULL
                             AND COALESCE(production_json, '') NOT LIKE '%"engine": "camera"%'
                             AND COALESCE(plan_json, '') NOT LIKE '%"lang": "te"%'
                             AND id NOT IN (SELECT parent_id FROM reels WHERE parent_id IS NOT NULL)""",
                          (since,)).fetchall()
    best = max(rows, key=lambda r: _views(json.loads(r["insights_json"] or "{}")), default=None)
    return best["id"] if best else None


def spr_lines(days: int = 14, n: int = 5) -> list[str]:
    """Sends per reach (shares / accounts reached): the reels people send to a friend."""
    since = (datetime.now(timezone.utc) - timedelta(days=days)).isoformat()
    with connect() as db:
        rows = db.execute("SELECT id, plan_json, insights_json FROM reels WHERE ig_media_id IS NOT NULL "
                          "AND posted_at >= ?", (since,)).fetchall()
    out = []
    for r in rows:
        ins = json.loads(r["insights_json"] or "{}")
        reach = int(ins.get("reach") or 0)
        if reach:
            out.append((int(ins.get("shares") or 0) / reach, r["id"], json.loads(r["plan_json"] or "{}").get("topic", "")))
    out.sort(reverse=True)
    return [f"#{i} · {spr * 100:.1f} sends per 100 reached · {str(t)[:60]}" for spr, i, t in out[:n]]


def tick(force: bool = False) -> str | None:
    """Once a week (Wednesday from 11:00 IST; later in the week if Instagram blocked us in the last 24 h, since three trial
    reels at once right after a block would bring it back): sends-per-reach note + a hook-test offer for his tap."""
    from zoneinfo import ZoneInfo

    from .. import db as dbmod
    from .. import fmt, telegram
    from ..money import ledger

    local = datetime.now(ZoneInfo(settings().get("timezone", "Asia/Kolkata")))
    week = local.strftime("%G-W%V")
    with connect() as db:
        if not force and (local.weekday() < 2 or local.hour < 11 or dbmod.kv_get(db, "hooktest:week") == week):
            return None
        block = dbmod.kv_get(db, "ig_blocked_until")
        if not force and block and datetime.fromisoformat(block) > datetime.now(timezone.utc) - timedelta(hours=24):
            return None
        dbmod.kv_set(db, "hooktest:week", week)
    spr = spr_lines()
    if spr:
        telegram.send(fmt.Html("<b>📨 Sends per reach</b> (last 14 days; Instagram pushes reels people send on)\n"
                               + "\n".join(fmt.esc(x) for x in spr)))
    if not _cfg().get("auto", True) or instagram.blocked_until():
        return "spr only" if spr else None  # no trial posts while Instagram's anti-spam block is on
    rid = pick()
    if not rid:
        return "spr only" if spr else None
    ids = plan_variants(rid)
    with connect() as db:
        hooks_ = [db.execute("SELECT variant_hook FROM reels WHERE id=?", (i,)).fetchone()[0] for i in ids]
    ledger.queue_approval("hooktest", "hooktest.run", f"Hook test on reel #{rid}: {len(ids)} trial reels",
                          "New openings, shown only to non-followers; winner after 48 h:\n"
                          + "\n".join(f"{n}. {h}" for n, h in enumerate(hooks_, 1)), {"parent": rid})
    return f"hook test offered for reel #{rid}"


def _dispatch(parent: int) -> bool:
    import os

    import requests

    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (tok and repo):
        return False
    r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/manual.yml/dispatches", timeout=30,
                      headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                      json={"ref": "main", "inputs": {"job": "hooktest", "topic": str(parent)}})
    return r.status_code == 204


def _approved(payload: dict) -> None:
    from .. import telegram

    ok = _dispatch(int(payload["parent"]))
    telegram.send("🧪 Rendering the hook test now; the trial reels go up in about 20 minutes." if ok
                  else "🧪 Couldn't start the hook test run; it will need the manual job 'hooktest'.")


def run(parent: int) -> dict:
    """Manual job `hooktest`: render the planned variants and post them as trial reels."""
    from .. import telegram
    from ..production.produce import produce

    with connect() as db:
        ids = [r[0] for r in db.execute("SELECT id FROM reels WHERE parent_id=? AND status IN "
                                        "('variant_planned','variant_rendered') ORDER BY id", (parent,))]
    posted, failed = [], []
    for vid in ids:
        try:
            instagram.check_not_blocked()
            with connect() as db:
                path = db.execute("SELECT video_path, status FROM reels WHERE id=?", (vid,)).fetchone()
            ready = path["status"] == "variant_rendered" and path["video_path"] and Path(path["video_path"]).exists()
            video = path["video_path"] if ready else produce(vid)["video"]
            post_trial(vid, video)
            posted.append(vid)
            with connect() as db:
                kv_set(db, "last_post_at", datetime.now(timezone.utc).isoformat())  # the normal queue keeps its 3 h gap
        except Exception as e:  # noqa: BLE001 - one variant failing must not lose the others
            log.warning("Hook variant %d failed: %s", vid, type(e).__name__)
            failed.append(vid)
    telegram.send(f"🧪 Hook test on reel #{parent}: {len(posted)} trial reels posted"
                  + (f", {len(failed)} failed (I'll say if the test can't be judged)" if failed else "")
                  + ". Winner in about 48 hours.")
    return {"posted": posted, "failed": failed}


def _register() -> None:
    from ..money import ledger

    ledger.register_action("hooktest.run")(_approved)


_register()
