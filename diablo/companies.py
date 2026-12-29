"""Tempest companies: each company the owner hands to Diablo gets a CEO agent that runs it every day.

A company = settings `tempest.companies` (public defaults: name, goal) + its private record in the encrypted
memory (kv `company:<id>`): website, GitHub repos, projects, notes. Nothing private goes in settings or logs.

- /company                      list the companies, their CEO, goal and what the CEO did last
- /company add <words>          "add Acme, a dog-walking app, site acme.in, repo me/acme, goal 100 users"
- /company <name>               one company in detail (projects, last moves)
- /project <company>: <words>   add a project to a company ("StayEdge: launch the booking page")
- /project <company> done <n>   mark project n done

tick() (from the 30-minute check, one company per run, once a day each): the company's CEO reads what the
company has (website check, repo README, recent commits, open issues, projects, the owner's notes), writes a
one-line status and proposes up to 2 moves. Moves go through the owner's Approve/Skip taps (strategist):
- code:  a change in the company's own GitHub repo; the engineer opens a pull request there and it is only
         merged when the owner taps Ship (owner's rule, 2 Dec 2026). Needs secret COMPANY_GH_TOKEN.
- agent / owner / build: as in strategist.py.
"""
from __future__ import annotations

import json
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from . import db, fmt, llm, telegram
from .config import settings

log = logging.getLogger("diablo.companies")

# CEO names for new companies (the owner's list), in order
RESERVE = ["Guy Crimson", "Luminous", "Leon", "Shion", "Souei", "Zegion", "Geld", "Kaijin", "Gabiru", "Hakurou",
           "Ramiris", "Treyni", "Ranga", "Rigurd"]
NOT_RUN = ("content",)  # Let Agents Work is run by Diablo's own reel team

PARSE = """The owner is handing a company or project to his AI team. From his words, return JSON only:
{{"name": "company name", "what": "what it is/does in one line", "website": "https://... or ''",
  "repos": ["owner/name" GitHub repos he named, else []], "goal": "the goal in his words, e.g. '100 paying users'",
  "unit": "users|customers|clients|followers|₹ revenue|...", "target": number or null, "current": number or null,
  "notes": "anything else he said that matters (audience, deadline, what not to do), else ''"}}
His words: {text}"""

CEO = """You are {ceo}, the AI CEO of {name}, one company in Tempest (the owner's group of AI-run companies,
led by Diablo). Budget: $0 (free tiers only). Today is {today}.

WHAT YOU KNOW ABOUT {name}:
{kb}

GOAL: {goal} (now {current} of {target} {unit})
WEBSITE: {site}
CODE: {code}
OPEN PROJECTS: {projects}
YOUR LAST NOTES: {log}
THE OWNER'S STANDING INSTRUCTIONS: {notes}
ALREADY WAITING FOR HIS TAP (don't repeat): {pending}
HE SKIPPED BEFORE (don't propose again): {skipped}
DIABLO'S SHARED TEAM: {agents}

YOUR OFFICERS' REPORTS TODAY:
{officers}
THEIR PROPOSALS FOR THE OWNER (pick the best by number, max 3, or none):
{proposals}
{weekly}

Think like an owner-operator: what moves {name} toward its goal THIS WEEK? Return JSON only:
{{"status": "one plain line: where the company stands and the biggest blocker",
  "priorities": ["today's 1-3 priorities, short"],
  "pick": [numbers of officer proposals to send him, best first, max 3],
  "assign": [{{"to": "an officer id", "what": "what they do next, by when"}}],
  "week_plan": {{"officer id": "this week's target for them"}} (Mondays only, else {{}}),
  "review": "Fridays only: this week vs targets, wins, misses, blockers, max 400 chars, else ''",
  "moves": [{{"title": "short, punchy, max 80 chars", "why": "expected win, in numbers if you can, max 160 chars",
             "kind": "{kinds}",
             "payload": {{"request": "for draft: exactly what you will write (an outreach message, post, proposal,
                                     plan, email, checklist); for agent: what that agent should do",
                          "agent": "for agent: one of the shared team",
                          "steps": ["for owner: things only he can do, under 30 minutes"]{code_fields}}}}}]}}
"moves" = your OWN extra moves (max 1 when officers proposed, else max 2). "draft" = you write it the moment he taps Approve and send it to him; nothing
goes out to anyone without his tap. Never spend money, spam, or contact people without his tap. Never invent
clients, numbers or results: if you don't know, say so. Say something is signed, agreed, paid or live only when WHAT YOU
KNOW says it; an officer's report or your own note is not proof. Finding and messaging clients already runs through the
owner's lead cards (/lead): never propose approving outreach, reviewing leads or writing cold messages. Never write a
reference number, application id, deadline, amount or deck figure you were not given: use [placeholders]. If nothing is worth his time today, return no moves."""

