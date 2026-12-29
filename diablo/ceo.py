"""Diablo, the CEO agent of Let Agents Work.

Two routines, run on a schedule (GitHub Actions):
- daily(): research -> hooks -> strategy -> script -> render -> send to you on Telegram.
- hourly(): read your taps and commands, post the approved reel at peak time, check trial reels.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from . import fmt, telegram
from .fmt import Html, b, esc, fold
from .agents import hooks, hooktest, pick, research, script, strategy
from .config import ROOT, settings
from .db import connect, kv_get, kv_set, now

log = logging.getLogger("diablo")


def _local_now() -> datetime:
    return datetime.now(ZoneInfo(settings().get("timezone", "Asia/Kolkata")))


def paused() -> bool:
    with connect() as db:
        return kv_get(db, "paused", "0") == "1"


def daily(topic: str | None = None, skip_research: bool = False, render: bool = True, series: str | None = None) -> dict:
    report: dict = {}
    if not skip_research:
        report["outliers_found"] = len(research.run())
        report["hooks_saved"] = hooks.run()
    reel_id = strategy.run(manual_topic=topic)
    plan_update = None
    if series:
        from . import series as _series

        with connect() as db:
            angle_text = json.loads(db.execute("SELECT plan_json FROM reels WHERE id=?", (reel_id,)).fetchone()[0] or "{}").get("angle")
        plan_update = _series.prepare(series, angle_text)  # before opening the memory: it saves its own rows
        if plan_update is None:
            log.warning("Series %s can't be made today; a normal reel instead", series)
        else:
            with connect() as db:
                plan = json.loads(db.execute("SELECT plan_json FROM reels WHERE id=?", (reel_id,)).fetchone()[0] or "{}")
                plan.update(plan_update)
                db.execute("UPDATE reels SET plan_json=? WHERE id=?", (json.dumps(plan), reel_id))
    if plan_update:
        from . import series as _series

        result = _series.write_script(reel_id, plan_update)
    else:
        result = script.write(reel_id)
    report["guide_url"] = _publish_guide(reel_id)
    report.update(reel_id=reel_id, status=result["status"], title=result["script"].get("title"),
                  hook=result["script"].get("hook"), guide=result["guide"])
    if render:
        from .production.produce import produce

        report["render"] = produce(reel_id)
    log.info("Daily run done: %s", report)
    return report


def _publish_guide(reel_id: int) -> str | None:
    """Guides department: public page for the free guide (Telegraph now, branded site once set up)."""
    from .publish import guides

    try:
        from .publish import drive

        if settings().get("guides", {}).get("drive_pdfs", True) and _youtube_ready():
            drive.upload_pdf(reel_id)  # so the guide page gets its Download button
    except Exception as e:
        log.warning("Drive PDF for reel %d failed: %s", reel_id, e)
    try:
        return guides.publish(reel_id)
    except Exception as e:  # a guide page must never block the reel
        log.warning("Guide page for reel %d failed: %s", reel_id, e)
        return None


def _guide_url(reel_id: int) -> str | None:
    from .publish import guides

    try:
        return guides.url_for(reel_id)
    except Exception:
        return None


def _youtube_ready() -> bool:
    from .config import env

    return bool(settings().get("youtube", {}).get("enabled", True) and env("YT_REFRESH_TOKEN", required=False))


def _post_youtube(reel_id: int, video: str | None = None) -> str | None:
    """YouTube department: upload the same reel as a Short. Never blocks Instagram."""
    if not _youtube_ready():
        return None
    from pathlib import Path

    from .publish import youtube

    try:
        with connect() as db:
            row = dict(db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone())
        if row.get("yt_video_id"):
            return row["yt_video_id"]  # already uploaded
        from . import media

        yt_copy = json.loads(row.get("production_json") or "{}").get("yt_video")
        if yt_copy and media.restore(yt_copy):
            row["video_path"] = yt_copy  # the YouTube copy with its Audio Library music bed
        elif video and Path(video).exists():
            row["video_path"] = video
        elif not (row.get("video_path") and Path(row["video_path"]).exists()):
            row["video_path"] = _reel_video(row)  # each Actions run starts on a clean server
        vid = youtube.publish(row, guide_url=_guide_url(reel_id), privacy=settings().get("youtube", {}).get("privacy", "public"))
        with connect() as db:
            db.execute("UPDATE reels SET yt_video_id=?, updated_at=? WHERE id=?", (vid, now(), reel_id))
        telegram.send(Html(f"▶️ {b('On YouTube')} · Reel #{reel_id}\n{fmt.link('Open the Short', f'https://youtube.com/shorts/{vid}')}"))
        return vid
    except Exception as e:
        telegram.send(Html(f"⚠️ {b('YouTube upload failed')} · Reel #{reel_id}\n{esc(str(e)[:300])}"))
        return None


def _once(key: str, period: str) -> bool:
    """True the first time it's called in this period (e.g. today's date); used to run daily/weekly jobs from hourly."""
    with connect() as db:
        if kv_get(db, key) == period:
            return False
        kv_set(db, key, period)
        return True


@telegram.via("studio")
def send_for_approval(reel_id: int) -> None:
    with connect() as db:
        r = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        s = json.loads(r["script_json"])
        check = json.loads(r["factcheck_json"] or "{}")
        prod = json.loads(r["production_json"] or "{}")
    flagged = [f for f in prod.get("frames", []) if f.get("flagged")]
    check = {**check, "qc_look": prod.get("qc") or []}
    from .agents import hookpick

    alts = hookpick.offer(reel_id)  # two other first lines he can tap ([] when there are none; never raises)
    caption = approval_caption(reel_id, s, r["keyword"], prod.get("theme", "light"), check, len(flagged), _guide_url(reel_id),
                               hook_lines=hookpick.lines(alts))
    file_id = telegram.send_video(r["video_path"], caption,
                                  buttons=[[("✅ Approve", f"approve:{reel_id}"), ("❌ Reject", f"reject:{reel_id}")]]
                                  + hookpick.buttons(reel_id, alts))
    with connect() as db:
        db.execute("UPDATE reels SET telegram_file_id=?, status=CASE WHEN status='needs_review' THEN status ELSE 'awaiting_approval' END, updated_at=? WHERE id=?",
                   (file_id, now(), reel_id))


def _when_text(reel_id: int) -> str:
    slot = _slot_for_reel(reel_id)
    if slot:
        return f"{_nice_day(slot['date'])} · {slot['slot_time']} IST"
    return f"{settings()['schedule']['post']} IST"


def approval_caption(reel_id: int, s: dict, keyword: str, theme: str, check: dict, n_flagged: int,
                     guide: str | None, hook_lines: list[str] | None = None) -> str:
    """Video caption (Telegram allows 1024 chars): the essentials up top, the IG caption folded."""
    top = [f"<b>🎬 Reel #{reel_id}</b>", b(s.get("title") or "Untitled"), "",
           f"🪝 {fmt.i(s.get('hook') or '')}", *(hook_lines or []), f"🔑 Keyword {fmt.code(keyword or '-')}",
           f"{'🌙' if theme == 'dark' else '☀️'} {esc(theme.title())} theme"]
    if not check.get("passed", True):
        n = len(check.get("issues", []))
        top.append(f"⚠️ Fact-check: {b(n)} claim{'s' if n != 1 else ''} to check")
    if n_flagged:
        top.append(f"⚠️ {b(n_flagged)} frame{'s' if n_flagged != 1 else ''} flagged")
    from . import qc

    left = list(check.get("qc") or []) + list(check.get("qc_look") or [])
    if left:  # Huracan redid what it could; these are what it couldn't fix
        top.append(f"🔍 QC still sees {b(len(left))}:\n{esc(qc.summary(left, 2, 90))}")  # caption max 1024
    if guide:
        top.append(f"📘 {fmt.link('Free guide', guide)}")
    tail = ["", f"Approve → posts {esc(_when_text(reel_id))}"]
    head = "\n".join(top)
    room = 1000 - len(head) - len("\n".join(tail)) - 80
    cap = (s.get("caption") or "").strip()
    if cap and room > 60:
        cap = cap if len(cap) <= room else cap[: room - 1].rsplit(" ", 1)[0] + "…"
        head += "\n\n" + fold("Caption", cap.splitlines())
    return Html(head + "\n" + "\n".join(tail))


def run_daily(topic: str | None = None) -> dict:
    """The 06:00 job. With a topic: one reel about it. Without: make everything today's calendar asks for."""
    if paused():
        return {"status": "paused"}
    if not topic and settings().get("planner", {}).get("enabled", True):
        return run_calendar_day()
    try:
        report = daily(topic=topic, skip_research=bool(topic))
        send_for_approval(report["reel_id"])
        report["extras"] = make_extras(report["reel_id"])
        return report
    except Exception as e:
        telegram.send(Html(f"⚠️ {b('Couldn’t make today’s reel')}\n{esc(str(e)[:500])}"))
        raise


