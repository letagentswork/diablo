"""Daily catch-up: GitHub sometimes starts the 06:01 IST daily cron late, or drops it.

`python -m diablo.catchup check` (hourly.yml): after 07:00 IST, if today's daily reels were not made and no daily
run is waiting/running/finished well today, start daily.yml once (kv `daily_catchup:<date>` caps it to one a day).
`python -m diablo.catchup guard` (daily.yml): writes `skip=true` to $GITHUB_OUTPUT when today's reels are already
done or an earlier daily run today succeeded or is still going, so a late cron after a catch-up makes no second set.

Done marker: kv `daily_done:<YYYY-MM-DD IST>` (set by the Python daily job on success). Until it is set, the run
list alone decides. Any doubt (gh error) means: don't start anything, don't skip anything.
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime, timedelta, timezone

from . import db

IST = timezone(timedelta(hours=5, minutes=30))
FIRST_HOUR = 7    # IST: the cron is 06:01, give GitHub an hour before catching up
LAST_HOUR = 21    # IST: too late for today's reels after this
WORKFLOW = "daily.yml"
BUSY = {"queued", "in_progress", "waiting", "requested", "pending"}


def done_key(day: str) -> str:
    return f"daily_done:{day}"


def catchup_key(day: str) -> str:
    return f"daily_catchup:{day}"


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _gh(args: list[str]) -> str:
    """Run gh; raises on error. Token comes from GH_TOKEN/GITHUB_TOKEN in the environment (never printed)."""
    r = subprocess.run(["gh", *args], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"gh {args[0]} {args[1] if len(args) > 1 else ''} failed ({r.returncode})")
    return r.stdout


def runs_today(day: str, gh=_gh) -> list[dict]:
    """Daily runs created on this IST day: [{id, status, conclusion}]."""
    out = gh(["run", "list", "--workflow", WORKFLOW, "--limit", "20",
              "--json", "databaseId,status,conclusion,createdAt"])
    runs = []
    for r in json.loads(out or "[]"):
        created = datetime.fromisoformat(str(r.get("createdAt", "")).replace("Z", "+00:00"))
        if created.astimezone(IST).date().isoformat() == day:
            runs.append({"id": int(r.get("databaseId") or 0), "status": r.get("status") or "",
                         "conclusion": r.get("conclusion") or ""})
    return runs


def _good_or_busy(r: dict) -> bool:
    return r["status"] in BUSY or (r["status"] == "completed" and r["conclusion"] == "success")


def check(now: datetime | None = None, gh=_gh) -> str:
    """hourly.yml: start daily.yml if today's was missed. Returns what it decided (for the log and tests)."""
    t = (now or _now()).astimezone(IST)
    day = t.date().isoformat()
    if not FIRST_HOUR <= t.hour < LAST_HOUR:
        return "not in the catch-up window"
    with db.connect() as conn:
        if db.kv_get(conn, done_key(day)):
            return "today's reels are done"
        if db.kv_get(conn, catchup_key(day)):
            return "already caught up once today"
    try:
        runs = runs_today(day, gh)
    except Exception as e:
        return f"couldn't list daily runs ({type(e).__name__}); not starting one"
    if any(_good_or_busy(r) for r in runs):
        return "a daily run today is going or went fine"
    try:
        gh(["workflow", "run", WORKFLOW, "--ref", "main"])
    except Exception as e:
        return f"couldn't start daily ({type(e).__name__})"
    with db.connect() as conn:
        db.kv_set(conn, catchup_key(day), t.isoformat(timespec="minutes"))
    return "started the missed daily run"


def guard(now: datetime | None = None, gh=_gh, run_id: int | None = None) -> bool:
    """daily.yml: True = skip making reels (today's are done, or an earlier daily run today succeeded/is going)."""
    t = (now or _now()).astimezone(IST)
    day = t.date().isoformat()
    with db.connect() as conn:
        if db.kv_get(conn, done_key(day)):
            return True
    me = run_id if run_id is not None else int(os.environ.get("GITHUB_RUN_ID") or 0)
    try:
        runs = runs_today(day, gh)
    except Exception:
        return False  # never block the normal daily run on a gh hiccup
    return any(r["id"] and r["id"] != me and (not me or r["id"] < me) and _good_or_busy(r) for r in runs)


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "check":
        print("daily catch-up:", check())
    elif cmd == "guard":
        skip = guard()
        print("daily guard:", "skip, today's reels are done or underway" if skip else "go")
        out = os.environ.get("GITHUB_OUTPUT")
        if out:
            with open(out, "a", encoding="utf-8") as f:
                f.write(f"skip={'true' if skip else 'false'}\n")
    else:
        print("usage: python -m diablo.catchup check|guard", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