ASK = """You are {ceo}, the AI CEO of {name} (Tempest, the owner's group of AI-run companies; budget $0).
WHAT YOU KNOW:
{kb}
GOAL: {goal}. OPEN PROJECTS: {projects}. YOUR LAST NOTES: {log}
THE OWNER'S STANDING INSTRUCTIONS: {notes}

The owner says: {text}

Answer him as his CEO: plain words, at most 5 short lines, specific, no invented facts (say what you don't know).
Return JSON only: {{"reply": "...", "project": "a new project to add if he gave you work, else ''",
"remember": "a lasting fact or rule about {name} he just told you, else ''"}}"""

DRAFT = """You are {ceo}, the AI CEO of {name}. WHAT YOU KNOW:
{kb}
THE OWNER'S STANDING INSTRUCTIONS: {notes}

The owner approved this: {title}
Write it now, ready to use: {request}
Plain text, no markdown headings, in the company's voice. Use [placeholders] for anything you don't know
(names, prices, links, reference numbers, amounts). Never invent clients, numbers, ids or results. Max 2500 characters."""


def _local_now() -> datetime:
    return datetime.now(ZoneInfo(settings().get("timezone", "Asia/Kolkata")))


def _slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "", name.lower())[:20] or "co"


def _defaults() -> list[dict]:
    return [dict(c) for c in (settings().get("tempest", {}) or {}).get("companies", [])]


def all() -> list[dict]:  # noqa: A001 - companies.all() reads well
    """Every company: public defaults merged with the private record; private-only companies too."""
    with db.connect() as conn:
        rows = {k.split(":", 1)[1]: json.loads(v) for k, v in
                conn.execute("SELECT key, value FROM kv WHERE key LIKE 'company:%'").fetchall()}
    out = []
    for c in _defaults():
        out.append({**c, **rows.pop(c["id"], {})})
    out += list(rows.values())
    return out


def find(name: str) -> dict | None:
    key = _slug(name)
    for c in all():
        if key and key in (c["id"], _slug(c["name"])) or (len(key) >= 4 and _slug(c["name"]).startswith(key)):
            return c
    return None


def save(c: dict) -> dict:
    with db.connect() as conn:
        db.kv_set(conn, f"company:{c['id']}", json.dumps(c, ensure_ascii=False))
    return c


def _next_ceo() -> str:
    used = {c.get("ceo") for c in all()}
    return next((n for n in RESERVE if n not in used), f"CEO-{len(used) + 1}")