def _reel_video(r) -> str:
    """The approved reel's video on this (fresh) server: media store, then Telegram, then re-render."""
    from pathlib import Path

    from . import media

    vp = r["video_path"]
    if vp and media.restore(vp):
        return vp
    try:
        return str(telegram.download(r["telegram_file_id"], ROOT / "renders" / f"post-{r['id']:04d}.mp4"))
    except Exception as e:  # Telegram bots can only download files up to 20 MB
        log.info("Telegram download for reel %d failed (%s); re-rendering", r["id"], e)
    from .production.produce import produce

    out = produce(r["id"])  # same script + voice, so it's the reel you approved
    return out["video"] if Path(out["video"]).exists() else vp


def _restore_extras() -> None:
    """Approved carousels/stories: bring their images back (media store, or re-render from the saved plan)."""
    from pathlib import Path

    from . import media
    from .production import carousel

    with connect() as db:
        try:
            rows = db.execute("SELECT * FROM extras WHERE status='approved'").fetchall()
        except Exception:
            return
    for x in rows:
        paths = json.loads(x["paths_json"] or "[]")
        if all(media.restore(p) for p in paths):
            continue
        try:
            plan = json.loads(x["plan_json"])
            out = Path(paths[0]).parent if paths else ROOT / "renders" / "extras" / f"reel-{x['reel_id']:04d}-{x['kind']}-{x['id']}"
            fn = carousel.render_carousel if x["kind"] == "carousel" else carousel.render_stories
            new = [str(p) for p in fn(plan, plan.get("theme"), out)]
            with connect() as db:
                db.execute("UPDATE extras SET paths_json=? WHERE id=?", (json.dumps(new), x["id"]))
            for p in new:
                media.put(p)
        except Exception as e:
            log.warning("Couldn't restore %s #%s: %s", x["kind"], x["id"], e)


def _store_extra(extra_id: int) -> None:
    from . import media

    with connect() as db:
        row = db.execute("SELECT paths_json FROM extras WHERE id=?", (extra_id,)).fetchone()
    for p in json.loads((row and row[0]) or "[]"):
        media.put(p)


def _ensure_calendar() -> None:
    """Plan this month (and next, from the 25th) if it isn't planned yet."""
    from .agents import planner

    local = _local_now().date()
    months = [(local.year, local.month)]
    if local.day >= 25:
        months.append((local.year + (local.month == 12), local.month % 12 + 1))
    for y, m in months:
        if not planner.month_slots(y, m) and _once(f"planned_{y}-{m:02d}", "yes"):
            planner.plan_month(y, m, replan_from=local if (y, m) == (local.year, local.month) else None)
            try:
                telegram.send_photos([str(planner.month_image(y, m))], caption=f"🗓 Content calendar for {y}-{m:02d}")
            except Exception as e:
                log.warning("Calendar image failed: %s", e)


def _team_weekly_report() -> None:
    from . import fmt

    for path, fn in (("diablo.money.senna", "weekly_report"), ("diablo.agents.orchestrator", "scorecard"),
                     ("diablo.money.monza", "weekly_section"), ("diablo.growth.zonda", "weekly_section")):
        try:
            import importlib

            text = getattr(importlib.import_module(path), fn, None)
            out = text() if callable(text) else None
            if out:
                telegram.send(fmt.Html(out) if "<b>" in out else out)
        except Exception as e:
            log.warning("Weekly report part %s.%s failed: %s", path, fn, e)


def _team_topic() -> str | None:
    """At most one special reel a day from Testarossa: an Offdefault case study every 2 weeks or the monthly
    "my AI team" reel. Breaking news (radar) goes through /make; sponsored reels are made by hand (/make) so the
    owner checks the Ad label."""
    for fn in ("next_case_study_topic", "diablo_service_topic"):
        try:
            from .money import testarossa

            t = getattr(testarossa, fn)()
            if t:
                return t
        except Exception as e:
            log.info("No %s: %s", fn, e)
    return None


def run_calendar_day() -> dict:
    """Planner + Goal departments drive the day: pace, self-corrections, then make every due slot."""
    from .agents import goal, planner

    lines, made, failed = [], [], []
    try:
        goal.snapshot()
    except Exception as e:
        log.warning("Follower snapshot failed: %s", e)
    p = goal.pace()
    _ensure_calendar()
    try:
        lines += planner.corrections()
    except Exception as e:
        log.warning("Corrections failed: %s", e)
    planner.sync_statuses()
    cap = planner.opts().get("max_waiting_reels")
    if cap is not None and planner.reels_waiting() > int(cap):
        lines.append(f"🎬 {planner.reels_waiting()} reels are waiting to post, so I'm not making new ones until it's {cap} or fewer.")
    ctx = {"researched": False, "special": _team_topic()}
    for slot in planner.due_to_make():
        res = _make_slot(slot, ctx)
        if res == "made":
            made.append(f"{slot['format']} {slot.get('slot_time', '')}".strip())
        elif res:
            failed.append(res)
    if goal.escalation(p["level"]).get("hook_trials"):
        lines.append("🧪 Behind pace: hook tests are on for the best recent reel.")
    try:
        slots = planner.today()
    except Exception as e:
        log.warning("Today's slots failed: %s", e)
        slots = []
    team_lines, checks = [], None
    try:
        from . import team

        team_lines = team.morning_lines()
        vk = team.load("valkyrie") if "valkyrie" in team.enabled() else None
        checks = vk.last_checks() if vk and hasattr(vk, "last_checks") else None
    except Exception as e:
        log.warning("Team morning lines failed: %s", e)
    top, rows = [], []
    try:
        from . import outreach, today

        outreach.morning_tasks()
        top, rows = today.morning_block(today.top())
    except Exception as e:  # noqa: BLE001
        log.warning("Top 3 failed: %s", type(e).__name__)
    text = morning_text(p, slots, failed, lines, team_lines, checks, made, top)
    telegram.send(text, buttons=rows or telegram.MENU)
    if settings().get("telegram", {}).get("voice_morning", False):
        try:
            telegram.send_voice(morning_voice(p, slots, team_lines, checks))
        except Exception as e:
            log.warning("Morning voice note failed: %s", e)
    try:
        from . import team

        team.send_digest(force=True)
    except Exception as e:
        log.warning("Team digest failed: %s", e)
    sync_sheet()
    with connect() as db:
        kv_set(db, f"daily_done:{_local_now().date().isoformat()}", now())
    return {"made": made, "failed": failed, "pace": p}


SLOT_TRIES = 2  # a calendar slot that fails is retried once by the next hourly run (if its time hasn't passed)


def daily_done(day: str) -> bool:
    """Did the calendar run for this IST date (YYYY-MM-DD) finish? (kv daily_done:<day>)"""
    with connect() as db:
        return bool(kv_get(db, f"daily_done:{day}"))


def _tools_anchor_reel() -> int | None:
    """The Thursday tools carousel when Wednesday made no reel: the newest posted reel, else the newest made one."""
    with connect() as db:
        row = db.execute("SELECT id FROM reels WHERE parent_id IS NULL AND status='posted' "
                         "ORDER BY posted_at DESC, id DESC LIMIT 1").fetchone()
        row = row or db.execute("SELECT id FROM reels WHERE parent_id IS NULL AND status IN "
                                "('rendered','awaiting_approval','approved') ORDER BY id DESC LIMIT 1").fetchone()
    return row[0] if row else None


def _carousel_reel() -> int | None:
    """The newest posted reel without a carousel."""
    with connect() as db:
        try:
            row = db.execute("SELECT id FROM reels WHERE parent_id IS NULL AND status='posted' AND id NOT IN "
                             "(SELECT reel_id FROM extras WHERE kind='carousel' AND reel_id IS NOT NULL) "
                             "ORDER BY posted_at DESC LIMIT 1").fetchone()
        except Exception:  # no extras table yet
            return None
    return row[0] if row else None


