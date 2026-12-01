"""Diablo HQ office: one JSON snapshot of the whole company for the live office page.

`write()` builds `snapshot()` into data/office.json; the lead calls it at the end of every 2-hour check and
commits the file with the DB. The page (a private Claude artifact) reads it from the private repo.

Cheap and safe by design: no LLM, no network, only the local DB. Nothing personal leaves: leads are
counts only, e-mail addresses / phone numbers / token-looking strings are scrubbed from every text.
"""
from __future__ import annotations

import importlib
import importlib.util
import json
import logging
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from . import bus, db
from .config import DATA_DIR, settings

log = logging.getLogger("diablo.hq")

OUT = DATA_DIR / "office.json"
VERSION = 1

# Agents that join later: shown as rooms "coming soon" until the lead adds them to team.AGENTS.
UPCOMING = ["veyron", "zonda", "huayra", "monza"]
_UPCOMING_PATHS = ("diablo.agents.{}", "diablo.growth.{}", "diablo.money.{}", "diablo.{}")
DIABLO_ROLE = "CEO: plans the reels, sets weekly goals, routes work between agents and asks you for approvals."

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<![\w/])\+?\d[\d \-()]{8,}\d(?![\w/])")
_SECRET = re.compile(r"\b(?:gh[pousr]_|github_pat_|EAA|AIza|sk-|xox[bp]-|ya29\.)[\w\-.]{8,}|\b[A-Za-z0-9_\-]{40,}\b")
_SECRET_KEYS = re.compile(r"token|secret|password|api[_-]?key|contact|email|phone", re.I)


def scrub(text, n: int = 240) -> str:
    """Short, single-line text with personal data and secret-looking strings removed."""
    s = " ".join(str(text or "").split())
    s = _SECRET.sub("[hidden]", _EMAIL.sub("[email]", s))
    s = _PHONE.sub(lambda m: "[phone]" if sum(ch.isdigit() for ch in m.group()) >= 10 else m.group(), s)
    return s if len(s) <= n else s[: n - 1] + "…"


def _tz() -> ZoneInfo:
    return ZoneInfo(settings().get("timezone", "Asia/Kolkata"))


def _week(now: datetime) -> str:
    y, w, _ = now.astimezone(_tz()).isocalendar()
    return f"{y}-W{w:02d}"


def _parse(ts: str | None) -> datetime | None:
    try:
        d = datetime.fromisoformat(str(ts))
        return d if d.tzinfo else d.replace(tzinfo=timezone.utc)
    except (TypeError, ValueError):
        return None


def _load_json(raw, default):
    try:
        return json.loads(raw) if raw else default
    except (TypeError, ValueError):
        return default


def _table(conn, name: str) -> bool:
    return bool(conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone())


# ---------------------------------------------------------------- tick lines (optional hook)

def record_ticks(lines: list[str]) -> None:
    """Remember each agent's latest tick line ("Name: ...") for its screen. Optional: call after team.tick_all()."""
    with db.connect() as conn:
        seen = _load_json(db.kv_get(conn, "hq_ticks"), {})
        for line in lines or []:
            head, sep, rest = str(line).partition(":")
            if sep and head.strip() and len(head) < 24:
                seen[head.strip().lower()] = {"line": scrub(rest, 160), "at": db.now()}
        db.kv_set(conn, "hq_ticks", json.dumps(seen))


# ---------------------------------------------------------------- building blocks

def _roster() -> list[tuple[str, str | None]]:
    """[(key, module path or None)]: Diablo first, then team.AGENTS, then upcoming agents."""
    try:
        from . import team

        agents = dict(team.AGENTS)
    except Exception as e:  # noqa: BLE001
        log.warning("Team roster unavailable: %s", e)
        agents = {}
    out: list[tuple[str, str | None]] = [("diablo", None), *agents.items()]
    for name in UPCOMING:
        if name not in agents:
            out.append((name, next((p.format(name) for p in _UPCOMING_PATHS if _importable(p.format(name))), None)))
    return out


def _importable(path: str) -> bool:
    try:
        return importlib.util.find_spec(path) is not None
    except (ImportError, ValueError):
        return False


def _module(path: str | None):
    if not path:
        return None
    try:
        return importlib.import_module(path)
    except Exception as e:  # noqa: BLE001 - a broken agent shows as a problem, never breaks the page
        log.warning("HQ could not import %s: %s", path, e)
        return False


def _checks_for(checks: list[dict], name: str, key: str) -> list[dict]:
    """Valkyrie's stored checks that belong to one agent ("Chiron: ..." prefix; unprefixed = Valkyrie's own)."""
    out = []
    for c in checks:
        title = str(c.get("check", ""))
        head = title.split(":", 1)[0].strip().lower() if ":" in title else ""
        owner = head if head in (key, name.lower()) else ("valkyrie" if not head or head == "outside" else head)
        if owner in (key, name.lower()):
            out.append({"check": scrub(title, 80), "status": c.get("status", "amber"),
                        "detail": scrub(c.get("detail"), 160), "fix": scrub(c.get("fix"), 160)})
    return out