def add(text: str) -> str:
    """The owner hands over a company in his own words."""
    if not text.strip():
        return "Tell me about it: /company add <name>, what it does, its website, GitHub repo, and the goal."
    info = llm.ask_json(PARSE.format(text=text[:1500]), max_tokens=800)
    name = str(info.get("name") or "").strip()
    if not name:
        return "I couldn't tell the company's name from that. Try: /company add Acme, a dog-walking app, goal 100 users"
    old = find(name)
    c = dict(old or {"id": _slug(name), "name": name, "ceo": _next_ceo(), "projects": [], "log": [],
                     "added": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    for k in ("what", "website", "goal", "unit", "notes"):
        if info.get(k):
            c[k] = str(info[k])[:400]
    for k in ("target", "current"):
        if isinstance(info.get(k), (int, float)):
            c[k] = info[k]
    repos = [r for r in (info.get("repos") or []) if isinstance(r, str) and re.fullmatch(r"[\w.-]+/[\w.-]+", r)]
    c["repos"] = sorted(set(c.get("repos") or []) | set(repos))
    save(c)
    with db.connect() as conn:  # fresh look at the website and repos on its first day
        db.kv_set(conn, f"company_ctx:{c['id']}", "")
        db.kv_set(conn, f"company_day:{c['id']}", "")
    verb = "Updated" if old else "Welcome to Tempest"
    lines = [f"🏢 {verb}: {c['name']}", f"CEO: {c['ceo']}", f"Goal: {c.get('goal', '?')}"]
    if c.get("website"):
        lines.append(f"Site: {c['website']}")
    if c["repos"]:
        lines.append("Code: " + ", ".join(c["repos"]) + ("" if code_access() else " (needs COMPANY_GH_TOKEN for PRs)"))
    lines.append(f"{c['ceo']} reports and proposes moves once a day. Add work with /project {c['name']}: <what>")
    return "\n".join(lines)


def add_project(text: str) -> str:
    """'StayEdge: launch the booking page' or 'StayEdge done 2'."""
    name, sep, rest = text.partition(":")
    m = re.match(r"(.+?)\s+done\s+(\d+)$", text.strip(), re.I)
    if m:
        c = find(m.group(1))
        n = int(m.group(2))
        if not c or not 0 < n <= len(c.get("projects") or []):
            return "I couldn't find that project. Send /company <name> to see the numbers."
        c["projects"][n - 1]["status"] = "done"
        save(c)
        return f"✅ {c['name']}: \"{c['projects'][n - 1]['what'][:80]}\" marked done."
    if not sep:
        name, _, rest = text.strip().partition(" ")
    c = find(name.strip())
    if not c or not rest.strip():
        names = ", ".join(x["name"] for x in all() if x["id"] not in NOT_RUN)
        return f"Tell me like this: /project StayEdge: launch the booking page\nCompanies: {names}"
    c.setdefault("projects", []).append({"what": rest.strip()[:300], "status": "open",
                                         "at": datetime.now(timezone.utc).date().isoformat()})
    save(c)
    with db.connect() as conn:  # the CEO looks at it today
        db.kv_set(conn, f"company_day:{c['id']}", "")
    return f"📌 {c['name']} project #{len(c['projects'])}: {rest.strip()[:120]}\n{c.get('ceo', 'Its CEO')} plans it at the next check."


def summary_line(c: dict) -> str:
    last = (c.get("log") or [{}])[-1].get("text", "no report yet")
    open_p = sum(p.get("status") == "open" for p in c.get("projects") or [])
    return (f"<b>{fmt.esc(c['name'])}</b> · CEO {fmt.esc(c.get('ceo', '?'))}\n"
            f"   🎯 {fmt.esc(c.get('goal', '?'))} · now {fmt.esc(c.get('current', '?'))}"
            + (f" · {open_p} open project{'s' if open_p != 1 else ''}" if open_p else "")
            + f"\n   {fmt.esc(last[:140])}")


def command(arg: str) -> str:
    arg = arg.strip()
    if arg.lower().startswith("add "):
        return add(arg[4:])
    if arg:
        c = find(arg)
        if not c:
            return f"I don't know \"{arg}\" yet. Hand it over with /company add {arg}, what it does, site, repo, goal"
        proj = "\n".join(f"{n}. {'✅' if p.get('status') == 'done' else '•'} {fmt.esc(p['what'][:100])}"
                         for n, p in enumerate(c.get("projects") or [], 1)) or "none yet"
        from . import officers

        log_lines = [fmt.esc(f"{x['at']}: {x['text']}") for x in (c.get("log") or [])[-5:]]
        team = officers.team_text(c)
        work = [fmt.esc(f"{w['role'].upper()} \u00b7 {w['title']}: {w['output'][:300]}") for w in officers.work_log(c["id"], 4)]
        return fmt.Html(summary_line(c) + f"\n\n<b>Projects</b>\n{proj}"
                        + ("\n\n<b>Team</b>\n" + "\n".join(fmt.esc(t) for t in team) if team else "")
                        + ("\n\n" + fmt.fold("Latest work", work) if work else "")
                        + ("\n\n" + fmt.fold("Recent reports", log_lines) if log_lines else ""))
    rows = [summary_line(c) for c in all() if c["id"] not in NOT_RUN]
    return fmt.Html("<b>🏢 Tempest companies</b>\n\n" + "\n\n".join(rows)
                    + "\n\n<i>/company add … to hand me a new one · /project … to give one work</i>")


# ---------------------------------------------------------------- what the CEO can see

def code_access() -> bool:
    return bool(os.environ.get("COMPANY_GH_TOKEN"))


def _gh(path: str) -> requests.Response:
    tok = os.environ.get("COMPANY_GH_TOKEN") or ""
    headers = {"Accept": "application/vnd.github+json", **({"Authorization": f"Bearer {tok}"} if tok else {})}
    return requests.get("https://api.github.com" + path, headers=headers, timeout=20)


def _site(url: str) -> str:
    if not url:
        return "none"
    try:
        r = requests.get(url, timeout=20, headers={"User-Agent": "Mozilla/5.0 (Tempest site check)"})
        t = re.search(r"<title[^>]*>(.*?)</title>", r.text, re.S | re.I)
        d = re.search(r'<meta[^>]+name=["\']description["\'][^>]+content=["\']([^"\']*)', r.text, re.I)
        return (f"{url} is up ({r.status_code}, {int(r.elapsed.total_seconds() * 1000)} ms); title: "
                f"{(t.group(1).strip() if t else 'none')[:90]}; description: {(d.group(1) if d else 'MISSING')[:140]}")
    except Exception as e:  # noqa: BLE001
        return f"{url} is DOWN or unreachable ({type(e).__name__})"


def _repo(repo: str) -> str:
    try:
        info = _gh(f"/repos/{repo}")
        if info.status_code != 200:
            return f"{repo}: can't read it ({info.status_code}; private repos need COMPANY_GH_TOKEN)"
        j = info.json()
        commits = _gh(f"/repos/{repo}/commits?per_page=5")
        msgs = [c["commit"]["message"].splitlines()[0][:70] for c in commits.json()] if commits.ok else []
        readme = _gh(f"/repos/{repo}/readme")
        text = ""
        if readme.ok:
            import base64

            text = base64.b64decode(readme.json().get("content", "")).decode("utf-8", "ignore")
            text = re.sub(r"\s+", " ", re.sub(r"[#>*`|\-]+", " ", text))[:600]
        return (f"{repo} ({j.get('language') or '?'}; {j.get('open_issues_count', 0)} open issues/PRs; last push "
                f"{(j.get('pushed_at') or '')[:10]}). Recent work: {'; '.join(msgs) or 'none'}. README: {text or 'none'}")
    except Exception as e:  # noqa: BLE001
        return f"{repo}: couldn't read ({type(e).__name__})"


def context(c: dict) -> dict:
    """Website + repos, refreshed at most once every 3 days (kv company_ctx:<id>)."""
    with db.connect() as conn:
        raw = db.kv_get(conn, f"company_ctx:{c['id']}") or ""
    ctx = json.loads(raw) if raw else {}
    fresh = ctx.get("at") and datetime.now(timezone.utc) - datetime.fromisoformat(ctx["at"]) < timedelta(days=3)
    if not fresh:
        ctx = {"at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "site": _site(c.get("website", "")),
               "code": [_repo(r) for r in (c.get("repos") or [])[:3]]}
        with db.connect() as conn:
            db.kv_set(conn, f"company_ctx:{c['id']}", json.dumps(ctx, ensure_ascii=False))
    return ctx


# ---------------------------------------------------------------- the CEO's day

def _history(company: str) -> tuple[list[str], list[str]]:
    from .money import ledger
    from .strategist import ACTION

    with db.connect() as conn:
        ledger.ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT title, status FROM approvals WHERE action=? AND title LIKE ? ORDER BY id DESC LIMIT 30",
            (ACTION, f"[{company}]%"))]
    return ([r["title"] for r in rows if r["status"] == "pending"], [r["title"] for r in rows if r["status"] == "rejected"][:8])