def _make_slot(slot: dict, ctx: dict) -> str | None:
    """Make one calendar slot. Returns 'made', None (nothing to do yet) or a line for the morning message.
    A failure keeps the slot 'planned' for one retry (kv slot_tries:<id>); the last failure marks it failed and
    tells the owner once."""
    from .agents import planner
    from .production import carousel

    try:
        if slot["format"] == "reel":
            topic, ctx["special"] = (ctx.get("special") or planner.topic_for(slot)), None
            rep = daily(topic=topic, skip_research=ctx.get("researched", False), series=slot.get("series"))
            ctx["researched"] = True
            planner.link_slot(slot["id"], reel_id=rep["reel_id"])
            send_for_approval(rep["reel_id"])
        else:
            src = (planner.get(slot["id"]) or {}).get("reel_id")
            if not src and slot.get("series") == "tools":
                src = _tools_anchor_reel()
                if src:
                    log.warning("Tools carousel slot %s has no reel of its own; using reel #%s", slot["id"], src)
            if not src and slot["format"] == "carousel":
                src = _carousel_reel()  # no new reel was made while many wait: use a good one that has no carousel yet
            if not src:
                return None  # its reel isn't made yet
            xid = carousel.make(src, slot["format"], series=slot.get("series"))
            _store_extra(xid)
            planner.link_slot(slot["id"], extra_id=xid)
        return "made"
    except Exception as e:
        with connect() as db:
            tries = int(kv_get(db, f"slot_tries:{slot['id']}", "0") or 0) + 1
            kv_set(db, f"slot_tries:{slot['id']}", str(tries))
        log.warning("Slot %s failed (try %d/%d): %s", slot.get("id"), tries, SLOT_TRIES, e)
        if tries < SLOT_TRIES:
            return f"{slot['format']}: {e} (I'll retry it on the next check)"
        planner.link_slot(slot["id"], status="failed")
        if _once(f"slot_failed_told:{slot['id']}", "1"):
            telegram.send(Html(f"⚠️ {b('Gave up on a calendar item')} · {esc(slot['format'])} {esc(slot.get('slot_time') or '')}\n"
                               f"Failed {tries} times: {esc(str(e)[:200])}"))
        return f"{slot['format']}: {e}"


@telegram.via("studio")
def retry_slots() -> list[str]:
    """Hourly: retry ONE calendar slot that failed earlier today and whose time hasn't passed.
    Only slots with a recorded failed try, so the hourly run never makes fresh slots before the 06:00 run."""
    from .agents import planner

    with connect() as db:
        tried = {k[len("slot_tries:"):] for (k, v) in db.execute("SELECT key, value FROM kv WHERE key LIKE 'slot_tries:%'")
                 if v and v != "0"}
    if not tried:
        return []
    for slot in planner.due_to_make():
        if str(slot["id"]) in tried:
            log.info("Retrying calendar slot %s", slot["id"])
            res = _make_slot(slot, {"researched": True})
            return [f"slot_retry:{slot['id']}:{'made' if res == 'made' else 'failed'}"]
    return []


def _day_label(d) -> str:
    return f"{d:%a} {d.day} {d:%b}"


def _pace_line(p: dict) -> str:
    from .agents import goal

    if p["remaining"] == 0:
        return "🎉 Goal reached. Keeping the normal pace."
    if p["days_left"] == 0:
        return f"⏰ Deadline reached · {b(fmt.num(p['remaining']))} to go"
    need = f"{p['needed_per_day']:.0f}" if p["needed_per_day"] >= 10 else f"{p['needed_per_day']:g}"
    status = goal.STATUS_TEXT.get(p["status"], p["status"]).capitalize()
    icon = {"ahead": "🚀", "on_track": "📈", "behind": "🐢", "far_behind": "🚨"}.get(p["status"], "📈")
    if not p.get("measured"):
        return f"{icon} Need {b(need)}/day · measuring growth"
    return f"{icon} {esc(status)} · {b(f'{p['actual_per_day']:+g}')}/day (need {b(need)})"


def _team_summary(team_lines: list[str], checks: list[dict] | None) -> list[str]:
    if checks is not None:
        problems = sum(c.get("status") in ("amber", "red") for c in checks)
        red = sum(c.get("status") == "red" for c in checks)
        setup = sum(c.get("status") == "setup" for c in checks)
    else:
        problems = red = 0
        setup = sum("waiting for" in l.lower() for l in team_lines)
    out = []
    if problems:
        out.append(f"{'🔴' if red else '⚠️'} {b(problems)} problem{'s' if problems != 1 else ''} · tap 🩺 Health")
    else:
        out.append(f"✅ All fine · {b(len(team_lines))} agents working")
    if setup:
        out.append(f"🔧 {b(setup)} account{'s' if setup != 1 else ''} to connect")
    return out


def _agent_line(raw: str) -> Html:
    """'• Ultima: waiting for GUMROAD_TOKEN' -> '<b>Ultima</b> · waiting for store keys (see checklist)'."""
    text = fmt.plain(raw.lstrip("•· ").strip())
    name, sep, rest = text.partition(": ")
    if sep and len(name) <= 20:
        return Html(f"{b(name)} · {esc(rest)}")
    return esc(text)


def morning_text(p: dict, slots: list[dict], failed: list[str], notes: list[str], team_lines: list[str],
                 checks: list[dict] | None = None, made: list[str] | None = None, top: list[str] | None = None) -> str:
    """The 06:00 message, phone-first: his top 3 first, short lines, bold heads, agent details folded."""
    out = [f"<b>☀️ Good morning · {_day_label(_local_now().date())}</b>", "", *([*top, ""] if top else []),
           f"🎯 Followers {b(fmt.num(p['current']))} / {fmt.num(p['target'])}", _pace_line(p), "", "<b>📅 Today</b>"]
    for sl in slots:
        what = sl["format"].title() + (f" #{sl['reel_id']}" if sl["format"] == "reel" and sl.get("reel_id") else "")
        mark = {"failed": " ⚠️ failed", "posted": " ✅", "approved": " 👍", "skipped": " · skipped"}.get(sl.get("status"), "")
        out.append(f"{esc(sl['slot_time'])} · {esc(what)}{mark}")
    if not slots:
        out.append("Nothing planned" if not made else f"{b(len(made))} item{'s' if len(made) != 1 else ''} made")
    if failed:
        out.append(f"⚠️ {b(len(failed))} failed")
    out.append("")
    if made:
        out.append(f"👉 {b(len(made))} to approve · tap ✅ Approvals")
    if failed or notes:
        out.append(fold("Notes", [*map(esc, notes), *(esc(f[:200]) for f in failed)]))
    out += ["", "<b>👥 Team</b>", *_team_summary(team_lines, checks)]
    if team_lines:
        out.append(fold("Each agent", [_agent_line(l) for l in team_lines]))
    return Html("\n".join(out).replace("\n\n\n", "\n\n").strip())


def morning_voice(p: dict, slots: list[dict], team_lines: list[str], checks: list[dict] | None) -> str:
    """Short spoken version of the morning message."""
    said = [f"Good morning. You have {p['current']} followers out of {p['target']}."]
    if slots:
        said.append("Today: " + ", ".join(f"{s['format']} at {s['slot_time']}" for s in slots) + ".")
    problems = sum(c.get("status") in ("amber", "red") for c in checks or [])
    said.append(f"The team has {problems} problem{'s' if problems != 1 else ''} to look at." if problems
                else "The team is all fine.")
    return " ".join(said)


def _slot_for_reel(reel_id: int) -> dict | None:
    with connect() as db:
        try:
            row = db.execute("SELECT * FROM calendar WHERE reel_id=? AND format='reel' ORDER BY id LIMIT 1", (reel_id,)).fetchone()
        except Exception:  # calendar table not created yet
            return None
    return dict(row) if row else None


def _reel_is_due(r, local, force: bool) -> bool:
    """Calendar slot time if the reel has one; otherwise the old once-a-day schedule.post time."""
    if force:
        return True
    slot = _slot_for_reel(r["id"])
    if slot:
        from .agents import planner

        return planner.slot_due_utc(slot) <= datetime.now(timezone.utc)
    # No slot (a /make reel, a reel-lab build, a re-made one): from the post time on, one every 3 hours (any reel
    # counts), until 23:00. It used to be one per DAY, so approved reels piled up for days (#12, #21, #23 in Dec).
    post_h, post_m = map(int, settings()["schedule"]["post"].split(":"))
    with connect() as db:
        last = kv_get(db, "last_post_at")
    if last:
        try:
            if datetime.now(timezone.utc) - datetime.fromisoformat(last) < timedelta(hours=UNSLOTTED_GAP_H):
                return False
        except ValueError:
            pass
    return (post_h, post_m) <= (local.hour, local.minute) and local.hour < 23


UNSLOTTED_GAP_H = 3
POST_TRIES = 3  # Instagram rejecting the same reel this many times: give up on it so the reels behind it still go out


