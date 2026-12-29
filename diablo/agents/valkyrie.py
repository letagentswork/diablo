"""Valkyrie, the project doctor: keeps quotas, tokens and posting green and warns the owner early.

Runs in every 2-hour check. Cheap: a handful of GET requests, no LLM call except a weekly
"outside changes" question. Red/amber checks go out as ONE combined Telegram alert, at most once a
day per check (sooner if a check gets worse, amber -> red).
"""
from __future__ import annotations

import calendar
import importlib
import json
import logging
import os
from datetime import date, datetime, time, timedelta, timezone
from typing import Callable
from zoneinfo import ZoneInfo

import requests

from .. import db
from ..config import env, settings

log = logging.getLogger(__name__)

NAME = "Valkyrie"
ROLE = "Project doctor: watches quotas, tokens and posting, and alerts the owner early."

GH_API = "https://api.github.com"
IST = ZoneInfo("Asia/Kolkata")
ICON = {"green": "✅", "setup": "🔧", "amber": "⚠️", "red": "🔴"}
RANK = {"green": 0, "setup": 0, "amber": 1, "red": 2}
DEFAULT_AGENTS = ["diablo.money.senna", "diablo.money.testarossa", "diablo.money.ultima", "diablo.money.carrera",
                  "diablo.growth.chiron", "diablo.growth.miura", "diablo.agents.enzo"]
DEFAULTS = {"actions_free_minutes": 2000, "replykaro_free_dms": 1000, "gemini_429_amber": 5,
            "ig_publish_amber_pct": 80, "yt_daily_units": 10000, "yt_upload_units": 1600,
            "late_post_hours": 2, "meta_token_amber_days": 10, "outside_every_days": 7}


def opts() -> dict:
    return {**DEFAULTS, "agents": DEFAULT_AGENTS, **(settings().get("valkyrie") or {})}


def _chk(check: str, status: str, detail: str, fix: str = "") -> dict:
    return {"check": check, "status": status, "detail": detail, "fix": fix}


def _pct_status(pct: float) -> str:
    return "red" if pct >= 90 else "amber" if pct >= 70 else "green"


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _month_frac(now: datetime) -> tuple[float, int]:
    """(fraction of the month elapsed, days in month)."""
    days = calendar.monthrange(now.year, now.month)[1]
    elapsed = (now.day - 1) + (now.hour * 3600 + now.minute * 60 + now.second) / 86400
    return max(elapsed / days, 1 / (days * 24)), days


def _project(used: float, now: datetime) -> int:
    frac, _ = _month_frac(now)
    return round(used / frac)


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------- GitHub

def _repo() -> str:
    return os.environ.get("GITHUB_REPOSITORY") or "letagentswork/diablo"


def _gh_get(path: str, params: dict | None = None) -> requests.Response:
    token = env("GITHUB_TOKEN", required=False)
    headers = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    return requests.get(f"{GH_API}/{path.lstrip('/')}", params=params, headers=headers, timeout=30)


def _billing_minutes(now: datetime) -> float | None:
    """Actions minutes this month from the billing usage summary (needs a token with billing read)."""
    owner = _repo().split("/")[0]
    for scope in ("users", "organizations"):
        try:
            r = _gh_get(f"{scope}/{owner}/settings/billing/usage/summary",
                        {"year": now.year, "month": now.month, "product": "Actions"})
        except requests.RequestException:
            return None
        if r.status_code != 200:
            continue
        items = r.json().get("usageItems") or []
        return float(sum(i.get("grossQuantity", i.get("quantity", 0)) or 0 for i in items
                         if str(i.get("product", "")).lower() == "actions" and i.get("unitType") == "minutes"))
    return None