def due(c: dict, today: str) -> bool:
    with db.connect() as conn:
        return db.kv_get(conn, f"company_day:{c['id']}") != today


ORDER = ("stay", "socialhouse", "snout", "offdefault", "sol")


def tick(units: int = 3) -> list[str]:
    """The 30-minute check: the companies work, then the CEOs' one message goes out when it's ready."""
    done = _work(units)
    try:
        sent = send_reports(_local_now())
    except Exception as e:  # noqa: BLE001 - a report must never break the check
        log.warning("The CEOs' message failed: %s", type(e).__name__)
        sent = ""
    return done + ([sent] if sent else [])


def _todo() -> list[dict]:
    return sorted((c for c in all() if c["id"] not in NOT_RUN and not c.get("paused")),
                  key=lambda c: ORDER.index(c["id"]) if c["id"] in ORDER else len(ORDER))


def _work(units: int) -> list[str]:
    """A few units of work per run. Officers work first (from 06:00 IST); a company's CEO
    reports once all its active officers are done (or from 12:00 regardless), StayEdge first."""
    from . import officers

    now = _local_now()
    if now.hour < 6:
        return []
    today, weekday = now.date().isoformat(), now.weekday()
    todo = _todo()
    done: list[str] = []
    for c in todo:  # every company's team exists before anyone works (a busy company used to starve the others)
        officers.seed(c["id"])
    for c in todo:
        for role in officers.active(c["id"]):
            if len(done) >= units:
                return done
            if officers.due(c["id"], role, today, weekday):
                try:
                    done.append(officers.run(c, role, today))
                except Exception as e:  # noqa: BLE001
                    log.warning("%s %s failed: %s", c["name"], role, e)
                    o = officers.get(c["id"], role)
                    o["at"] = today  # don't retry all day
                    officers.put(c["id"], role, o)
        for job_key, job in officers.queued_jobs(c["id"]):  # specialists: real web research for their officers
            if len(done) >= units:
                return done
            try:
                done.append(officers.run_specialist(c, job_key, job))
            except Exception as e:  # noqa: BLE001
                log.warning("%s specialist failed: %s", c["name"], e)
        waiting = [r for r in officers.active(c["id"]) if officers.due(c["id"], r, today, weekday)]
        waiting += [k for k, _ in officers.queued_jobs(c["id"])]
        if len(done) < units and due(c, today) and now.hour >= 9 and (not waiting or now.hour >= 12):
            with db.connect() as conn:
                db.kv_set(conn, f"company_day:{c['id']}", today)
            try:
                done.append(run_ceo(c, today, hold=True))
            except Exception as e:  # noqa: BLE001
                log.warning("CEO of %s failed: %s", c["name"], e)
        from . import board, client_room

        if len(done) < units and not due(c, today) and board.due(c, now.date()):  # the 1st: last month's report
            board.mark_sent(c, now.date())
            try:
                done.append(board.report(c, (now.date().replace(day=1) - timedelta(days=1)).strftime("%Y-%m")))
            except Exception as e:  # noqa: BLE001
                log.warning("Board report for %s failed: %s", c["name"], e)
        if len(done) < units and not due(c, today) and client_room.due(c, now):  # daily for StayEdge + Offdefault
            try:
                out = client_room.run(c)
                done.append(f"{c['name']}: client room, {len(out['top'])} clients")
            except Exception as e:  # noqa: BLE001
                log.warning("Client room for %s failed: %s", c["name"], e)
                client_room.mark(c)  # not again until tomorrow (a failing hunt must not retry every 30 minutes)
    return done