@telegram.via("studio")
def _post_due_reel(force: bool = False, only: int | None = None) -> str | None:
    """Post the best due approved reel (agents/pick.py; `only` = that one). A reel Instagram keeps rejecting is set aside ('post_failed') after
    POST_TRIES failed attempts (kv post_tries:<id>), the owner is told once, and the next due reel goes instead."""
    local = _local_now()
    if not force and (_too_soon() or not pick.may_post(local)):
        return None  # 14 Dec: 7 overdue reels went out hourly after a block lifted, and Instagram blocked us again
    with connect() as db:
        approved = db.execute("SELECT * FROM reels WHERE status='approved' AND parent_id IS NULL ORDER BY id").fetchall()
    for r in [x for x in approved if x["id"] == only] if only else pick.queue(approved):
        if not _reel_is_due(r, local, force):
            continue
        from .publish import instagram as _ig

        if _ig.blocked_until():  # Instagram's anti-spam pause: the other socials still get it (Instagram later)
            if _post_elsewhere(r):
                return None
            continue
        try:
            media_id, video = _publish_to_instagram(r)
        except Exception as e:
            if isinstance(e, _ig.Blocked) or _ig.is_block(e):
                log.warning("Instagram blocked posting reel %d; paused, not counted as a try", r["id"])
                _post_elsewhere(r)
                return None
            with connect() as db:
                tries = int(kv_get(db, f"post_tries:{r['id']}", "0") or 0) + 1
                kv_set(db, f"post_tries:{r['id']}", str(tries))
                if tries >= POST_TRIES:
                    db.execute("UPDATE reels SET status='post_failed', updated_at=? WHERE id=?", (now(), r["id"]))
            log.warning("Posting reel %d failed (try %d/%d): %s", r["id"], tries, POST_TRIES, e)
            if tries < POST_TRIES:
                raise
            if _once(f"post_failed_told:{r['id']}", "1"):
                telegram.send(Html(f"⚠️ {b('Gave up posting')} · Reel #{r['id']}\nPosting failed {tries} times "
                                   f"({esc(str(e)[:200])}). Moving on to the next approved reel."))
            continue
        _after_post(r, media_id, video, local)
        return media_id
    return None


def _publish_to_instagram(r) -> tuple[str, str]:
    """Everything that can make Instagram refuse a reel (video fetch, upload). Counted as a posting try."""
    from .publish import instagram

    if not _guide_url(r["id"]):
        _publish_guide(r["id"])  # make sure the DM link exists before comments start
    caption = json.loads(r["script_json"]).get("caption", "")
    tags = " ".join(json.loads(r["script_json"]).get("hashtags", []))
    video = _reel_video(r)
    try:  # an earlier try may have gone live although Instagram answered with an error: never post it twice
        since = datetime.fromisoformat(str(r["updated_at"]).replace("Z", "+00:00"))
        already = instagram.recent_post(caption, since if since.tzinfo else since.replace(tzinfo=timezone.utc))
    except Exception:  # noqa: BLE001
        already = None
    if already:
        log.warning("Reel %d is already on Instagram (%s): recording it, not posting again", r["id"], already)
        return already, video
    from . import series

    label = series.part_label(r["id"])  # "Agent Pipelines · Part 3" for a series reel, counted now
    caption = f"{label}\n\n{caption}" if label else caption
    return instagram.publish_reel(str(video), f"{caption}\n\n{tags}".strip()), video


def _too_soon() -> bool:
    with connect() as db:
        last = kv_get(db, "last_post_at")
    try:
        return bool(last) and datetime.now(timezone.utc) - datetime.fromisoformat(last) < timedelta(hours=UNSLOTTED_GAP_H)
    except ValueError:
        return False


def _post_elsewhere(r) -> bool:
    """Instagram is blocked (owner, 12 Dec: "let the videos still upload in multiple socials"): the approved reel goes
    to YouTube and Chiron's platforms (Facebook, Threads, Bluesky) now, and stays 'approved' so Instagram posts it once
    the block lifts. Done once per reel (kv elsewhere:<id>); Chiron is told so it doesn't cross-post it a second time.
    True if it went out now (counts for the posting pace), False if it already had."""
    with connect() as db:
        if kv_get(db, f"elsewhere:{r['id']}"):
            return False
        kv_set(db, f"elsewhere:{r['id']}", now())
        kv_set(db, f"chiron:queued:{r['id']}", now())  # Chiron's own tick skips it when Instagram posts it later
        kv_set(db, "last_post_at", datetime.now(timezone.utc).isoformat())  # keep the usual pace between reels
    if not _guide_url(r["id"]):
        _publish_guide(r["id"])  # the guide link the captions point to
    yt = _post_youtube(r["id"])  # sends its own ▶️ / ⚠️ note
    lines = []
    try:
        from .growth import chiron

        lines = chiron._queue(dict(r))
    except Exception as e:  # noqa: BLE001 - nothing connected yet / one platform down: YouTube still went out
        log.warning("Cross-post of reel %d while Instagram is blocked: %s", r["id"], type(e).__name__)
    went = (["YouTube"] if yt else []) + (["Facebook, Threads and Bluesky (in your approvals)"] if lines else [])
    telegram.send(Html(f"📤 {b('Instagram is paused')} · Reel #{r['id']} "
                       + (f"goes to {' and '.join(went)} now." if went else "couldn't go anywhere else yet.")
                       + "\nInstagram gets it when the block lifts."))
    return True


def _after_post(r, media_id: str, video, local) -> None:
    """Posted: record it (outside the counted try, so a hiccup here never re-posts the reel)."""
    with connect() as db:
        db.execute("UPDATE reels SET status='posted', ig_media_id=?, posted_at=?, updated_at=? WHERE id=?",
                   (media_id, now(), now(), r["id"]))
        kv_set(db, "last_post_date", local.date().isoformat())
        kv_set(db, "last_post_at", datetime.now(timezone.utc).isoformat())
        kv_set(db, f"post_tries:{r['id']}", "0")
    telegram.send(Html(f"✅ {b('Posted')} · Reel #{r['id']}\nLive on Instagram now"))
    _post_youtube(r["id"], str(video))
    try:  # Miura: share it with the Agent Lab community (Chiron cross-posts on its own tick)
        from .growth import miura

        miura.announce_reel(r["id"])
    except Exception as e:
        log.warning("Community announce failed: %s", e)


def approve_and_post(reel_id: int) -> dict:
    """Owner approved outside Telegram (e.g. via the Actions tab): mark approved and post right away."""
    with connect() as db:
        db.execute("UPDATE reels SET status='approved', updated_at=? WHERE id=? AND status!='posted'", (now(), reel_id))
    media = _post_due_reel(force=True, only=reel_id)
    return {"reel_id": reel_id, "posted_media_id": media}


def status_text() -> str:
    with connect() as db:
        rows = db.execute("SELECT status, COUNT(*) FROM reels GROUP BY status").fetchall()
        ideas = db.execute("SELECT COUNT(*) FROM content_map WHERE status='idea'").fetchone()[0]
        hooks_n = db.execute("SELECT COUNT(*) FROM hooks").fetchone()[0]
        last = kv_get(db, "last_post_date", "never")
        queue = json.loads(kv_get(db, "queue", "[]"))
    names = {"posted": "✅ Posted", "approved": "👍 Approved", "awaiting_approval": "⏳ Waiting for you",
             "needs_review": "👀 Needs review", "rendered": "🎞 Rendered", "scripted": "✍️ Scripted",
             "planned": "📝 Planned", "rejected": "❌ Rejected", "retired": "🗂 Retired", "trial_posted": "🧪 Hook trials",
             "post_failed": "⚠️ Couldn’t post"}
    out = [f"<b>{'⏸ Diablo is paused' if paused() else '▶️ Diablo is running'}</b>", "", "<b>🎬 Reels</b>"]
    out += [f"{esc(names.get(st, st.replace('_', ' ').title()))} {b(n)}" for st, n in rows] or ["None yet"]
    last_txt = _nice_day(last) if last and last != "never" else "never"
    out += ["", f"💡 Ideas {b(ideas)} · 🪝 Hooks {b(hooks_n)}", f"📤 Last post {b(last_txt)}"]
    if queue:
        out.append(fold(f"🛠 Queued ({len(queue)})", list(queue)))
    return Html("\n".join(out))


def handle_action(a: dict, done: list) -> None:
    """One Telegram tap or command from the owner. A failure is contained: the taps after it in the same batch
    still run (poll() has already marked them read, so an exception here used to lose them)."""
    with telegram.channel(chat_for(a)):
        from . import undo

        try:
            snap = undo.before(a)
        except Exception as e:  # noqa: BLE001 - undo is a comfort, never a reason to lose the tap
            log.warning("Undo snapshot failed: %s", type(e).__name__)
            snap = None
        try:
            _handle_action(a, done)
            undo.after(snap)
        except Exception as e:  # noqa: BLE001
            log.exception("Tap %s failed", a.get("type"))
            try:
                telegram.send(f"⚠️ That didn't work ({type(e).__name__}). Please tap it or send it again.")
            except Exception:  # noqa: BLE001 - Telegram itself is down; the log has it
                pass


