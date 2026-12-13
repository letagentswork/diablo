"""Enzo, the skills scout: finds free, open-source skills and tools that could make Diablo better.

Weekly: searches GitHub (repositories + SKILL.md code search), keeps permissive, active, starred,
new-to-us projects, scores the top ~15 with one LLM call and queues the best 1-3 for the owner.
Approving does NOT touch the live system: it opens a GitHub issue so the lead engineer tries the
find in a copy first.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, timedelta, timezone

import requests

from .. import db
from ..config import env, settings
from ..money import ledger

log = logging.getLogger(__name__)

NAME = "Enzo"
ROLE = "Skills scout: finds free open-source skills/tools that improve Diablo and proposes them for a trial."

GH_API = "https://api.github.com"
PERMISSIVE = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "0bsd", "cc0-1.0", "unlicense", "isc"}
DEFAULT_QUERIES = [
    "remotion skill", "remotion 3d", "remotion transitions", "remotion captions", "remotion sound design",
    "open source text to speech voice", "kokoro tts alternative", "cc0 sound effects", "free sound effects library",
    "open source ai model video", "motion graphics react", "instagram growth automation",
    "llm disk streaming memory mapped", "colibri llm", "gguf cpu inference", "llama.cpp mmap",
    "local llm runner no gpu", "offline ai model laptop",
]
DEFAULT_CODE_QUERIES = ["filename:SKILL.md remotion", "filename:SKILL.md video", "filename:SKILL.md instagram",
                        "filename:SKILL.md llm", "filename:SKILL.md local-ai"]
DEFAULTS = {"every_days": 7, "min_stars": 20, "max_age_months": 12, "score_top": 15, "queue_max": 3,
            "min_score": 7, "per_query": 10, "repo_lookups": 10}

SCORE_PROMPT = """You are Enzo, the skills scout for Diablo: a $0 bot that makes faceless Instagram Reels and YouTube
Shorts about AI agents. Stack: Python on GitHub Actions, Gemini free tier, Kokoro TTS voice, Remotion (React)
motion graphics with captions, FFmpeg, Instagram Graph API, ReplyKaro for comment DMs.
Score how much each open-source project would improve Diablo or Tempest's companies (better visuals, voice, sound, captions,
business skills (founder, sales, LinkedIn, website design), lead finding, video making,
growth, reliability, local LLM inference with disk streaming) at $0. Be strict: generic or unrelated projects get 1-3.

Candidates:
{items}

Reply with a JSON array, one object per candidate, same urls:
[{{"name": "...", "url": "...", "what_it_improves": "few words", "why": "one or two sentences",
  "effort": "small|medium|large", "risk": "one short phrase", "score": 1-10}}]"""


def opts() -> dict:
    return {**DEFAULTS, "queries": DEFAULT_QUERIES, "code_queries": DEFAULT_CODE_QUERIES,
            **(settings().get("enzo") or {})}


def ensure_tables(conn) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS enzo_finds (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        url TEXT UNIQUE NOT NULL,
        name TEXT,
        description TEXT,
        license TEXT,
        stars INTEGER,
        pushed_at TEXT,
        query TEXT,
        what_it_improves TEXT,
        why TEXT,
        effort TEXT,
        risk TEXT,
        score REAL,
        status TEXT DEFAULT 'scored',  -- scored | queued | approved_for_trial
        approval_id INTEGER,
        issue_url TEXT,
        created_at TEXT,
        updated_at TEXT)""")


def _repo() -> str:
    return os.environ.get("GITHUB_REPOSITORY") or "letagentswork/diablo"


def _headers() -> dict:
    h = {"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"}
    token = env("GITHUB_TOKEN", required=False)
    if token:
        h["Authorization"] = f"Bearer {token}"
    return h


def _gh(method: str, path: str, **kw) -> requests.Response:
    return requests.request(method, f"{GH_API}/{path.lstrip('/')}", headers=_headers(), timeout=30, **kw)


def _cand(repo: dict, query: str) -> dict:
    lic = (repo.get("license") or {}).get("spdx_id") or ""
    return {"name": repo.get("full_name") or repo.get("name"), "url": repo.get("html_url"),
            "description": (repo.get("description") or "")[:200], "license": lic,
            "stars": int(repo.get("stargazers_count") or 0), "pushed_at": repo.get("pushed_at") or "",
            "archived": bool(repo.get("archived")), "query": query}


def _ok(c: dict, since: str, min_stars: int, known: set[str]) -> bool:
    return (c["url"] and c["url"] not in known and not c["archived"] and c["license"].lower() in PERMISSIVE
            and c["stars"] >= min_stars and c["pushed_at"][:10] >= since)


