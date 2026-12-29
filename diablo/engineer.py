"""Diablo's engineer: finds what's broken or could work better, fixes the code himself, and ships it.

Where jobs come from (queue()):
- audit() once a day: agent code bugs, agents failing or too slow, failed GitHub runs, free brains down;
- the owner in chat ("fix X", "make Diablo do Y") -> /fix;
- approved "build" proposals and agent code bugs from the watchdog.

How a job is done (one at a time): dispatch() starts the fix.yml workflow. That run asks a coding agent
(Claude Code when the CLAUDE_CODE_OAUTH_TOKEN secret exists, else Gemini CLI on the free key) to make the
change, runs the whole test suite, pushes a fix/<id> branch and calls finish():
- tests fail or nothing changed -> job failed (retried once); the owner only hears if it fails twice;
- safe change (plain agent/code/test files, small) -> merged at once, owner told afterwards;
- risky change (posting, money, approvals, Telegram/relay security, workflows, new packages, big diffs)
  -> Approve/Reject buttons on Telegram; merged only on Approve.
Something new is first looked up (diablo/exists.py): when Diablo already has it, the job is not started (status
"exists"); the owner hears what already does it, with a "Build it anyway" button.
Workflow files can't be changed by the Actions token, so those (and secrets, accounts, payments) are the only
things that still need the owner at Claude Code.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone

import requests

from . import db, fmt, telegram
from .money import ledger

log = logging.getLogger("diablo.engineer")
KV = "eng_jobs"
ACTION = "engineer.merge"
API = "https://api.github.com/repos/{repo}"

RISKY_PATHS = (".github/", "diablo/money/", "diablo/publish/", "diablo/growth/platforms/", "diablo/telegram.py",
               "diablo/relay.py", "diablo/worker/", "diablo/security.py", "diablo/engineer.py", "requirements",
               "config/settings.yaml", "data/", ".gitattributes")
MAX_SAFE_LINES = 250

CODER_PROMPT = """You are the engineer of Diablo, an AI-agent company system (Python, runs on GitHub Actions, $0 budget).
Read CLAUDE.md first: it explains the system and the house rules. Then do this job:

JOB #{id}: {what}
{detail}
{related}
Rules:
- Make the smallest change that really fixes it (the ponytail skill: reuse what exists before writing new code);
  keep the code style. Add or update a test in tests/.
- To find code, `graphify query "<question>"` (graphify-out/graph.json, built for this run) beats grepping.
- Run `python -m pytest -q` and make sure everything passes (test_sfx_kit / test_stuck_agent_is_stopped may need
  Linux packages; they pass on this runner).
- Never edit .github/workflows, data/, secrets or anything that spends money or posts publicly without the owner's
  approval flow (ledger.queue_approval). Never add paid services. Never print secrets.
- Don't add new pip packages unless there is no other way (say so in your summary).
- When done, write fix_summary.txt (in the repo root; it is not committed) in plain English:
  line 1 "Before: <what happened before, as the owner saw it>", line 2 "After: <what happens now>",
  then 1-2 lines on what you changed and why.{already}"""

ALREADY = """
- If Diablo ALREADY does everything this job asks, change no code: write only this line in fix_summary.txt:
  "ALREADY EXISTS: <what does it and how the owner uses it, one plain sentence>"."""


COMPANY_PROMPT = """You are the engineer for {company}, one of the owner's companies run by his AI team (budget $0).
You are working in that company's own repository. Read its README / CLAUDE.md / AGENTS.md first if they exist.

JOB #{id}: {what}
{detail}

Rules:
- Make the smallest change that really does the job; follow the repo's existing style and stack.
- If the repo has tests or a build (package.json scripts "test"/"build", pytest), run them and keep them passing.
- Never touch secrets, .env files, payment or billing code, CI workflows, or anything that deletes user data.
  Never add paid services. Never print secrets.