# Three chats (owner, 21 Dec): a tap or command answers in the chat its kind belongs to, else where it came from.
SALES_TAPS = {"offer", "find", "mail", "cm", "lead", "leads", "now", "agency", "clients",
              "mynumber", "testimonial", "ref", "connections", "conn", "price", "proposal", "callbrief", "deals"}
STUDIO_TAPS = {"approve", "reject", "xapprove", "xreject", "make", "post", "repost", "repost_no", "reel_lab",
               "voices", "style", "vo", "reelbuild", "rl"}
LI_STUDIO = {"ok", "okall", "skip", "done", "edit", "rewrite", "plan", "pages", "profile", "personal", "reel"}


def chat_for(a: dict) -> str:
    t = a.get("type")
    if t == "li":
        return "studio" if str(a.get("arg") or "").split(":")[0].split(" ")[0].lower() in LI_STUDIO else "sales"
    if t in SALES_TAPS:
        return "sales"
    if t in STUDIO_TAPS:
        return "studio"
    return a.get("bot") or "main"


def _waiting_to_post() -> int:
    with connect() as db:
        return db.execute("SELECT COUNT(*) FROM reels WHERE status='approved' AND parent_id IS NULL").fetchone()[0]


def _handle_action(a: dict, done: list) -> None:
    t = a["type"]
    if t in ("approve", "reject") and a.get("reel_id"):
        with connect() as db:
            db.execute("UPDATE reels SET status=?, updated_at=? WHERE id=?",
                       ("approved" if t == "approve" else "rejected", now(), a["reel_id"]))
        when = ""
        if t == "approve" and _waiting_to_post() > 1:
            when = "\n📅 One reel goes out a day, the strongest first."
        elif t == "approve":
            slot = _slot_for_reel(a["reel_id"])
            when = (f"\n📅 Posts {esc(_nice_day(slot['date']))} · {esc(slot['slot_time'])} IST\nInstagram + YouTube" if slot
                    else f"\n📅 Posts at {esc(settings()['schedule']['post'])} IST")
        telegram.send(Html(f"✅ {b('Approved')} · Reel #{a['reel_id']}{when}") if t == "approve"
                      else Html(f"❌ {b('Rejected')} · Reel #{a['reel_id']}"))
    elif t in ("xapprove", "xreject") and a.get("reel_id"):
        from .production import carousel

        text = carousel.on_action(t, a["reel_id"])
        if t == "xapprove":
            slot = _schedule_extra(a["reel_id"])
            if slot:  # say the calendar time, not the module's default
                kind = (carousel.get(a["reel_id"]) or {}).get("kind", "item")
                text = f"✅ Approved {kind} #{a['reel_id']}. Posting {_nice_day(slot['date'])} at {slot['slot_time']} IST."
        telegram.send(text)
    elif t == "make" and a.get("arg"):
        with connect() as db:
            q = json.loads(kv_get(db, "queue", "[]")) + [a["arg"]]
            kv_set(db, "queue", json.dumps(q))
        now_ = start_make_now()
        telegram.send(Html(f"🛠 {b('On it')}\nA reel about {fmt.i(a['arg'])}\n"
                           + ("Started now; about 10 minutes." if now_ else "I'll send it when it's ready.")))
    elif t in ("pause", "resume"):
        with connect() as db:
            kv_set(db, "paused", "1" if t == "pause" else "0")
            if t == "pause":
                today = _local_now().date().isoformat()
                kv_set(db, "paused_since", today)
                kv_set(db, "pause_reminded", today)  # no reminder on the day he pauses
        telegram.send("⏸ Paused. Nothing will be made or posted." if t == "pause" else "▶️ Running again.")
    elif t == "ping":
        telegram.send("✅ Tap received. Telegram approvals are working.")
    elif t == "status":
        telegram.send(status_text())
    elif t == "calendar":
        from .agents import planner

        local = _local_now()
        telegram.send(planner.week_text())
        try:
            telegram.send_photos([str(planner.month_image(local.year, local.month))])
        except Exception as e:
            log.warning("Calendar image failed: %s", e)
    elif t == "goal":
        from .agents import goal

        telegram.send(goal.daily_line())
    elif t == "post":
        if not _post_due_reel(force=True):
            telegram.send("Nothing approved to post right now.")
    elif t == "af":  # Carrera's daily affiliate form buttons
        from .money import affdesk

        telegram.send(affdesk.handle_tap(str(a.get("arg") or "")))
    elif t in ("dg", "ap", "rj"):
        from . import team

        reply = team.handle_tap(t, str(a.get("arg") or ""))
        if reply:
            telegram.send(reply)
    elif t == "team":
        from . import team

        reply = team.handle_command(a.get("cmd", ""), a.get("arg", ""))
        if reply:
            telegram.send(reply)
    elif t == "reel_lab":  # the owner shared a reel (file or link)
        from . import reel_lab
        from .production import camera

        if a.get("file_id") and camera.is_mine(a.get("arg")):  # "my video": the owner on camera, not a reference reel
            camera.intake(a["file_id"], str(a["arg"]))
        else:
            reel_lab.start(url=a.get("url"), file_id=a.get("file_id"), caption=str(a.get("arg") or ""))
    elif t == "rl":  # the reel desk's buttons
        from .agents import reel_desk

        reply = reel_desk.tap(str(a.get("arg") or ""))
        if reply:
            telegram.send(reply)
    elif t == "fix":
        from . import engineer

        what = str(a.get("arg") or "").strip()
        if not what:
            open_jobs = [j for j in engineer.jobs() if j["status"] in ("queued", "working", "review")]
            telegram.send("🛠 Engineer: " + ("; ".join(f"#{j['id']} {j['status']}: {j['what'][:60]}" for j in open_jobs)
                                             or "nothing in progress. Tell me what to fix or build: /fix <what>"))
        elif what.lower().startswith("cancel ") and what.split()[1].lstrip("#").isdigit():
            n = int(what.split()[1].lstrip("#"))
            telegram.send(f"🛠 Job #{n} cancelled." if engineer.cancel(n) else f"🛠 Job #{n} is already finished or unknown.")
        else:
            job = engineer.queue(what, "owner")
            from .strategist import ENG_ACK

            if job["status"] != "exists":  # else the engineer already told him what does it today
                telegram.send("🛠 Job #" + str(job["id"])
                              + ("" if job["status"] in ("working", "queued") else f" ({job['status']})")
                              + ": " + telegram.vary("eng_ack", ENG_ACK))
    elif t in ("company", "project", "ceo", "officer"):  # Tempest companies, their CEO agents and officers
        from . import companies, officers

        arg = str(a.get("arg") or "")
        telegram.send({"company": companies.command, "project": companies.add_project, "ceo": companies.ask,
                       "officer": officers.command}[t](arg))
    elif t == "brief":  # the courthouse: founder-skill judges a company idea; GO opens the company
        from . import courthouse

        telegram.send(courthouse.hear(str(a.get("arg") or "")))
    elif t == "ideas":
        from . import courthouse

        telegram.send(courthouse.vault(str(a.get("arg") or "")))
    elif t == "lead":  # one lead at a time with its WhatsApp message: /lead [city|stats], buttons lead:sent:<id> ...
        from . import outreach

        out = outreach.command(str(a.get("arg") or ""))
        if out:
            telegram.send(out)
    elif t == "leads":  # /leads <city> [100] [: types], or the "Make the 100 CSV" button (leads:full:<city>)
        from . import leadlist

        arg = str(a.get("arg") or "")
        telegram.send(leadlist.start(arg[5:] + " 100" if arg.startswith("full:") else arg))
    elif t == "paper":  # AI Trading Lab: /paper (scorecard) or /paper backtest
        from . import paperlab

        telegram.send(paperlab.command(str(a.get("arg") or "")))
    elif t == "repost":  # failed reels the owner approved earlier: back in the queue (one every 3 h)
        arg = str(a.get("arg") or "")
        with connect() as db:
            ids = [r["id"] for r in db.execute("SELECT id FROM reels WHERE status='post_failed' ORDER BY id")]
            if arg == "new3":  # Instagram's anti-spam limit (2207051) bites when many posts go out: newest few only
                ids = ids[-3:]
            elif arg not in ("all", ""):
                ids = [i for i in ids if str(i) == arg]
            for i in ids:
                db.execute("UPDATE reels SET status='approved', updated_at=? WHERE id=?", (now(), i))
                kv_set(db, f"post_tries:{i}", "0")
        telegram.send(f"🔁 {len(ids)} reel{'s' if len(ids) != 1 else ''} back in the posting queue: one every 3 hours, "
                      "newest format fix included." if ids else "No failed reels to retry.")
    elif t == "repost_no":
        telegram.send("OK, the failed reels stay aside.")
    elif t == "undo":
        from . import undo

        telegram.send(undo.last(), buttons=[[("📍 Where I left off", "now")]])
    elif t == "find":  # "what did I send DLR Grand?"
        from . import finder

        out = finder.search(str(a.get("arg") or ""))
        if out:
            telegram.send(out)
    elif t == "offer":  # /offer <company> until <date> <words>: his special offer, with an end date
        from . import offers

        telegram.send(offers.command(str(a.get("arg") or "")))
    elif t in ("price", "deals", "proposal", "callbrief"):  # sales desk: approved prices, deals, proposal PDF, call brief
        from . import callbrief, deals, prices, proposal

        out = {"price": prices, "deals": deals, "proposal": proposal, "callbrief": callbrief}[t].command(str(a.get("arg") or ""))
        if out:
            telegram.send(out)
    elif t == "mynumber":  # his public WhatsApp number on demo sites
        from . import website_agency

        telegram.send(website_agency.set_number(str(a.get("arg") or "")))
    elif t in ("testimonial", "ref"):  # /testimonial <client>: <words>, and the buttons ref:sent|no|yes|private:<id>
        from . import referrals

        out = referrals.command(str(a.get("arg") or ""))
        if out:
            telegram.send(out)
    elif t in ("connections", "conn"):  # his LinkedIn connections: status, delete (conn:wipe)
        from . import connections

        out = connections.command(str(a.get("arg") or ""))
        if out:
            telegram.send(out)
    elif t == "now":  # 📍 where he left off: the open card in every queue, with buttons to bring it back
        from . import leftoff

        leftoff.screen()
    elif t in ("mail", "cm"):  # cold email desk (Veneno): /mail [status|setup|pause|resume|review|find], cm:<kind>:<id>
        from . import coldmail

        out = coldmail.command(str(a.get("arg") or ""))
        if out:  # '' = the next email card already went out
            telegram.send(out)
    elif t == "li":  # LinkedIn AI Agent (Shion): /li [plan|pause|resume|rewrite|...] and its buttons (li:ok:<id>, ...)
        from . import linkedin

        out = linkedin.command(str(a.get("arg") or ""))
        if out:  # '' = an invite card already went out
            telegram.send(out)
    elif t == "agency":  # Offdefault's AI website agency
        from . import website_agency

        telegram.send(website_agency.command(str(a.get("arg") or "")))
    elif t == "clients":  # the client room for one company
        from . import client_room

        telegram.send(client_room.command(str(a.get("arg") or "")))
    elif t == "skills":
        from . import knowledge

        telegram.send(fmt.Html(knowledge.catalog()))
    elif t == "voices":  # hear the reel voices, tap one to use it
        from . import voices

        telegram.send(voices.send_samples(str(a.get("arg") or "")))
    elif t == "style":  # "Use this style" button under a style test reel
        from .production import style_test

        telegram.send(style_test.pick(str(a.get("arg") or "")))
    elif t == "vo":  # "Use this voice" button
        from . import voices

        telegram.send(voices.pick(str(a.get("arg") or "")))
    elif t == "reelbuild":
        from . import reel_lab

        telegram.send(reel_lab.build(str(a.get("arg") or "")))
    elif t == "propose":
        from . import strategist

        n = strategist.propose(focus=str(a.get("arg") or ""), force=True)
        if not n:
            telegram.send("No new moves worth your time right now; the ones waiting for you still stand. /approvals")
    elif t == "approveall":
        from . import team

        reply = team.handle_tap("dg", "all")
        if reply:
            telegram.send(reply)
    elif t == "setnum":
        from . import pa

        telegram.send(pa.set_number(str(a.get("arg") or "")))
    elif t == "hq":
        from . import relay

        if relay.url():
            with connect() as db:
                link = kv_get(db, "hq_link") or f"{relay.url()}/hq"
            telegram.send(f"🏰 Tempest HQ, live: {link}\n(Also the menu button next to the message box.)")
        else:
            telegram.send("The live HQ needs the instant-tap relay switched on (manual job relay-setup).")
    elif t == "chat":  # free text that reached a GitHub run (e.g. a voice note): the PA brain answers
        from . import relay

        out = relay.chat(str(a.get("arg") or "")) if relay.url() else None
        if out is None:
            telegram.send(telegram.HELP, buttons=telegram.MENU)
        elif a.get("spoken") and out.get("reply") and settings().get("telegram", {}).get("voice_replies", True):
            try:  # he spoke, so he hears the answer too (the words are already in the chat)
                telegram.send_voice(str(out["reply"])[:500])
            except Exception as e:  # noqa: BLE001
                log.warning("Voice reply failed: %s", type(e).__name__)
        if out and out.get("action"):  # the brain chose a command: run it here, in this run
            act = telegram.text_action(f"{out['action']['cmd']} {out['action'].get('arg', '')}".strip())
            if act["type"] not in ("chat", "help"):
                handle_action(act, done)
    else:  # help, start, anything unknown: the command list + the phone keyboard
        telegram.send(telegram.HELP, buttons=telegram.MENU)
    done.append(t)