def search_candidates(now: datetime | None = None) -> list[dict]:
    """GitHub search -> filtered candidates (permissive license, recent push, enough stars, not known yet)."""
    now = now or datetime.now(timezone.utc)
    o = opts()
    since = (now - timedelta(days=30 * o["max_age_months"])).date().isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        known = {r[0] for r in conn.execute("SELECT url FROM enzo_finds")}
    found: dict[str, dict] = {}
    for q in o["queries"]:
        try:
            r = _gh("GET", "search/repositories", params={
                "q": f"{q} stars:>={o['min_stars']} pushed:>={since} archived:false",
                "sort": "stars", "order": "desc", "per_page": o["per_query"]})
            if r.status_code != 200:
                log.info("Enzo search %r: HTTP %s", q, r.status_code)
                continue
            for item in r.json().get("items") or []:
                c = _cand(item, q)
                if _ok(c, since, o["min_stars"], known):
                    found.setdefault(c["url"], c)
        except requests.RequestException as e:
            log.info("Enzo search %r failed: %s", q, e)
    if env("GITHUB_TOKEN", required=False):  # code search needs auth
        lookups = 0
        for q in o["code_queries"]:
            try:
                r = _gh("GET", "search/code", params={"q": q, "per_page": o["per_query"]})
                if r.status_code != 200:
                    continue
                for item in r.json().get("items") or []:
                    full = (item.get("repository") or {}).get("full_name")
                    url = (item.get("repository") or {}).get("html_url")
                    if not full or url in found or url in known or lookups >= o["repo_lookups"]:
                        continue
                    lookups += 1
                    rr = _gh("GET", f"repos/{full}")
                    if rr.status_code == 200:
                        c = _cand(rr.json(), q)
                        if _ok(c, since, o["min_stars"], known):
                            found.setdefault(c["url"], c)
            except requests.RequestException as e:
                log.info("Enzo code search %r failed: %s", q, e)
    return sorted(found.values(), key=lambda c: -c["stars"])


def _score(cands: list[dict]) -> list[dict]:
    from .. import llm

    items = "\n".join(f"- {c['name']} | {c['url']} | {c['license']} | {c['stars']} stars | {c['description']}"
                      for c in cands)
    raw = llm.ask_json(SCORE_PROMPT.format(items=items), tier="fast", max_tokens=3000)
    raw = raw if isinstance(raw, list) else (raw or {}).get("items", []) if isinstance(raw, dict) else []
    by_url = {c["url"]: c for c in cands}
    out = []
    for s in raw:
        if not isinstance(s, dict) or s.get("url") not in by_url:
            continue
        try:
            score = max(1.0, min(10.0, float(s.get("score") or 0)))
        except (TypeError, ValueError):
            score = 1.0
        effort = s.get("effort") if s.get("effort") in ("small", "medium", "large") else "medium"
        out.append({**by_url[s["url"]], "what_it_improves": str(s.get("what_it_improves") or "")[:120],
                    "why": str(s.get("why") or "")[:400], "effort": effort, "risk": str(s.get("risk") or "")[:150],
                    "score": score})
    return sorted(out, key=lambda c: -c["score"])


def scout(now: datetime | None = None) -> list[dict]:
    """Search, filter, score (one LLM call), store, and queue the best 1-3 for approval. Returns the scored finds."""
    o = opts()
    cands = search_candidates(now)[: o["score_top"]]
    if not cands:
        return []
    scored = _score(cands)
    queued = 0
    with db.connect() as conn:
        ensure_tables(conn)
        for c in scored:
            conn.execute(
                "INSERT OR IGNORE INTO enzo_finds (url, name, description, license, stars, pushed_at, query, "
                "what_it_improves, why, effort, risk, score, created_at, updated_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (c["url"], c["name"], c["description"], c["license"], c["stars"], c["pushed_at"], c["query"],
                 c["what_it_improves"], c["why"], c["effort"], c["risk"], c["score"], db.now(), db.now()))
            c["id"] = conn.execute("SELECT id FROM enzo_finds WHERE url=?", (c["url"],)).fetchone()[0]
    for c in scored:
        if queued >= o["queue_max"] or c["score"] < o["min_score"]:
            break
        detail = (f"{c['why']}\n{c['url']}\nLicense: {c['license']} · {c['stars']}★ · effort {c['effort']}"
                  f" · risk: {c['risk']}\nApprove = open a GitHub issue so it is tried in a copy first (live system untouched).")
        aid = ledger.queue_approval(
            agent="enzo", action="enzo.install", title=f"Install {c['name']} — {c['what_it_improves']}"[:150],
            detail=detail, payload={k: c[k] for k in ("id", "url", "name", "license", "stars", "what_it_improves",
                                                      "why", "effort", "risk", "score")})
        with db.connect() as conn:
            conn.execute("UPDATE enzo_finds SET status='queued', approval_id=?, updated_at=? WHERE id=?",
                         (aid, db.now(), c["id"]))
        c["status"], queued = "queued", queued + 1
    return scored