- The owner reviews a pull request before anything goes live, so keep the change focused and easy to read.
- When done, write fix_summary.txt (in the repo root; it is not committed) in plain English:
  line 1 "Before: <what happened before, as the owner saw it>", line 2 "After: <what happens now>",
  then 1-2 lines on what you changed and why."""


def _now() -> datetime:
    return datetime.now(timezone.utc)


def jobs() -> list[dict]:
    """One kv row per job (eng_job:<id>), so two runs saving at once merge instead of overwriting each other."""
    with db.connect() as conn:
        legacy = json.loads(db.kv_get(conn, KV) or "[]")
        if legacy:  # old single-row list: split it once
            for j in legacy:
                db.kv_set(conn, f"eng_job:{j['id']:06d}", json.dumps(j))
            db.kv_set(conn, KV, "")
        rows = conn.execute("SELECT value FROM kv WHERE key LIKE 'eng_job:%' ORDER BY key").fetchall()
    return [json.loads(r[0]) for r in rows if r[0]]


def _save(items: list[dict]) -> None:
    with db.connect() as conn:
        for j in items:
            db.kv_set(conn, f"eng_job:{j['id']:06d}", json.dumps(j))


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", text.lower()).strip()[:120]


_STOP = set("a an the to of for in on and or with by via from into our its it is be that this as at using use add build "
             "make create implement set up new agent workflow script".split())


def _words(text: str) -> set[str]:
    return {w for w in re.sub(r"[^a-z0-9]+", " ", text.lower()).split() if w not in _STOP and len(w) > 2}


def same_work(a: str, b: str) -> bool:
    """The same job in other words (the brains rephrase what they hand over): most key words shared."""
    def overlap(x: str, y: str) -> float:
        wx, wy = _words(x), _words(y)
        return len(wx & wy) / min(len(wx), len(wy)) if wx and wy else 0.0

    head = lambda t: " ".join(t.split()[:14])  # noqa: E731 - what the job is, before the details
    return overlap(head(a), head(b)) >= 0.4 or overlap(a[:300], b[:300]) >= 0.6


def get(job_id: int) -> dict | None:
    return next((j for j in jobs() if j["id"] == job_id), None)


def _update(job_id: int, **kw) -> dict | None:
    j = get(job_id)
    if j:
        j.update(kw)
        _save([j])
    return j


def queue(what: str, source: str = "diablo", detail: str = "", start: bool = True, repo: str = "") -> dict:
    """Add a job (deduplicated against open and recently finished ones). Starts it at once when nothing runs."""
    from . import exists

    items = jobs()
    key = _norm(what)
    recent = _now() - timedelta(days=3)
    new = not repo and exists.feature(what, source)
    for j in items:
        if j["status"] == "exists" and not new:  # "we have that" never swallows a report that it's broken
            continue
        if (j.get("repo") or "") == repo and (_norm(j["what"]) == key or same_work(j["what"], what)) and (
                j["status"] in ("queued", "working", "review") or datetime.fromisoformat(j["at"]) > recent):
            if j["status"] == "exists" and source in exists.OWNER_SOURCES:
                _tell_exists(j)
            return j
    # seconds since 1 Dec 2026: runs saving at the same time can't hand out the same number
    job = {"id": max(int(_now().timestamp()) - 1796083200, max([j["id"] for j in items] or [0]) + 1), "what": what[:500], "detail": detail[:2000],
           "source": source, "status": "queued", "tries": 0, "at": _now().isoformat(timespec="seconds"),
           **({"repo": repo} if repo else {})}
    have = exists.check(what, detail) if new else ""
    if have:
        job.update(status="exists", reason=have)
    _save([job])
    if have and source in exists.OWNER_SOURCES:
        _tell_exists(job)
    if start and not have:
        dispatch()
    return job


def _tell_exists(j: dict) -> None:
    telegram.send(fmt.Html(f"🛠 <b>You already have this:</b> {fmt.esc(j.get('reason', ''))}\n<i>{fmt.esc(j['what'][:140])}</i>"),
                  buttons=[[("🔨 Build it anyway", f"dg:build:{j['id']}")]])


def build_anyway(job_id: int) -> str:
    """His tap on "Build it anyway": the same job, no more questions."""
    j = get(job_id)
    if not j or j["status"] != "exists":
        return f"🛠 Job #{job_id} is already {j['status'] if j else 'gone'}."
    _update(job_id, status="queued", forced=True, at=_now().isoformat(timespec="seconds"))
    dispatch()
    return f"🛠 OK, job #{job_id} is with my engineer."


def cancel(job_id: int) -> bool:
    j = get(job_id)
    if not j or j["status"] in ("merged", "cancelled"):
        return False
    _update(job_id, status="cancelled")
    return True


def _gh(method: str, path: str, repo: str = "", **kw):
    """GitHub API on Diablo's own repo, or (repo=owner/name) on a company's repo with COMPANY_GH_TOKEN."""
    if repo:
        tok = os.environ.get("COMPANY_GH_TOKEN")
    else:
        tok, repo = os.environ.get("GITHUB_TOKEN"), os.environ.get("GITHUB_REPOSITORY")
    if not (tok and repo):
        raise RuntimeError("not running on GitHub")
    return requests.request(method, API.format(repo=repo) + path, timeout=30,
                            headers={"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"}, **kw)


def tidy() -> list[int]:
    """Cancel open jobs that repeat an older one, or that are about brains no longer in the pool."""
    from . import llm

    pool, cancelled, kept = set(llm.pool()), [], []
    for j in sorted(jobs(), key=lambda x: x["id"]):
        if j["status"] not in ("queued", "working", "review"):
            continue
        brains = re.findall(r"((?:gemini|github):[\w./-]+)", j["what"]) if j["what"].startswith("These free AI brains") else []
        if (brains and not pool & {b.rstrip(",.") for b in brains}) or any(same_work(k["what"], j["what"]) for k in kept):
            _update(j["id"], status="cancelled")
            cancelled.append(j["id"])
        else:
            kept.append(j)
    return cancelled


def dispatch() -> bool:
    """Start fix.yml for the next queued job, if none is being worked on. True when one was started."""
    tidy()
    items = jobs()
    stale = _now() - timedelta(hours=1)
    for j in items:  # a fix run that died never reported back: try that job again
        if j["status"] == "working" and datetime.fromisoformat(j.get("started", j["at"])) <= stale:
            j["status"] = "queued" if j["tries"] < 2 else "failed"
            _save([j])
    if any(j["status"] == "working" for j in items):
        return False
    nxt = next((j for j in items if j["status"] == "queued"), None)
    if not nxt:
        return False
    try:
        r = _gh("POST", "/actions/workflows/fix.yml/dispatches", json={"ref": "main", "inputs": {"job": str(nxt["id"])}})
    except Exception as e:  # noqa: BLE001
        log.info("Engineer can't start a fix here: %s", e)
        return False
    if r.status_code != 204:
        log.warning("Engineer dispatch failed: %s %s", r.status_code, r.text[:200])
        return False
    _update(nxt["id"], status="working", started=_now().isoformat(timespec="seconds"), tries=nxt["tries"] + 1)
    return True


def claude_cap() -> int:
    from .config import settings

    return int((settings().get("engineer", {}) or {}).get("claude_runs_per_day", 3))


def coder_for(job_id: int) -> str:
    """'free' (FreeLLMAPI's free models, else Gemini CLI) or 'claude' (the owner's subscription).
    First try is always free; a retry may use Claude while today's Claude runs are under the cap."""
    j = get(job_id) or {}
    day = _now().date().isoformat()
    with db.connect() as conn:
        used = int(db.kv_get(conn, f"claude_runs:{day}") or 0)
        if j.get("tries", 0) >= 2 and used < claude_cap():
            db.kv_set(conn, f"claude_runs:{day}", str(used + 1))
            return "claude"
    return "free"