def listen(minutes: float = 8) -> dict:
    """Stay online for a few minutes and act on taps the moment they arrive (used for live tests)."""
    import time

    done: list = []
    telegram.send(f"👂 I'm listening live for {int(minutes)} minutes. Tap Approve on today's items again (or send /status).")
    end = time.time() + minutes * 60
    while time.time() < end:
        for a in telegram.poll(wait=25):
            handle_action(a, done)
    return {"handled": done}


@telegram.via("studio")
def make_next() -> bool:
    """Make the next reel on the /make queue and send it for approval. True when one was made."""
    from .agents import reel_desk

    if reel_desk.make_next():  # a reel he asked to have remade comes first
        return True
    with connect() as db:
        queue = json.loads(kv_get(db, "queue", "[]"))
        if queue:
            kv_set(db, "queue", json.dumps(queue[1:]))
    if not queue:
        return False
    try:
        report = daily(topic=queue[0], skip_research=True)
        send_for_approval(report["reel_id"])
        return True
    except Exception as e:
        telegram.send(f"⚠️ Couldn't make the reel about \"{queue[0]}\": {e}")
        return False


def start_make_now() -> bool:
    """Start the make-next job on GitHub at once instead of waiting for the 2-hour check."""
    import os

    import requests

    tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (tok and repo):
        return False
    try:
        r = requests.post(f"https://api.github.com/repos/{repo}/actions/workflows/manual.yml/dispatches", timeout=30,
                          headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"},
                          json={"ref": "main", "inputs": {"job": "make-next"}})
        return r.status_code == 204
    except Exception as e:  # noqa: BLE001
        log.warning("Couldn't start make-next: %s", e)
        return False


@telegram.via("studio")
def _offer_repost() -> None:
    """Once (8 Dec 2026): reels that failed only because of the old video format get a one-tap retry."""
    with connect() as db:
        failed = [r["id"] for r in db.execute("SELECT id FROM reels WHERE status='post_failed' ORDER BY id")]
    if failed and _once("repost_offer", "ig-format-8dec"):
        telegram.send(Html(f"🔧 {b('Fixed')}: Instagram refused {len(failed)} of your approved reels "
                           f"(#{', #'.join(map(str, failed))}), most likely because of the video format (sound at 96 kHz, "
                           "Instagram's spec is 48 kHz). Every reel is now converted to Instagram's exact format before upload.\n"
                           "Instagram also showed its anti-spam limit ('Action is blocked') this week, so I'd retry only the newest 3, "
                           "one every 3 hours."),
                      buttons=[[("🔁 Retry newest 3", "repost:new3")],
                               [("Retry all", "repost:all"), ("Leave them", "repost_no:x")]])