@ledger.register_action("enzo.install")
def install(payload: dict) -> str:
    """On approve: mark the find approved_for_trial and open a GitHub issue for the lead engineer. Returns the issue url."""
    body = (f"Enzo found **{payload.get('name')}** and the owner approved a trial.\n\n"
            f"- URL: {payload.get('url')}\n- Improves: {payload.get('what_it_improves')}\n"
            f"- Why: {payload.get('why')}\n- License: {payload.get('license')} · {payload.get('stars')} stars\n"
            f"- Effort: {payload.get('effort')} · Risk: {payload.get('risk')} · Score: {payload.get('score')}/10\n\n"
            "Lead engineer: install and test it in a copy (branch), never directly on the live pipeline. "
            "Merge only if the test reel/render looks better and costs $0.")
    issue = {"title": f"Enzo: try {payload.get('name')}", "body": body, "labels": ["enzo"]}
    r = _gh("POST", f"repos/{_repo()}/issues", json=issue)
    if r.status_code == 422:  # label not allowed/created: open it without the label
        issue.pop("labels")
        r = _gh("POST", f"repos/{_repo()}/issues", json=issue)
    if r.status_code >= 400:
        raise RuntimeError(f"GitHub issue failed: HTTP {r.status_code} {r.text[:200]}")
    url = r.json().get("html_url", "")
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("UPDATE enzo_finds SET status='approved_for_trial', issue_url=?, updated_at=? WHERE url=?",
                     (url, db.now(), payload.get("url")))
    return url


def _due(now: datetime) -> bool:
    with db.connect() as conn:
        last = db.kv_get(conn, "enzo_last_scout")
    if not last:
        return True
    return now - datetime.fromisoformat(last) >= timedelta(days=opts()["every_days"])


def tick(now: datetime | None = None) -> list[str]:
    now = now or datetime.now(timezone.utc)
    if not _due(now):
        return []
    with db.connect() as conn:  # gate first: a failure waits for next week instead of retrying every 2 hours
        db.kv_set(conn, "enzo_last_scout", now.isoformat(timespec="seconds"))
    try:
        finds = scout(now)
    except Exception as e:  # noqa: BLE001
        with db.connect() as conn:
            db.kv_set(conn, "enzo_last_error", f"{now.isoformat(timespec='seconds')} {str(e)[:200]}")
        return [f"Enzo: scout failed ({str(e)[:100]})"]
    with db.connect() as conn:
        db.kv_set(conn, "enzo_last_error", "")
    q = sum(f.get("status") == "queued" for f in finds)
    return [f"Enzo: scouted {len(finds)} new tools, {q} queued for approval"]


def _pending() -> int:
    return sum(a["agent"] == "enzo" for a in ledger.pending_approvals())


def morning() -> str:
    n = _pending()
    return f"Enzo: {n} new skill{'s' if n != 1 else ''} to review" if n else ""


def sheet_tab() -> tuple[str, list[str], list[list]]:
    with db.connect() as conn:
        ensure_tables(conn)
        rows = conn.execute("SELECT name, url, what_it_improves, score, effort, license, stars, status, issue_url, "
                            "created_at FROM enzo_finds ORDER BY score DESC, id DESC LIMIT 200").fetchall()
    return ("Skills scout", ["Name", "URL", "Improves", "Score", "Effort", "License", "Stars", "Status", "Issue", "Found"],
            [list(r) for r in rows])


def health() -> list[dict]:
    now = datetime.now(timezone.utc)
    with db.connect() as conn:
        last, err = db.kv_get(conn, "enzo_last_scout"), db.kv_get(conn, "enzo_last_error", "")
    if err:
        return [{"check": "scout", "status": "amber", "detail": f"last scout failed: {err[:150]}",
                 "fix": "Check GITHUB_TOKEN and the run log; it retries next week."}]
    if not last:
        return [{"check": "scout", "status": "green", "detail": "first scout runs on the next check", "fix": ""}]
    age = (now - datetime.fromisoformat(last)).days
    st = "amber" if age > opts()["every_days"] + 2 else "green"
    return [{"check": "scout", "status": st, "detail": f"last scout {age} days ago",
             "fix": "Make sure enzo.tick() is called from the 2-hour check." if st != "green" else ""}]