def _kb(c: dict) -> str:
    return (c.get("kb") or c.get("what") or "(nothing saved yet)")[:4000]


def kinds() -> list[str]:
    return ["draft", "agent", "owner"] + (["code"] if code_access() else [])


def run_ceo(c: dict, today: str, hold: bool = False) -> str:
    """One company's daily report. hold=True keeps it for the CEOs' one message (send_reports)."""
    from . import claims, pa, strategist
    from .money import ledger

    ctx = context(c)
    pending, skipped = _history(c["name"])
    projects = "; ".join(f"#{n} {p['what'][:120]}" for n, p in enumerate(c.get("projects") or [], 1)
                         if p.get("status") == "open") or "none yet"
    code = " | ".join(ctx.get("code") or []) or "no repo linked"
    code_fields = (',\n                          "what": "for code: the exact change (page, file, feature), max 500 chars",'
                   '\n                          "repo": "for code: one of the repos above"') if code_access() else ""
    from . import officers

    team = {r: officers.get(c["id"], r) for r in officers.active(c["id"])}
    officer_lines = "\n".join(f"- {r} ({officers.CATALOG[r]['title']}): {o.get('status') or 'no report today'}"
                               for r, o in team.items()) or "(no officers yet: you do everything yourself)"
    work = officers.work_log(c["id"], 6)
    if work:
        officer_lines += "\nTheir latest work: " + "; ".join(f"{w['role'].upper()}: {w['title']}" for w in work)
    props = officers.todays_proposals(c["id"], today)
    prop_lines = "\n".join(f"{n}. [{p.get('role', '?').upper()}] {p.get('title')} ({p.get('kind')}): {p.get('why', '')}"
                            for n, p in enumerate(props, 1)) or "(none)"
    wd = _local_now().weekday()
    weekly = ("IT IS MONDAY: set this week's target for each officer in week_plan." if wd == 0 else
              "IT IS FRIDAY: write the weekly review." if wd == 4 else "")
    plan = llm.ask_json(CEO.format(
        ceo=c.get("ceo", "the CEO"), name=c["name"], today=today, kb=_kb(c), goal=c.get("goal", "?"),
        current=c.get("current", "?"), target=c.get("target", "?"), unit=c.get("unit", ""), site=ctx.get("site"),
        code=code, projects=projects, log="; ".join(x["text"] for x in (c.get("log") or [])[-3:]) or "first day",
        notes=pa.notes_text() or "none", pending="; ".join(pending) or "none", skipped="; ".join(skipped) or "none",
        agents=", ".join(strategist.AGENTS), kinds="|".join(kinds()), code_fields=code_fields,
        officers=officer_lines, proposals=prop_lines, weekly=weekly), max_tokens=2200)
    status = str(plan.get("status") or "").strip()[:300]
    prios = [str(x).strip()[:120] for x in (plan.get("priorities") or []) if str(x).strip()][:3]
    facts = _kb(c) + "\n" + (pa.notes_text() or "")
    if claims.unproven(status, facts):  # and it must not come back tomorrow as his own note
        status += " (not confirmed by you)"
    if status:
        c["log"] = ((c.get("log") or []) + [{"at": today, "text": status, "priorities": prios}])[-14:]
        save(c)
    for a in (plan.get("assign") or [])[:5]:  # the CEO's orders land in the officers' inboxes
        to = officers.role_of(str((a or {}).get("to") or ""))
        if to in team and str(a.get("what") or "").strip():
            officers.tell(c["id"], to, str(a["what"]), f"CEO {c.get('ceo', '')}")
    week = plan.get("week_plan") if wd == 0 else None
    if isinstance(week, dict):
        for r, target in week.items():
            role = officers.role_of(str(r))
            if role in team and str(target).strip():
                o = officers.get(c["id"], role)
                o["week"] = str(target)[:200]
                officers.put(c["id"], role, o)
    review = str(plan.get("review") or "").strip()[:500] if wd == 4 else ""
    chosen = []
    for n in plan.get("pick") or []:
        if isinstance(n, int) and 0 < n <= len(props) and props[n - 1] not in chosen:
            chosen.append(props[n - 1])
    own = (plan.get("moves") or [])[:1 if props else 2]
    moves = []
    for m in (chosen[:3] + own)[:3]:
        pl = m.get("payload") or {}
        kind = m.get("kind")
        if kind not in kinds() or not m.get("title"):
            continue
        if kind == "code" and (pl.get("repo") not in (c.get("repos") or []) or not pl.get("what")):
            continue
        if kind == "agent" and pl.get("agent") not in strategist.AGENTS:
            continue
        if kind == "draft" and not pl.get("request"):
            continue
        who = f"{m['role'].upper()}: " if m.get("role") else ""
        title = f"[{c['name']}] {who}{str(m['title'])[:90]}"
        detail = str(m.get("why") or "")[:300]
        doubt = claims.unproven(f"{m['title']}\n{detail}", facts)
        detail = f"⚠️ Not confirmed by you: {doubt}. {detail}"[:400] if doubt else detail
        aid = ledger.queue_approval("diablo", strategist.ACTION, title, detail,
                                    {"kind": kind, "title": title, **pl, "company": c["id"], "role": m.get("role", "")})
        moves.append((aid, kind, who + str(m["title"])[:90], detail))
    if not status and not moves:
        return f"{c['name']}: no report"
    if hold:
        with db.connect() as conn:
            db.kv_set(conn, f"{REPORT}{today}:{c['id']}", json.dumps(
                {"name": c["name"], "ceo": c.get("ceo", "CEO"), "status": status, "prios": prios, "moves": moves,
                 "week": week if isinstance(week, dict) else {}, "review": review}, ensure_ascii=False))
    else:
        telegram.send(daily_message(c, status, prios, moves, team, week, review),
                      buttons=[[(f"\u2705 {n}", f"ap:{aid}"), (f"\u274c {n}", f"rj:{aid}")]
                               for n, (aid, *_rest) in enumerate(moves, 1)] or None)
    return f"{c['name']}: {status[:80]} ({len(moves)} moves)"