def hourly() -> dict:
    """Every hour: handle your taps/commands, post at peak time, check trial reels."""
    done = []
    from . import relay
    if relay.ensure() and _once("relay_on_told", "1"):  # once ever, not after every redeploy of the Worker
        telegram.send("⚡ Instant taps are on: your buttons now work within about a minute.")
    for a in telegram.poll():
        handle_action(a, done)
    _offer_repost()

    if paused():
        _pause_reminder()
        return {"handled": done, "paused": True}

    # One queued /make request per hour (a render takes a few minutes).
    if make_next():
        done.append("made")
    else:  # otherwise one calendar slot that failed this morning gets its second try
        done += retry_slots()

    try:
        if _post_due_reel():
            done.append("posted")
    except Exception as e:  # tell the owner once a day instead of failing every hour
        log.warning("Posting failed: %s", e)
        if _once("post_error_notified", _local_now().date().isoformat()):
            telegram.send(f"⚠️ Couldn't post the approved reel to Instagram: {e}\nI'll keep retrying every hour.")

    done += run_departments()
    try:  # the reel desk: old reels, uploads, comment replies, camera script (each once per day or week)
        from .agents import reel_desk

        with telegram.channel("studio"):
            done += reel_desk.tick()
    except Exception as e:  # noqa: BLE001
        log.warning("Reel desk failed: %s", type(e).__name__)
    try:  # GitHub keys that end soon (or ended)
        from . import keys

        line = keys.tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Key check failed: %s", type(e).__name__)
    try:  # Diablo's engineer: daily self-audit -> fix jobs; keep the queue moving
        from . import engineer

        with connect() as conn:
            audit_due = kv_get(conn, "engineer_audit_day") != datetime.now(timezone.utc).date().isoformat()
            if audit_due:
                kv_set(conn, "engineer_audit_day", datetime.now(timezone.utc).date().isoformat())
        if audit_due:
            done += engineer.audit(done)
        else:
            engineer.dispatch()
    except Exception as e:  # noqa: BLE001
        log.warning("Engineer failed: %s", e)
    from . import llm, results, selftest, slim

    for job in (llm.brain_check, results.tick, slim.tick, selftest.tick):  # each guards its own period (a week, a month)
        try:
            done += job()
        except Exception as e:  # noqa: BLE001
            log.warning("%s failed: %s", job.__module__, type(e).__name__)
    try:  # a shared reel Gemini couldn't watch earlier: second look (silent unless it works)
        from . import reel_lab

        if reel_lab.retry_pending():
            done.append("reel_lab_retry")
    except Exception as e:  # noqa: BLE001
        log.warning("Reel lab retry failed: %s", e)
    try:  # Tempest companies: each CEO agent reports once a day (one company per run, StayEdge first)
        from . import companies

        done += companies.tick()
    except Exception as e:  # noqa: BLE001
        log.warning("Company CEOs failed: %s", e)
    try:  # Offdefault's AI website agency: Monday prospecting + demo sites
        from . import website_agency

        line = website_agency.tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Website agency failed: %s", e)
    try:  # AI Trading Lab: paper trading (fake money) after each NSE close, Saturday scorecard
        from . import paperlab

        line = paperlab.tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Paper lab failed: %s", e)
    try:  # a lead who answered and still waits for him: again every 3 hours, 09:00-21:00
        from . import outreach

        line = outreach.alert_tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Lead alerts failed: %s", type(e).__name__)
    try:  # follow-up reminders for leads the owner messaged (day 3 and 7, closed after 14)
        from . import outreach

        line = outreach.tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Lead follow-ups failed: %s", e)
    try:  # two weeks after a client is won: a ready testimonial + introduction ask
        from . import referrals

        line = referrals.tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Referrals failed: %s", type(e).__name__)
    try:  # LinkedIn AI Agent: weekly drafts, the owner's taps, posting, prospects, follow-up reminders
        from . import linkedin

        line = linkedin.tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("LinkedIn office failed: %s", e)
    try:  # cold email (Veneno): morning drafts for his approval, sending, follow-ups, replies
        from . import coldmail

        line = coldmail.tick()
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Cold email failed: %s", e)
    try:  # Diablo's daily growth moves for Tempest, each waiting for the owner's tap
        from . import strategist

        if strategist.propose():
            done.append("proposals")
    except Exception as e:  # noqa: BLE001
        log.warning("Proposals failed: %s", e)
    try:  # one evening message with the day's results
        from . import today

        line = today.evening_tick(_local_now())
        if line:
            done.append(line)
    except Exception as e:  # noqa: BLE001
        log.warning("Evening message failed: %s", type(e).__name__)
    sync_sheet()

    try:  # weekly: sends-per-reach note + a hook test offered for his tap (13 Dec)
        with telegram.channel("studio"):
            hooktest_on = hooktest.tick()
        if hooktest_on:
            done.append("hooktest")
    except Exception as e:  # noqa: BLE001
        log.warning("Hook test offer failed: %s", e)
    # Trial-reel tests that are ready to judge.
    with connect() as db:
        parents = [r[0] for r in db.execute(
            "SELECT DISTINCT parent_id FROM reels WHERE parent_id IS NOT NULL AND status='trial_posted'")]
    for pid in parents:
        res = hooktest.evaluate(pid)
        if res.get("status") == "winner":
            telegram.send(to="studio", text=f"🏆 Hook test for reel #{pid}: \"{res['winner']['hook']}\" won.\n{res['lesson']}\n"
                          + res.get("action_for_you", ""))
    return {"handled": done}


def _pause_reminder() -> None:
    """While paused, remind the owner at most once a day (kv pause_reminded) so a forgotten pause is seen."""
    if not _once("pause_reminded", _local_now().date().isoformat()):
        return
    with connect() as db:
        since = kv_get(db, "paused_since")
        waiting = db.execute("SELECT COUNT(*) FROM reels WHERE status='approved' AND parent_id IS NULL").fetchone()[0]
    when = f"since {_nice_day(since)}" if since else "for a while"
    telegram.send(f"⏸ I'm paused {when}: nothing is being made or posted. Send /resume to restart. "
                  f"{waiting} approved reel{'s' if waiting != 1 else ''} waiting.")


def _nice_day(d: str) -> str:
    """'2026-11-29' -> 'today' / 'tomorrow' / 'Mon 30 Nov'."""
    day = datetime.fromisoformat(d).date()
    today = _local_now().date()
    return {0: "today", 1: "tomorrow"}.get((day - today).days, day.strftime("%a %d %b"))


def _schedule_extra(extra_id: int) -> dict | None:
    """A carousel/story approved on Telegram goes out at its calendar slot time."""
    try:
        from .agents import planner

        with connect() as db:
            slot = db.execute("SELECT * FROM calendar WHERE extra_id=? LIMIT 1", (extra_id,)).fetchone()
            if slot:
                due = planner.slot_due_utc(dict(slot)).isoformat()
                db.execute("UPDATE extras SET due_at=? WHERE id=?", (due, extra_id))
                return dict(slot)
    except Exception as e:
        log.warning("Scheduling extra %s failed: %s", extra_id, e)
    return None


def make_extras(reel_id: int) -> list[str]:
    """Carousel & Stories department: story arc for every reel, carousel on the configured days."""
    from .production import carousel

    made = []
    for kind in (["story"] if settings().get("extras", {}).get("stories", True) else []) + \
            (["carousel"] if carousel.wants_carousel() else []):
        try:
            _store_extra(carousel.make(reel_id, kind))  # renders, stores and sends the preview
            made.append(kind)
        except Exception as e:
            log.warning("%s for reel %d failed: %s", kind, reel_id, e)
    return made


def sync_sheet() -> None:
    """Records department: mirror everything into the live Google Sheet (no-op until set up)."""
    try:
        from .publish import sheets

        if sheets.enabled():
            sheets.sync()
    except Exception as e:
        log.warning("Sheet sync failed: %s", e)


def preflight() -> list[str]:
    """Before anything is due: every approved item must have its files in the media store.
    If one is missing, rebuild it now (hours early) instead of failing at post time."""
    from pathlib import Path

    from . import media

    fixed: list[str] = []
    if not media.enabled():
        return fixed
    with connect() as db:
        reels = db.execute("SELECT * FROM reels WHERE status='approved' AND parent_id IS NULL").fetchall()
    for r in reels:
        if r["video_path"] and media.exists(r["video_path"]):
            continue
        try:
            vp = _reel_video(r)
            if vp and Path(vp).exists() and media.put(vp):
                if vp != r["video_path"]:
                    with connect() as db:
                        db.execute("UPDATE reels SET video_path=? WHERE id=?", (vp, r["id"]))
                fixed.append(f"reel #{r['id']}")
        except Exception as e:
            telegram.send(f"⚠️ Reel #{r['id']} is approved but its video is missing and couldn't be rebuilt: {e}")
    with connect() as db:
        try:
            extras = db.execute("SELECT * FROM extras WHERE status='approved'").fetchall()
        except Exception:
            extras = []
    if any(not all(media.exists(p) for p in json.loads(x["paths_json"] or "[]")) for x in extras):
        _restore_extras()
        fixed.append("carousel/story images")
    return fixed