def _status(mod, checks: list[dict], recent_msgs: list[dict], open_goals: int, now: datetime) -> str:
    if mod is False or any(c["status"] == "red" for c in checks):
        return "problem"
    if mod is None:
        return "waiting-setup"
    fresh = any((_parse(m["at"]) or now - timedelta(days=9)) > now - timedelta(hours=3) for m in recent_msgs)
    if fresh or any(m.get("status") == "open" for m in recent_msgs[:3]):
        return "working"
    if any(c["status"] in ("amber", "setup") for c in checks):
        return "waiting-setup"
    return "working" if open_goals else "idle"


def _message(m: dict) -> dict:
    reply = _load_json(m.get("reply"), {})
    return {"id": m["id"], "from": m["sender"], "to": m["recipient"], "kind": m["kind"], "status": m["status"],
            "subject": scrub(m["subject"], 120), "body": scrub(m.get("body"), 240),
            "reply": scrub(reply.get("text"), 200) if isinstance(reply, dict) else "", "at": m.get("created_at")}


def _company(now: datetime) -> dict:
    out: dict = {"followers": None, "goal": None, "revenue_month_inr": None, "revenue_month_usd": None}
    try:
        from .agents import goal

        p = goal.pace(now.astimezone(_tz()).date())
        out["followers"] = p["current"]
        out["goal"] = {k: p[k] for k in ("target", "deadline", "days_left", "remaining", "needed_per_day",
                                         "actual_per_day", "projected", "status", "level")}
    except Exception as e:  # noqa: BLE001
        log.warning("HQ goal pace unavailable: %s", e)
    try:
        from .money import senna

        s = senna.summary("month")
        out["revenue_month_inr"], out["revenue_month_usd"] = s["total_inr"], s["total_usd"]
        out["pipeline_inr"], out["leads_new_month"] = s.get("pipeline_inr"), s.get("leads_new")
    except Exception as e:  # noqa: BLE001
        log.warning("HQ revenue unavailable: %s", e)
    return out


def _calendar(conn, now: datetime) -> list[dict]:
    if not _table(conn, "calendar"):
        return []
    local = now.astimezone(_tz())
    rows = conn.execute(
        "SELECT date, slot_time, format, topic, status, platforms FROM calendar WHERE status NOT IN ('posted','skipped')"
        " AND (date > ? OR (date = ? AND slot_time >= ?)) ORDER BY date, slot_time LIMIT 3",
        (local.date().isoformat(), local.date().isoformat(), local.strftime("%H:%M"))).fetchall()
    return [{"date": r["date"], "time": r["slot_time"], "format": r["format"], "topic": scrub(r["topic"], 90) or None,
             "status": r["status"], "platforms": r["platforms"]} for r in rows]


def _posts(conn) -> list[dict]:
    rows = conn.execute("SELECT id, keyword, script_json, insights_json, posted_at FROM reels WHERE status='posted'"
                        " ORDER BY posted_at DESC LIMIT 5").fetchall()
    out = []
    for r in rows:
        script, ins = _load_json(r["script_json"], {}), _load_json(r["insights_json"], {})
        ins = ins if isinstance(ins, dict) else {}
        out.append({"id": r["id"], "keyword": r["keyword"], "title": scrub((script or {}).get("title") or r["keyword"], 90),
                    "posted_at": r["posted_at"], "views": ins.get("views"), "saved": ins.get("saved"),
                    "shares": ins.get("shares")})
    return out


def _lead_counts(conn) -> dict:
    if not _table(conn, "leads"):
        return {}
    out: dict[str, dict] = {}
    for r in conn.execute("SELECT agent, stage, COUNT(*) n FROM leads GROUP BY agent, stage"):
        out.setdefault(r["agent"], {})[r["stage"]] = r["n"]
    return out


# ---------------------------------------------------------------- public API