def prompt(job_id: int) -> str:
    j = get(job_id)
    if not j:
        raise SystemExit(f"no engineer job {job_id}")
    detail = ("Details: " + j["detail"]) if j.get("detail") else ""
    if j.get("repo"):
        from . import companies

        co = next((c["name"] for c in companies.all() if j["repo"] in (c.get("repos") or [])), j["repo"])
        return COMPANY_PROMPT.format(company=co, id=j["id"], what=j["what"], detail=detail)
    from . import exists

    may_exist = exists.feature(j["what"], j.get("source", "")) and not j.get("forced")
    return CODER_PROMPT.format(id=j["id"], what=j["what"], detail=detail, already=ALREADY if may_exist else "",
                               related=exists.hint(j["what"], j.get("detail", "")))


def risk(files: list[str], lines_changed: int) -> list[str]:
    """Why a change needs the owner's tap ([] = safe to merge on its own)."""
    why = sorted({p.rstrip("/") for f in files for p in RISKY_PATHS if f.startswith(p)})
    if lines_changed > MAX_SAFE_LINES:
        why.append(f"big change ({lines_changed} lines)")
    return why


BROKEN_SUMMARY = re.compile(r"exceeded your current quota|Status: [45]\d\d|Traceback \(most", re.I)


def finish(job_id: int, branch: str, files: list[str], lines_changed: int, tests_ok: bool, summary: str) -> str:
    """Called by fix.yml after the coding agent. Returns what happened."""
    j = get(job_id)
    if not j:
        return "missing"
    summary = (summary or "").strip()[:900]
    if not files and not j.get("repo") and not j.get("forced") and summary.upper().startswith("ALREADY EXISTS:"):
        from . import exists

        if exists.feature(j["what"], j.get("source", "")):  # the coder found it in the code; a bug stays a bug
            j = _update(job_id, status="exists", reason=" ".join(summary[15:].split())[:220])
            if j["source"] in exists.OWNER_SOURCES:
                _tell_exists(j)
            return "exists"
    if not summary or BROKEN_SUMMARY.search(summary):  # 15 Dec: a Gemini quota error became the text he approved
        summary = ("The coding tool left no summary, so read the change itself before you ship it.\n"
                   f"Changed: {', '.join(files)[:400]}")
    if not files or not tests_ok:
        reason = "no change was made" if not files else "the tests failed"
        if files and branch:
            try:  # don't leave broken attempts lying around
                _gh("DELETE", f"/git/refs/heads/{branch}", repo=j.get("repo", ""))
            except Exception:  # noqa: BLE001
                pass
        if j["tries"] < 2:
            _update(job_id, status="queued", last_error=reason)
            return "retry"
        _update(job_id, status="failed", last_error=reason)
        telegram.send(fmt.Html(f"🛠 <b>I couldn't fix this on my own</b> ({fmt.esc(reason)}, twice):\n{fmt.esc(j['what'][:300])}\n"
                               "It's on my list for Claude Code; say \"check Diablo's backlog\" there next time."))
        return "failed"
    base = os.environ.get("FIX_BASE") or "main"
    r = _gh("POST", "/pulls", repo=j.get("repo", ""), json={"title": f"Diablo fix #{job_id}: {j['what'][:80]}",
                                                         "head": branch, "base": base,
                                     "body": f"{summary}\n\nJob: {j['what']}\nFiles: {', '.join(files)}\nTests: passed"})
    if r.status_code >= 300:
        _update(job_id, status="failed", last_error=f"PR {r.status_code}")
        return "failed"
    pr = r.json()["number"]
    why = (["company repo: you review every change"] if j.get("repo") else []) or risk(files, lines_changed)
    _update(job_id, pr=pr, files=files, summary=summary, risk=why)
    if not why:
        return "merged" if merge(job_id, auto=True) else "review"
    aid = ledger.queue_approval("diablo", ACTION, f"Code fix #{job_id}: {j['what'][:90]}", summary,
                                {"job": job_id, "pr": pr})
    _update(job_id, status="review", approval=aid)
    telegram.send(fmt.Html(f"🛠 <b>Fix ready, needs your OK</b> ({fmt.esc(', '.join(why))})\n{fmt.esc(j['what'][:200])}\n\n"
                           f"{fmt.esc(summary)}\n<i>Tests pass. Files: {fmt.esc(', '.join(files)[:300])}</i>"),
                  buttons=[[("✅ Ship it", f"ap:{aid}"), ("❌ Drop it", f"rj:{aid}")]])
    return "review"