def overdue_alerts() -> None:
    """Tell the owner (once per item) when something approved is more than an hour past its slot."""
    from datetime import timedelta, timezone

    now_utc = datetime.now(timezone.utc)
    late: list[str] = []
    with connect() as db:
        reels = db.execute("SELECT id FROM reels WHERE status='approved' AND parent_id IS NULL").fetchall()
        try:
            extras = db.execute("SELECT id, kind, due_at FROM extras WHERE status='approved' AND due_at IS NOT NULL").fetchall()
        except Exception:
            extras = []
    for r in [] if pick.on_pace() else reels:  # one a day goes out: the others are waiting their turn, not late
        slot = _slot_for_reel(r["id"])
        if slot:
            from .agents import planner

            if planner.slot_due_utc(slot) < now_utc - timedelta(hours=1):
                late.append((f"reel:{r['id']}", f"reel #{r['id']} (slot {slot['slot_time']})"))
    for x in extras:
        if datetime.fromisoformat(x["due_at"]) < now_utc - timedelta(hours=1):
            late.append((f"extra:{x['id']}", f"{x['kind']} #{x['id']}"))
    for key, label in late:
        if _once(f"late:{key}", "1"):
            telegram.send(f"⏰ {label} is over an hour late. I'm retrying on every check; tap /status for details.")


def run_departments() -> list[str]:
    """Diablo's governance of the departments that run on the hourly beat."""
    done: list[str] = []
    local = _local_now()

    # Preflight: files for approved items are safe before their slot; alert on anything late.
    try:
        if preflight():
            done.append("preflight")
        overdue_alerts()
    except Exception as e:
        log.warning("Preflight failed: %s", e)

    # Engagement: answer keyword comments and DM the guide (only once something is posted).
    with connect() as db:
        any_posted = db.execute("SELECT 1 FROM reels WHERE status='posted' LIMIT 1").fetchone()
    if any_posted and settings().get("engage", {}).get("enabled", True):
        try:
            from .engage import comments as engage

            res = engage.run(guide_url_for=_guide_url)
            if res.get("comments") or res.get("errors"):
                telegram.send(engage.summary_text(res))
            if res.get("needs_permission") and res.get("permission_first_seen"):
                telegram.send("🔐 To DM guides automatically I need one more Meta permission "
                              f"({res['needs_permission']}). Steps are in docs/integration/engagement.md.")
            done.append("engage")
            # DM inbox: PDF for people who replied, welcome for first-time DMs (24h window)
            fu = engage.followups(guide_url_for=_guide_url)
            if fu.get("pdfs") or fu.get("welcomes"):
                telegram.send(engage.followups_summary(fu))
            # Ice breakers once (and again whenever the list in settings changes)
            qs = settings().get("engage", {}).get("ice_breakers") or []
            if _once("ice_breakers", "|".join(qs) or "default"):
                ib = engage.set_ice_breakers(qs or None)
                if not ib.get("ok"):
                    with connect() as db:
                        kv_set(db, "ice_breakers", "")  # retry next hour once permissions arrive
            done.append("followups")
        except Exception as e:
            log.warning("Engagement failed: %s", e)

    # Analytics: collect + learn once a day, weekly report on Sunday from 10:00.
    if any_posted and _once("analytics_date", local.date().isoformat()):
        try:
            from .agents import analytics

            analytics.collect()
            new = analytics.learn()
            if new:
                telegram.send("🧠 New lessons:\n" + "\n".join(f"• {l}" for l in new))
            done.append("analytics")
        except Exception as e:
            log.warning("Analytics failed: %s", e)
    week = local.strftime("%G-W%V")
    if local.weekday() == 6 and local.hour >= 10 and _once("weekly_report", week):
        try:
            from .agents import analytics

            telegram.send(analytics.weekly_report())
            done.append("weekly_report")
        except Exception as e:
            log.warning("Weekly report failed: %s", e)

    # Media store: weekly, drop the files of reels posted over a month ago (the release holds ~1000 assets).
    if local.weekday() == 6 and _once("media_prune", week):
        try:
            from . import media

            n = media.prune()
            if n:
                done.append(f"media_prune:{n}")
        except Exception as e:
            log.warning("Media prune failed: %s", e)

    # Planner: keep the calendar in step, weekly replan + picture on Sunday.
    try:
        from .agents import planner

        planner.sync_statuses()
        if local.weekday() == 6 and local.hour >= 10 and _once("weekly_replan", week):
            planner.replan()
            telegram.send_photos([str(planner.month_image(local.year, local.month))], caption=planner.week_text())
            done.append("replan")
        if local.day >= 25:
            _ensure_calendar()
    except Exception as e:
        log.warning("Planner failed: %s", e)

    # Carousels & stories: post approved ones when they're due.
    try:
        from .production import carousel

        _restore_extras()
        if carousel.post_due():
            done.append("extras")
    except Exception as e:
        log.warning("Extras failed: %s", e)

    # Breaking news the owner approved (Miura's radar): make a same-day reel via the /make queue.
    with connect() as db:
        if kv_get(db, "radar_make_now") == "1" and kv_get(db, "radar_topic"):
            q = json.loads(kv_get(db, "queue", "[]")) + [kv_get(db, "radar_topic")]
            kv_set(db, "queue", json.dumps(q))
            kv_set(db, "radar_make_now", "0")
            done.append("radar")

    # Team: business + growth agents (Senna, Testarossa, Ultima, Carrera, Chiron, Miura, Enzo, Valkyrie).
    try:
        from . import team

        for line in team.tick_all():
            log.info("team: %s", line)
        done.append("team")
        # Sunday team report: money (Senna), goals scorecard (Diablo), budget and subscriptions (Monza).
        if local.weekday() == 6 and local.hour >= 10 and _once("team_weekly_report", local.strftime("%G-W%V")):
            _team_weekly_report()
        # Evening digest for anything new since the morning one (morning digest is sent with the 06:00 message).
        if 18 <= local.hour < 22 and _once("digest_evening", local.date().isoformat()):
            team.send_digest()
    except Exception as e:
        log.warning("Team failed: %s", e)

    # Guides: any guide still without a page.
    try:
        from .publish import guides

        if guides.publish_pending():
            done.append("guides")
    except Exception as e:
        log.warning("Guides failed: %s", e)
    return done


def setup_via_telegram() -> dict:
    """One-time: swap the Explorer token for long-lived ones and DM them to you to save as GitHub secrets."""
    from . import meta

    out = meta.setup_tokens(save=False)
    t = out["tokens"]
    telegram.send(
        "🔐 Meta setup done for " + f"@{out['instagram']} (Page: {out['page']}).\n\n"
        "Save these as GitHub secrets (repo → Settings → Secrets and variables → Actions), "
        "then delete this message:\n\n"
        f"META_PAGE_TOKEN\n{t['META_PAGE_TOKEN']}\n\nMETA_USER_TOKEN\n{t['META_USER_TOKEN']}\n\nIG_USER_ID\n{t['IG_USER_ID']}"
    )
    return {"instagram": out["instagram"], "page": out["page"], "ig_user_id": out["ig_user_id"]}


def orbit_sheet_via_telegram(seed: int = 4242) -> list[str]:
    from .production.images import orbit_sheet

    paths = orbit_sheet(seed)
    telegram.send_photos(paths, caption=f"Orbit reference sheet (seeds {seed}-{seed + 3}). "
                                        "Tell me which one looks right and I'll lock his look.")
    return paths


def status() -> dict:
    with connect() as db:
        q = lambda sql: db.execute(sql).fetchone()[0]  # noqa: E731
        return {
            "competitor_reels": q("SELECT COUNT(*) FROM competitor_posts"),
            "outliers": q("SELECT COUNT(*) FROM competitor_posts WHERE is_outlier=1"),
            "hooks": q("SELECT COUNT(*) FROM hooks"),
            "ideas_waiting": q("SELECT COUNT(*) FROM content_map WHERE status='idea'"),
            "reels_by_status": {r[0]: r[1] for r in db.execute("SELECT status, COUNT(*) FROM reels GROUP BY status")},
            "lessons": q("SELECT COUNT(*) FROM lessons"),
        }


def show_reel(reel_id: int) -> dict:
    with connect() as db:
        r = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        if not r:
            raise ValueError(f"Reel {reel_id} not found")
        out = dict(r)
        for k in ("plan_json", "script_json", "factcheck_json", "production_json", "insights_json"):
            if out.get(k):
                out[k] = json.loads(out[k])
        return out