REPORT = "ceo_report:"  # one kv row per company and day until the message is out
LATEST_H = 13  # IST: the message goes out by now even when a company is still working


def send_reports(now: datetime) -> str:
    """All CEOs in one message: once a day, when the last one reported or at 13:00 IST. A report that comes in later
    (a new project makes a CEO look again) is a line in the evening message; its moves wait in /approvals."""
    from . import digest
    from .money import ledger

    today = now.date().isoformat()
    with db.connect() as conn:
        rows = [(k, json.loads(v)) for k, v in conn.execute(
            "SELECT key, value FROM kv WHERE substr(key, 1, ?)=? ORDER BY key", (len(REPORT), REPORT))]
        for k, _ in rows:
            if not k.startswith(f"{REPORT}{today}:"):  # yesterday's: old news
                conn.execute("DELETE FROM kv WHERE key=?", (k,))
        sent = db.kv_get(conn, "ceo_reports_sent") == today
    rank = [c["id"] for c in _todo()]
    rows = sorted(((k, r) for k, r in rows if k.startswith(f"{REPORT}{today}:")),
                  key=lambda x: rank.index(i) if (i := x[0].rsplit(":", 1)[1]) in rank else len(rank))
    if not rows or (not sent and now.hour < LATEST_H and any(due(c, today) for c in _todo())):
        return ""
    if sent:
        for k, r in rows:
            n = len(r["moves"])
            digest.note("evening", f"\U0001f3e2 {r['name']}: {r['status'][:160] or 'new moves'}"
                        + (f" ({n} move{'s' if n != 1 else ''} in /approvals)" if n else ""), key=f"ceo:{k.rsplit(':', 1)[1]}")
    else:
        with db.connect() as conn:  # first: if the send breaks half-way it must not go out twice (evening line instead)
            db.kv_set(conn, "ceo_reports_sent", today)
        waiting = {i["id"] for i in ledger.pending_approvals()}
        text, buttons = reports_message([r for _, r in rows], waiting)
        telegram.send(text, buttons=buttons or None)
    with db.connect() as conn:
        conn.executemany("DELETE FROM kv WHERE key=?", [(k,) for k, _ in rows])
    return f"CEO reports: {len(rows)} in " + ("the evening message" if sent else "one message")