def snapshot(now: datetime | None = None) -> dict:
    """Everything the office page shows. Never contains secrets or personal data."""
    now = now or datetime.now(timezone.utc)
    week = _week(now)
    with db.connect() as conn:
        bus.ensure_tables(conn)
        last = _load_json(db.kv_get(conn, "valkyrie_last"), {})
        ticks = _load_json(db.kv_get(conn, "hq_ticks"), {})
        calendar, posts, leads = _calendar(conn, now), _posts(conn), _lead_counts(conn)
        msgs = [dict(r) for r in conn.execute("SELECT * FROM messages ORDER BY id DESC LIMIT 400")]
    company = _company(now)
    checks = last.get("checks") if isinstance(last, dict) else []
    checks = checks if isinstance(checks, list) else []
    try:
        from .money import ledger

        approvals = ledger.pending_approvals()
    except Exception as e:  # noqa: BLE001
        log.warning("HQ approvals unavailable: %s", e)
        approvals = []

    try:
        from . import team

        commands = team.COMMANDS
    except Exception:  # noqa: BLE001
        commands = {}

    agents = []
    for key, path in _roster():
        mod = _module(path)
        name = getattr(mod, "NAME", key.title()) if mod else key.title()
        role = DIABLO_ROLE if key == "diablo" else (getattr(mod, "ROLE", "") if mod else
                                                    ("Joining the team soon" if mod is None else "Module failed to load"))
        mine = [m for m in msgs if key in (m["sender"], m["recipient"]) or (m["recipient"] == "*" and key != m["sender"])]
        recent = [_message(m) for m in mine[:10]]
        goals = [{"goal": scrub(g["goal"], 120), "metric": g.get("metric"), "target": g.get("target"),
                  "current": g.get("current"), "status": g.get("status")} for g in bus.goals_for(key, week)]
        appr = [{"id": a["id"], "title": scrub(a["title"], 140), "action": a["action"], "at": a.get("created_at")}
                for a in approvals if a.get("agent") == key or (key == "diablo" and a.get("agent") in ("diablo", "ceo"))]
        mine_checks = _checks_for(checks, name, key) if key != "diablo" else []
        open_goals = sum(g["status"] == "open" for g in goals)
        status = _status(mod if key != "diablo" else True, mine_checks, recent, open_goals, now)
        tick = ticks.get(key) or ticks.get(name.lower())
        if tick:
            task = tick["line"]
        elif recent:
            task = ("→ " if recent[0]["from"] == key else "← ") + recent[0]["subject"]
        elif goals:
            task = next((g["goal"] for g in goals if g["status"] == "open"), goals[0]["goal"])
        else:
            bad = next((c for c in mine_checks if c["status"] != "green"), None)
            label = re.sub(rf"^(?:{re.escape(name)}[:.]?\s*)+", "", bad["check"], flags=re.I) if bad else ""
            task = (f"Setup: {label} — {bad['detail']}" if bad else "Watching the company" if key == "diablo"
                    else "Standing by" if mod else "Joining the team soon")
        agents.append({
            "key": key, "name": name, "role": scrub(role, 200), "status": status, "built": bool(mod) or key == "diablo",
            "task": scrub(task, 140), "goals": goals, "approvals": appr, "messages": recent, "checks": mine_checks,
            "commands": sorted(c for c, (a, _) in commands.items() if a == key),
            "counts": {"sent": sum(m["sender"] == key for m in mine), "received": sum(m["sender"] != key for m in mine),
                       "open": sum(m["status"] == "open" and m["recipient"] in (key, "*") for m in mine),
                       "approvals": len(appr), "goals_open": open_goals,
                       "goals_hit": sum(g["status"] == "hit" for g in goals),
                       **({"leads": leads[key]} if key in leads else {})},
        })

    worst = "green"
    for c in checks:
        st = c.get("status")
        if st == "red" or (st == "amber" and worst == "green"):
            worst = st
    setup = sum(c.get("status") == "setup" for c in checks)
    return {
        "version": VERSION, "generated_at": now.isoformat(timespec="seconds"), "week": week,
        "company": {**company, "approvals_pending": len(approvals),
                    "health": {"state": worst if checks else "unknown", "checked_at": last.get("at") if isinstance(last, dict) else None,
                               "red": sum(c.get("status") == "red" for c in checks),
                               "amber": sum(c.get("status") == "amber" for c in checks), "setup": setup}},
        "agents": agents,
        "links": [{"id": m["id"], "from": m["sender"], "to": m["recipient"], "kind": m["kind"], "at": m.get("created_at")}
                  for m in msgs[:30]],
        "calendar": calendar, "posts": posts,
    }


def write(path: Path | None = None) -> Path:
    """Write the snapshot to data/office.json (commit it with the DB). Returns the path."""
    path = path or OUT
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(snapshot(), ensure_ascii=False, indent=1), encoding="utf-8")
    return path


PAGE = Path(__file__).with_name("publish") / "hq_site" / "index.html"


def publish_page() -> bool:
    """Put the HQ office page on the guides site at /hq/ (unlisted, noindex). It holds no data:
    the page loads data/office.json from the PRIVATE repo with the owner's read-only token.
    Re-published only when the page file changes."""
    import hashlib

    from .publish import guides

    html = PAGE.read_text(encoding="utf-8")
    digest = hashlib.sha256(html.encode()).hexdigest()[:16]
    with db.connect() as conn:
        if db.kv_get(conn, "hq_page_hash") == digest:
            return False
    guides._gh_put("hq/index.html", html, "Diablo HQ office page")
    with db.connect() as conn:
        db.kv_set(conn, "hq_page_hash", digest)
    return True