def _runs_minutes(now: datetime) -> float:
    """Estimate: sum of workflow run durations this month, each rounded up to a whole minute."""
    total, page = 0.0, 1
    start = f"{now.year}-{now.month:02d}-01"
    while page <= 10:
        r = _gh_get(f"repos/{_repo()}/actions/runs", {"created": f">={start}", "per_page": 100, "page": page})
        r.raise_for_status()
        runs = r.json().get("workflow_runs") or []
        for run in runs:
            a, b = _parse(run.get("run_started_at") or run.get("created_at")), _parse(run.get("updated_at"))
            if a and b and b > a:
                total += -(-(b - a).total_seconds() // 60)
        if len(runs) < 100:
            break
        page += 1
    return total


def check_actions(now: datetime | None = None) -> dict:
    now = now or _utcnow()
    free = opts()["actions_free_minutes"]
    try:  # public repos get unlimited free minutes on standard runners
        import os

        import requests

        repo, tok = os.environ.get("GITHUB_REPOSITORY"), os.environ.get("GITHUB_TOKEN")
        if repo and tok:
            r = requests.get(f"https://api.github.com/repos/{repo}", timeout=20,
                             headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
            if r.ok and r.json().get("private") is False:
                return _chk("GitHub Actions minutes", "green", "public repo: unlimited free minutes", "")
    except Exception:  # noqa: BLE001
        pass
    try:
        used, how = _billing_minutes(now), "billing API"
        if used is None:
            used, how = _runs_minutes(now), "estimated from workflow runs"
    except Exception as e:  # noqa: BLE001
        return _chk("GitHub Actions minutes", "amber", f"could not read usage: {str(e)[:120]}",
                    "Check GITHUB_TOKEN has actions:read on the repo.")
    proj = _project(used, now)
    pct = used / free * 100
    status = _pct_status(pct)
    if status == "green" and proj >= free:
        status = "amber"
    return _chk("GitHub Actions minutes", status,
                f"{used:.0f}/{free} min ({pct:.0f}%), month-end ~{proj} ({how})",
                "" if status == "green" else "Run the 2-hour check less often (e.g. every 3-4 h), cache npm/pip, "
                "skip renders on quiet slots, or make the repo public (public repos have free unlimited minutes).")


# ---------------------------------------------------------------- Gemini

def _llm_key(day: date | None = None) -> str:
    return f"llm_calls_{(day or datetime.now(IST).date()).isoformat()}"


def note_llm_call(model: str, ok: bool, rate_limited: bool = False) -> None:
    """Count one LLM call for today (IST). Never raises: called from llm.py on every request."""
    try:
        with db.connect() as conn:
            key = _llm_key()
            c = json.loads(db.kv_get(conn, key, "{}") or "{}")
            c["calls"] = c.get("calls", 0) + 1
            c["ok" if ok else "fail"] = c.get("ok" if ok else "fail", 0) + 1
            if rate_limited:
                c["rate_limited"] = c.get("rate_limited", 0) + 1
            m = c.setdefault("models", {})
            m[model] = m.get(model, 0) + 1
            db.kv_set(conn, key, json.dumps(c))
    except Exception as e:  # noqa: BLE001
        log.debug("note_llm_call failed: %s", e)


def llm_counts(day: date | None = None) -> dict:
    with db.connect() as conn:
        return json.loads(db.kv_get(conn, _llm_key(day), "{}") or "{}")


def check_gemini() -> dict:
    c = llm_counts()
    rl, calls, fail = c.get("rate_limited", 0), c.get("calls", 0), c.get("fail", 0)
    status = "amber" if rl > opts()["gemini_429_amber"] else "green"
    return _chk("Gemini free quota", status, f"today {calls} calls, {fail} failed, {rl} rate-limited (429)",
                "" if status == "green" else "Spread LLM work over the day, use tier='fast' (Flash-Lite) for cheap "
                "steps, or add a second free model in settings models.")


# ---------------------------------------------------------------- ReplyKaro

def set_manual(key: str, value) -> str:
    """Owner override, e.g. set_manual('replykaro_dms_used', 870) from the /dms Telegram command."""
    month = _utcnow().strftime("%Y-%m")
    with db.connect() as conn:
        db.kv_set(conn, key, json.dumps({"value": value, "month": month, "at": db.now()}))
    return f"Saved {key} = {value} for {month}."


def _manual(conn, key: str, month: str):
    raw = db.kv_get(conn, key)
    if not raw:
        return None
    try:
        v = json.loads(raw)
    except ValueError:
        return None
    return v.get("value") if isinstance(v, dict) and v.get("month") == month else None


def check_replykaro(now: datetime | None = None) -> dict:
    now = now or _utcnow()
    free = opts()["replykaro_free_dms"]
    start = f"{now.year}-{now.month:02d}-01"
    with db.connect() as conn:
        manual = _manual(conn, "replykaro_dms_used", now.strftime("%Y-%m"))
        rows = conn.execute("SELECT insights_json FROM reels WHERE posted_at >= ? AND insights_json IS NOT NULL",
                            (start,)).fetchall()
    proxy = 0
    for r in rows:
        try:
            proxy += int((json.loads(r[0]) or {}).get("comments") or 0)
        except (ValueError, TypeError, AttributeError):
            pass
    used, how = (float(manual), "owner /dms") if manual is not None else (float(proxy), "comments proxy")
    proj = _project(used, now)
    pct = used / free * 100
    status = _pct_status(pct)
    if status == "green" and proj >= free:  # on pace to run out before month end
        status = "amber"
    return _chk("ReplyKaro DMs", status, f"~{used:.0f}/{free} DMs ({pct:.0f}%, {how}), month-end ~{proj}",
                "" if status == "green" else "Options: use one keyword per reel only, reply 'link in bio' to repeat "
                "commenters, move the freebie link to the bio/Stories, or pause auto-DM on old reels. "
                "Update the count with /dms <number> from ReplyKaro's dashboard.")


# ---------------------------------------------------------------- tokens

def check_meta_token(now: datetime | None = None) -> dict:
    from .. import meta

    now = now or _utcnow()
    app_id, secret = env("META_APP_ID", required=False), env("META_APP_SECRET", required=False)
    token = env("META_PAGE_TOKEN", required=False) or env("META_USER_TOKEN", required=False)
    if not (app_id and secret and token):
        return _chk("Meta token", "amber", "waiting for META_APP_ID / META_APP_SECRET / page token",
                    "Add the secrets in GitHub -> Settings -> Secrets -> Actions.")
    try:
        d = meta.get("debug_token", {"input_token": token}, token=f"{app_id}|{secret}").get("data", {})
    except Exception as e:  # noqa: BLE001
        return _chk("Meta token", "amber", f"debug_token failed: {str(e)[:120]}", "Retry later; check META_APP_SECRET.")
    fix = "Run python -m diablo setup-meta with a fresh Graph Explorer token and update META_PAGE_TOKEN."
    if not d.get("is_valid"):
        return _chk("Meta token", "red", "token is invalid: " + str((d.get("error") or {}).get("message", ""))[:100], fix)
    exp = int(d.get("expires_at") or 0)
    if not exp:
        return _chk("Meta token", "green", "valid, never expires")
    left = (datetime.fromtimestamp(exp, timezone.utc) - now).total_seconds() / 86400
    st = "amber" if left < opts()["meta_token_amber_days"] else "green"
    return _chk("Meta token", st, f"valid, expires in {left:.0f} days", fix if st != "green" else "")


def check_youtube_token() -> dict:
    try:
        from ..publish import youtube

        youtube.access_token()
        return _chk("YouTube token", "green", "refresh works")
    except Exception as e:  # noqa: BLE001
        return _chk("YouTube token", "red", f"refresh failed: {str(e)[:120]}",
                    "re-run python youtube_auth.py and update YT_REFRESH_TOKEN")


# ---------------------------------------------------------------- posting

def _reel_due(conn, r) -> datetime | None:
    try:
        slot = conn.execute("SELECT * FROM calendar WHERE reel_id=? AND format='reel' ORDER BY id LIMIT 1",
                            (r["id"],)).fetchone()
    except Exception:  # noqa: BLE001 - calendar not created yet
        slot = None
    if slot:
        from . import planner

        return planner.slot_due_utc(dict(slot))
    approved = _parse(r["updated_at"])
    if not approved:
        return None
    h, m = map(int, str(settings().get("schedule", {}).get("post", "19:00")).split(":"))
    local = approved.astimezone(IST)
    return max(approved, datetime.combine(local.date(), time(h, m), IST).astimezone(timezone.utc))


def check_posting(now: datetime | None = None) -> list[dict]:
    now = now or _utcnow()
    late_h = opts()["late_post_hours"]
    late, failed, stuck = [], [], []
    with db.connect() as conn:
        for r in conn.execute("SELECT id, updated_at FROM reels WHERE status='approved' AND posted_at IS NULL"):
            due = _reel_due(conn, r)
            if due and now - due > timedelta(hours=late_h):
                late.append(f"#{r['id']}")
        try:
            week = (now - timedelta(days=7)).isoformat()
            for x in conn.execute("SELECT id, kind, status, due_at, updated_at FROM extras "
                                  "WHERE status IN ('failed','approved')"):
                if x["status"] == "failed" and (x["updated_at"] or "") >= week:
                    failed.append(f"{x['kind']} #{x['id']}")
                due = _parse(x["due_at"])
                if x["status"] == "approved" and due and now - due > timedelta(hours=late_h):
                    stuck.append(f"{x['kind']} #{x['id']}")
        except Exception:  # noqa: BLE001 - extras table not created yet
            pass
    turn = 0
    if late:
        from . import pick

        if pick.on_pace(now):  # one reel a day goes out; the rest of a pile is waiting its turn, not stuck
            turn, late = len(late), []
    out = [_chk("Reel posting", "red" if late else "green",
                f"approved but not posted {late_h}h after slot: {', '.join(late)}" if late else
                f"on time, {turn} more waiting their turn" if turn else "on time",
                "Check the last hourly run log in GitHub Actions; re-run it or post with python -m diablo post." if late else "")]
    if failed or stuck:
        out.append(_chk("Extras posting", "red" if stuck else "amber",
                        "; ".join(filter(None, [f"failed: {', '.join(failed)}" if failed else "",
                                                f"late: {', '.join(stuck)}" if stuck else ""])),
                        "Open the run log; re-make the carousel/story or reject it in Telegram."))
    else:
        out.append(_chk("Extras posting", "green", "no failed or late extras"))
    return out


# ---------------------------------------------------------------- platform quotas

def check_ig_quota() -> dict:
    from .. import meta

    ig = env("IG_USER_ID", required=False)
    if not ig:
        return _chk("Instagram publish limit", "amber", "waiting for IG_USER_ID", "Add IG_USER_ID secret.")
    try:
        d = (meta.get(f"{ig}/content_publishing_limit", {"fields": "quota_usage,config"}).get("data") or [{}])[0]
    except Exception as e:  # noqa: BLE001
        return _chk("Instagram publish limit", "amber", f"could not read: {str(e)[:120]}", "Retry later.")
    used = int(d.get("quota_usage") or 0)
    total = int((d.get("config") or {}).get("quota_total") or 50)
    st = "amber" if used * 100 > total * opts()["ig_publish_amber_pct"] else "green"
    return _chk("Instagram publish limit", st, f"{used}/{total} posts in the last 24 h",
                "Hold extra stories/carousels until tomorrow." if st != "green" else "")


def check_yt_quota(now: datetime | None = None) -> dict:
    now = now or _utcnow()
    o = opts()
    # YouTube quota resets at midnight Pacific time.
    pt = ZoneInfo("America/Los_Angeles")
    start = datetime.combine(now.astimezone(pt).date(), time(0), pt).astimezone(timezone.utc).isoformat()
    with db.connect() as conn:
        n = conn.execute("SELECT COUNT(*) FROM reels WHERE yt_video_id IS NOT NULL AND posted_at >= ?",
                         (start,)).fetchone()[0]
    units = n * o["yt_upload_units"]
    pct = units / o["yt_daily_units"] * 100
    st = _pct_status(pct)
    return _chk("YouTube upload quota", st, f"{n} uploads today ~{units}/{o['yt_daily_units']} units ({pct:.0f}%)",
                "Keep to <=5 uploads a day; extra uploads wait until midnight Pacific." if st != "green" else "")


# ---------------------------------------------------------------- other agents

def check_agents() -> list[dict]:
    out = []
    for path in opts()["agents"]:
        try:
            mod = importlib.import_module(path)
        except ImportError:
            continue
        fn: Callable | None = getattr(mod, "health", None)
        if not callable(fn):
            continue
        name = getattr(mod, "NAME", path.rsplit(".", 1)[-1].title())
        try:
            for h in fn() or []:
                st = h.get("status") if h.get("status") in RANK else "amber"
                if st == "amber":
                    st = "setup"  # an account the owner hasn't connected yet: listed, not alerted
                out.append(_chk(f"{name}: {h.get('check', '?')}", st, str(h.get("detail", "")), str(h.get("fix", ""))))
        except Exception as e:  # noqa: BLE001
            out.append(_chk(f"{name}: health", "amber", f"health() failed: {str(e)[:120]}", "See the run log."))
    return out


# ---------------------------------------------------------------- outside changes (weekly)

OUTSIDE_PROMPT = """Search for changes in the LAST 30 DAYS (today is {today}) to any of:
Instagram Graph API (publishing, insights, comments, rate limits), YouTube Data API (upload quota, Shorts),
Gemini API free tier limits, GitHub Actions free minutes for private repos, ReplyKaro free plan (Instagram DM tool),
Threads API, Bluesky API.
We are a $0 bot that posts Reels via the Instagram Graph API, uploads YouTube Shorts, uses the Gemini free tier,
runs on GitHub Actions (private repo, 2000 free minutes), and uses ReplyKaro free (1000 DMs/month).
Reply with a JSON array only. One item per CONCRETE, dated change that affects us:
[{{"area": "...", "change": "...", "date": "YYYY-MM-DD", "fix": "what we should do", "source": "url"}}]
If nothing concrete changed, reply []."""


def check_outside(now: datetime | None = None) -> list[dict]:
    """Once every 7 days ask Gemini (grounded) about outside changes; re-report the stored result between runs."""
    now = now or _utcnow()
    every = timedelta(days=opts()["outside_every_days"])
    try:
        with db.connect() as conn:
            last = _parse(db.kv_get(conn, "valkyrie_outside_at"))
            stored = json.loads(db.kv_get(conn, "valkyrie_outside", "[]") or "[]")
        if not last or now - last >= every:
            from .. import llm

            with db.connect() as conn:  # gate first, so a failing call is not retried every 2 hours
                db.kv_set(conn, "valkyrie_outside_at", now.isoformat(timespec="seconds"))
            items = llm.extract_json(llm.grounded(OUTSIDE_PROMPT.format(today=now.date().isoformat()), max_tokens=1500))
            stored = [i for i in (items if isinstance(items, list) else []) if isinstance(i, dict) and i.get("change")][:5]
            with db.connect() as conn:
                db.kv_set(conn, "valkyrie_outside", json.dumps(stored))
        return [_chk(f"Outside: {i.get('area', '?')}", "amber",
                     f"{i.get('change', '')} ({i.get('date', '?')}) {i.get('source', '')}".strip()[:300],
                     str(i.get("fix") or "Review and adapt."))
                for i in stored]
    except Exception as e:  # noqa: BLE001 - never break the check
        log.warning("Valkyrie outside-changes check failed: %s", e)
        return []


# ---------------------------------------------------------------- public API

def run_checks(now: datetime | None = None) -> list[dict]:
    now = now or _utcnow()
    steps: list[Callable[[], dict | list[dict]]] = [
        lambda: check_actions(now), check_gemini, lambda: check_replykaro(now), lambda: check_meta_token(now),
        check_youtube_token, lambda: check_posting(now), check_ig_quota, lambda: check_yt_quota(now),
        check_agents, lambda: check_outside(now)]
    out: list[dict] = []
    for step in steps:
        try:
            r = step()
        except Exception as e:  # noqa: BLE001 - one broken check must not hide the others
            r = _chk(getattr(step, "__name__", "check"), "amber", f"check crashed: {str(e)[:120]}", "See the run log.")
        out.extend(r if isinstance(r, list) else [r])
    return out


def _load(conn, key: str, default):
    try:
        return json.loads(db.kv_get(conn, key) or "null") or default
    except ValueError:
        return default


def tick(now: datetime | None = None) -> list[str]:
    """Run checks, store them, and send one combined Telegram alert for new/worse problems."""
    now = now or _utcnow()
    checks = run_checks(now)
    with db.connect() as conn:
        alerted = _load(conn, "valkyrie_alerted", {})
        db.kv_set(conn, "valkyrie_last", json.dumps({"at": now.isoformat(timespec="seconds"), "checks": checks}))
    send = []
    for c in checks:
        if c["status"] in ("green", "setup"):
            alerted.pop(c["check"], None)
            continue
        prev = alerted.get(c["check"]) or {}
        when = _parse(prev.get("at"))
        if not when or now - when >= timedelta(hours=24) or RANK[c["status"]] > RANK.get(prev.get("status"), 0):
            send.append(c)
            alerted[c["check"]] = {"at": now.isoformat(timespec="seconds"), "status": c["status"]}
    lines = [f"{ICON[c['status']]} {c['check']}: {c['detail']}" for c in checks if c["status"] in ("amber", "red")]
    if send:
        send.sort(key=lambda c: -RANK[c["status"]])
        try:
            from .. import telegram

            telegram.send(alert_text(send))
        except Exception as e:  # noqa: BLE001
            log.warning("Valkyrie alert not sent: %s", e)
            for c in send:  # retry next tick
                alerted.pop(c["check"], None)
        new_red = [c for c in send if c["status"] == "red"]
        if new_red:  # free loud "phone call" (ntfy), capped per day inside alarm.ring
            try:
                from .. import alarm

                alarm.ring(f"Diablo: {len(new_red)} red alert{'s' if len(new_red) != 1 else ''}",
                           "\n".join(f"{c['check']}: {c['detail']}" for c in new_red)[:900] + "\nOpen Telegram for the fix.")
            except Exception as e:  # noqa: BLE001
                log.warning("Alarm failed: %s", e)
    with db.connect() as conn:
        db.kv_set(conn, "valkyrie_alerted", json.dumps(alerted))
    return lines


def _block(c: dict) -> str:
    """One problem per block: icon + bold check name, detail, Fix line."""
    from ..fmt import b, codeify, esc

    out = f"{esc(ICON.get(c['status'], '•'))} {b(c['check'])}\n{codeify(c['detail'])}"
    return out + (f"\nFix: {codeify(c['fix'])}" if c.get("fix") else "")


def alert_text(checks: list[dict]) -> str:
    from ..fmt import Html

    n = len(checks)
    head = f"<b>🩺 Valkyrie · {n} problem{'s' if n != 1 else ''}</b>"
    return Html("\n\n".join([head, *(_block(c) for c in checks)]))


def last_checks(max_age_h: float = 3) -> list[dict]:
    """Stored results of the last tick, or a fresh run if they are older than `max_age_h`."""
    with db.connect() as conn:
        last = _load(conn, "valkyrie_last", {})
    at = _parse(last.get("at"))
    if at and _utcnow() - at < timedelta(hours=max_age_h):
        return last.get("checks") or []
    return run_checks()


def morning() -> str:
    checks = last_checks()
    bad = [c for c in checks if c["status"] in ("amber", "red")]
    setup = sum(c["status"] == "setup" for c in checks)
    tail = f" · {setup} account{'s' if setup != 1 else ''} to connect" if setup else ""
    if not bad:
        return "Valkyrie: All green ✅" + tail
    n_r = sum(c["status"] == "red" for c in bad)
    n_a = len(bad) - n_r
    parts = [p for p in (f"{n_r} urgent" if n_r else "", f"{n_a} to watch" if n_a else "") if p]
    worst = sorted(bad, key=lambda c: -RANK[c["status"]])[:3]
    return f"Valkyrie: {', '.join(parts)} — " + ", ".join(c["check"] for c in worst) + tail


def sheet_tab() -> tuple[str, list[str], list[list]]:
    with db.connect() as conn:
        last = _load(conn, "valkyrie_last", {})
    rows = [[c["check"], c["status"], c["detail"], c["fix"], last.get("at", "")] for c in last.get("checks") or []]
    return "Health", ["Check", "Status", "Detail", "Fix", "Checked at"], rows


def command(cmd: str, arg: str = "") -> str:
    """Owner Telegram commands: /dms <number>, /health."""
    cmd = cmd.lstrip("/").lower()
    if cmd == "dms":
        try:
            n = int(str(arg).strip().replace(",", ""))
        except ValueError:
            return "Usage: /dms 870 (DMs used this month, from ReplyKaro's dashboard)"
        return set_manual("replykaro_dms_used", n) + "\n" + check_replykaro()["detail"]
    if cmd == "health":
        from ..fmt import Html, esc, fold

        checks = last_checks(max_age_h=0.25)
        bad = sorted((c for c in checks if c["status"] in ("amber", "red")), key=lambda c: -RANK[c["status"]])
        setup = [c for c in checks if c["status"] == "setup"]
        good = [c for c in checks if c["status"] == "green"]
        parts = ["<b>🩺 Health check</b>",
                 f"✅ <b>{len(good)}</b> fine · ⚠️ <b>{len(bad)}</b> problem{'s' if len(bad) != 1 else ''}"
                 + (f" · 🔧 <b>{len(setup)}</b> to connect" if setup else "")]
        parts += [_block(c) for c in bad]
        if setup:
            parts.append(fold("🔧 To connect", [Html(f"{esc(c['check'])}: {esc(c['detail'])}") for c in setup]))
        if good:
            parts.append(fold("✅ Fine", [Html(f"{esc(c['check'])}: {esc(c['detail'])}") for c in good]))
        return Html("\n\n".join(p for p in parts if p))
    return "Valkyrie commands: /dms <number>, /health"


# ---------------------------------------------------------------- team bus

def _stored_checks() -> tuple[str, list[dict]]:
    """Checks from the last tick (no network calls from the bus)."""
    with db.connect() as conn:
        last = _load(conn, "valkyrie_last", {})
    return last.get("at", ""), last.get("checks") or []


def on_message(msg: dict) -> dict | None:
    """Team asks: 'health' -> summary of the latest checks; 'budget' / 'usage' -> GitHub minutes + Gemini calls today."""
    if msg.get("kind") not in ("request", "handoff"):
        return None
    subj = (msg.get("subject") or "").lower()
    at, checks = _stored_checks()
    if any(w in subj for w in ("budget", "usage", "minutes", "quota")):
        c = llm_counts()
        gh = next((x for x in checks if x["check"] == "GitHub Actions minutes"), None)
        return {"text": f"GitHub Actions: {gh['detail'] if gh else 'not checked yet'} · Gemini today: {c.get('calls', 0)} "
                        f"calls, {c.get('rate_limited', 0)} rate-limited", "llm": c, "actions": gh, "checked_at": at}
    if "health" in subj or "status" in subj:
        bad = [x for x in checks if x["status"] in ("amber", "red")]
        text = ("all green" if checks and not bad else "not checked yet" if not checks else
                "; ".join(f"{x['status']} {x['check']}: {x['detail'][:80]}" for x in bad[:5]))
        return {"text": f"Health ({at[:16] or 'never'}): {text}", "problems": bad, "checked_at": at}
    return {"text": "Valkyrie can answer: 'health', 'budget' / 'usage'."}