def reports_message(reports: list[dict], waiting: set[int]) -> tuple[fmt.Html, list]:
    """Per company one line + its plan folded, then every move still waiting for him, numbered with its buttons."""
    e = fmt.esc
    out, moves = [f"<b>\U0001f3e2 Your {len(reports)} companies today</b>" if len(reports) > 1 else "<b>\U0001f3e2 Your company today</b>"], []
    for r in reports:
        out += ["", f"<b>{e(r['name'])}</b>: {e(r['status'] or 'no news')}"]
        plan = [f"\u2022 {x}" for x in r["prios"]]
        if r["week"]:
            plan += ["\U0001f5d3 This week"] + [f"\u2022 {str(k).upper()}: {str(t)[:120]}" for k, t in r["week"].items()]
        if r["review"]:
            plan.append(f"\U0001f4ca Week in review: {r['review']}")
        if plan:
            out.append(str(fmt.fold("", plan)))
        moves += [(m, r["name"]) for m in r["moves"] if m[0] in waiting]
    if moves:
        out += ["", "<b>Needs your tap</b>"]
    rows = []
    for n, ((aid, kind, title, why), name) in enumerate(moves, 1):
        doubt = " \u26a0\ufe0f <b>not confirmed by you</b>" if why.startswith("\u26a0") else ""
        out.append(f"{n}. {ICON.get(kind, '')} {e(name)}: {e(title)}{doubt}")
        if why:
            out.append(str(fmt.fold("", [why])))
        rows.append([(f"\u2705 {n}", f"ap:{aid}"), (f"\u274c {n}", f"rj:{aid}")])
    return fmt.Html("\n".join(out)), rows