def merge(job_id: int, auto: bool = False) -> bool:
    j = get(job_id)
    if not j or not j.get("pr"):
        return False
    r = _gh("PUT", f"/pulls/{j['pr']}/merge", repo=j.get("repo", ""), json={"merge_method": "squash"})
    if r.status_code != 200:
        _update(job_id, status="review", last_error=f"merge {r.status_code}: {r.text[:120]}")
        telegram.send(f"🛠 Fix #{job_id} is ready but GitHub wouldn't merge it ({r.status_code}). I'll retry.")
        return False
    _update(job_id, status="merged", merged=_now().isoformat(timespec="seconds"))
    if not j.get("repo") and any(f.startswith("diablo/worker/") for f in j.get("files", [])):
        _gh("POST", "/actions/workflows/manual.yml/dispatches", json={"ref": "main", "inputs": {"job": "relay-setup"}})
    telegram.send(fmt.Html(f"🛠 <b>{'Fixed on my own' if auto else 'Shipped'}</b>: {fmt.esc(j['what'][:200])}\n"
                           f"{fmt.esc(j.get('summary', ''))}"))
    dispatch()
    return True


@ledger.register_action(ACTION)
def _approved(payload: dict) -> None:
    merge(int(payload["job"]))


def audit(lines: list[str] | None = None) -> list[str]:
    """Daily self-check: turn what went wrong into engineer jobs. Rule-based (no AI quota)."""
    found: list[tuple[str, str]] = []
    with db.connect() as conn:
        vitals = json.loads(db.kv_get(conn, "agent_vitals") or "{}")
        brains = json.loads(db.kv_get(conn, "brain_status") or "{}")
    for name, v in vitals.items():
        if v.get("fails", 0) >= 3 and v.get("last_error"):
            found.append((f"Agent {name} keeps failing: {v['last_error'][:200]}", "watchdog"))
    for line in lines or []:
        m = re.match(r"(\w+): .*took longer than (\d+)s", line) or re.match(r"Team: (\w+) tick took (\d+)s", line)
        if m and int(m.group(2)) >= 100:
            found.append((f"Agent {m.group(1)} is too slow (tick ~{m.group(2)}s, cut at 120s); make its work resumable "
                          "or faster so it finishes", "audit"))
    from . import llm

    try:  # a pa-test result older than 2 days says nothing about today (a stale one re-filed the same job daily)
        fresh = _now() - datetime.strptime(brains.get("at", ""), "%Y-%m-%d %H:%M UTC").replace(tzinfo=timezone.utc) < timedelta(days=2)
    except ValueError:
        fresh = False
    dead = [k for k, v in brains.items() if fresh and k in llm.pool() and k not in llm.dropped() and str(v).startswith("FAILED")
            and "overloaded" not in str(v)]
    if dead:
        found.append(("These free AI brains fail in pa-test: " + ", ".join(dead) +
                      ". Fix the call or drop/replace them in settings models.pool", "audit"))
    try:
        since = (_now() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
        r = _gh("GET", "/actions/runs", params={"status": "failure", "created": f">{since}", "per_page": 20})
        for run in (r.json().get("workflow_runs", []) if r.ok else []):
            if run.get("name") not in ("Diablo fix",):
                found.append((f"GitHub workflow '{run.get('name')}' failed (run {run.get('id')}); find the cause in its "
                              "log and fix it", "audit"))
    except Exception as e:  # noqa: BLE001
        log.info("Audit couldn't read workflow runs: %s", e)
    out = []
    for what, src in found[:5]:
        j = queue(what, src, start=False)
        if j["status"] == "queued" and j["at"] >= (_now() - timedelta(minutes=5)).isoformat(timespec="seconds"):
            out.append(f"Diablo: found a problem to fix: {what[:90]}")
    dispatch()
    return out


def backlog() -> list[dict]:
    """Jobs that need the owner at Claude Code (failed twice)."""
    return [j for j in jobs() if j["status"] == "failed"]