ICON = {"draft": "\u270d\ufe0f", "agent": "\U0001f916", "owner": "\U0001f464", "code": "\U0001f4bb"}


def daily_message(c: dict, status: str, prios: list[str], moves: list, team: dict | None = None,
                  week: dict | None = None, review: str = "") -> fmt.Html:
    from . import officers

    e = fmt.esc
    out = [f"<b>\U0001f3e2 {e(c['name'])}</b> \u00b7 <i>{e(c.get('ceo', 'CEO'))}</i>", e(status)]
    if prios:
        out += ["", "<b>Today</b>", *(f"\u2022 {e(x)}" for x in prios)]
    if review:
        out += ["", "<b>\U0001f4ca Week in review</b>", e(review)]
    if isinstance(week, dict) and week:
        out += ["", "<b>\U0001f5d3 This week</b>", *(f"\u2022 {e(str(r).upper())}: {e(str(t)[:120])}" for r, t in week.items())]
    if team:
        out += ["", str(fmt.fold(f"The team ({len(team)})", [f"{officers.CATALOG[r]['title']}: {o.get('status') or '-'}"
                                                              for r, o in team.items()]))]
    if moves:
        out += ["", "<b>Needs your tap</b>"]
        for n, (_aid, kind, title, why) in enumerate(moves, 1):
            out.append(f"{n}. {ICON.get(kind, '')} {e(title)}")
            if why:
                out.append(str(fmt.fold("", [why])))
    return fmt.Html("\n".join(out))


def ask(name_and_text: str) -> str:
    """'/ceo StayEdge: what's blocking the first client?' -> that company's CEO answers."""
    from . import pa

    name, sep, text = name_and_text.partition(":")
    c = find(name.strip()) if sep else None
    if not c:  # "/ceo stayedge what's up" without a colon
        first, _, rest = name_and_text.strip().partition(" ")
        c, text = find(first), rest
    if not c or not text.strip():
        names = ", ".join(x["name"] for x in all() if x["id"] not in NOT_RUN)
        return f"Tell me like this: /ceo StayEdge: what's blocking the first client?\nCompanies: {names}"
    projects = "; ".join(p["what"][:100] for p in c.get("projects") or [] if p.get("status") == "open") or "none"
    out = llm.ask_json(ASK.format(ceo=c.get("ceo", "the CEO"), name=c["name"], kb=_kb(c), goal=c.get("goal", "?"),
                                  projects=projects, log="; ".join(x["text"] for x in (c.get("log") or [])[-3:]) or "none",
                                  notes=pa.notes_text() or "none", text=text.strip()[:1500]), max_tokens=900)
    reply = str(out.get("reply") or "I couldn't think that through just now; ask me again in a minute.").strip()
    if str(out.get("project") or "").strip():
        c.setdefault("projects", []).append({"what": str(out["project"])[:300], "status": "open",
                                             "at": datetime.now(timezone.utc).date().isoformat()})
        reply += f"\n\U0001f4cc Added project #{len(c['projects'])}: {str(out['project'])[:100]}"
    if str(out.get("remember") or "").strip():
        c["kb"] = (_kb(c) + "\n- " + str(out["remember"])[:300]).strip()
    save(c)
    return f"\U0001f3e2 {c['name']} \u00b7 {c.get('ceo', 'CEO')}\n{reply}"


def draft(company_id: str, title: str, request: str) -> str:
    """An approved 'draft' move: the CEO writes it now."""
    from . import pa

    c = find(company_id) or {"name": company_id, "ceo": "the CEO"}
    text = llm.ask(DRAFT.format(ceo=c.get("ceo", "the CEO"), name=c["name"], kb=_kb(c), notes=pa.notes_text() or "none",
                                title=title, request=request[:1500]), max_tokens=1500)
    return str(text or "").strip()[:3000]
