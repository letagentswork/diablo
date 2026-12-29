"""Tempest officers: the leadership team under each company's AI CEO (Phase 2 of the operating-system doc).

An officer is a charter (data in CATALOG), not code: what it owns, what it is judged on, its specialists
(Phase 3), and how often it works. Each company switches on the officers its stage needs (STARTING_TEAMS).

Per officer, per company, one kv row `officer:<company>:<role>` (rows merge safely when two runs save at once):
{"active", "status", "at", "inbox": [{"from", "what", "at"}], "week": "this week's target", "goals"}.
Work products: kv `co_work:<company>:<ts>` (last 60 per company). Today's proposals: kv `co_props:<company>:<day>`.

The day (companies.tick, 30-minute check): officers work first (from 06:00 IST), then the CEO reads every
officer's report and proposals and sends the owner ONE message with up to 3 moves to tap.
An officer may: do private work now (research, plan, draft: kept, shown to the CEO), propose one move for the
owner's tap (draft / agent / owner / code), and ask up to 2 other officers for something (their inbox).
"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone

from . import db, llm

log = logging.getLogger("diablo.officers")

CATALOG: dict[str, dict] = {
    "coo": {"title": "COO / Chief of Staff", "owns": "turning decisions into done work, processes and SOPs, vendors and "
            "white-label partners, deadlines", "judged": "tasks on time; blockers cleared within 48 h",
            "specialists": ["Project Manager", "SOP Writer", "Vendor Manager", "Quality Checker"], "cadence": "daily"},
    "cso": {"title": "CSO (Strategy)", "owns": "market, competitors, positioning, new lines of business, quarterly strategy",
            "judged": "share of approved bets that hit their target",
            "specialists": ["Market Researcher", "Competitor Watcher", "Trend Scout", "Opportunity Scorer"], "cadence": "weekly"},
    "cdo": {"title": "CDO (Data & Analytics)", "owns": "one source of truth for every number, dashboards, forecasts",
            "judged": "numbers in reports complete and checked",
            "specialists": ["Metrics Collector", "Dashboard Builder", "Forecaster"], "cadence": "weekly"},
    "cmo": {"title": "CMO (Marketing)", "owns": "demand, reach, brand awareness, channels, content plan, campaigns, SEO",
            "judged": "leads and followers per month; cost per lead",
            "specialists": ["Content Strategist", "Social Media Manager", "SEO Specialist", "Performance Marketer",
                            "Email Manager", "Influencer Manager", "PR Manager", "Community Manager"], "cadence": "daily"},
    "cco": {"title": "CCO (Creative)", "owns": "creative direction, every visual, deck and video, brand book consistency",
            "judged": "assets on time; zero off-brand assets",
            "specialists": ["Copywriter", "Designer", "Reel Maker", "Voice Artist", "Brand Guardian"], "cadence": "daily"},
    "cro": {"title": "CRO (Revenue & Sales)", "owns": "pipeline, offers, outreach, proposals, closing, the CRM",
            "judged": "qualified meetings, proposals sent, closed revenue",
            "specialists": ["Lead Researcher", "Lead Qualifier", "Outreach Writer", "Follow-up Agent", "Proposal Writer",
                            "Discovery Call Prep", "CRM Keeper", "Hormozi Offer Coach"], "cadence": "daily"},
    "cpo": {"title": "CPO (Product)", "owns": "what the company sells: services, packages, app features, the roadmap",
            "judged": "product shipped on plan; customer satisfaction",
            "specialists": ["Product Researcher", "Package Designer", "Roadmap Keeper", "UX Reviewer"], "cadence": "daily"},
    "customer": {"title": "Chief Customer Officer", "owns": "onboarding, delivery quality, retention, upsells, "
                 "testimonials, case studies", "judged": "retention, satisfaction, testimonials collected",
                 "specialists": ["Onboarding Agent", "Account Manager", "Support Agent", "Case Study Writer"], "cadence": "daily"},
    "partnerships": {"title": "Chief Partnerships Officer", "owns": "partners, affiliates, sponsors, white-label suppliers, "
                     "events", "judged": "partner revenue; active partners",
                     "specialists": ["Partner Scout", "Affiliate Manager", "Sponsorship Manager", "Event Planner"], "cadence": "daily"},
    "cfo": {"title": "CFO (Finance)", "owns": "budgets, cash flow, pricing economics, invoices, bookkeeping prep for the CA, "
            "forecasts", "judged": "runway; margin vs target; no missed dues",
            "specialists": ["Bookkeeper", "Invoice & Collections", "Budget Controller", "Pricing Analyst", "GST/Tax Calendar"],
            "cadence": "daily"},
    "fundraising": {"title": "Fundraising & Investor Relations", "owns": "grants, investors, pitch decks, data room, "
                    "investor updates", "judged": "applications submitted; money raised",
                    "specialists": ["Grant Finder", "Grant Writer", "Investor Researcher", "Pitch Deck Builder"], "cadence": "daily"},
    "cto": {"title": "CTO (Technology)", "owns": "website, app, automations, AI tools, the company's code and tool stack",
            "judged": "uptime; features shipped; bugs open",
            "specialists": ["Web Developer", "App Developer", "Automation Builder", "QA Tester", "Uptime Monitor"], "cadence": "daily"},
    "ciso": {"title": "CISO (Security & Privacy)", "owns": "account security, data protection, access, backups, leaked keys",
             "judged": "no leaks; access reviewed monthly",
             "specialists": ["Access Auditor", "Secret Scanner", "Backup Checker"], "cadence": "weekly"},
    "clo": {"title": "CLO (Legal & Compliance)", "owns": "registrations, contracts, policies, trademarks, filing deadlines "
            "(ROC, GST, TDS), platform rules", "judged": "zero missed filings; contracts reviewed before signing",
            "specialists": ["Contract Drafter", "Compliance Calendar", "Trademark Watcher", "Policy Writer"], "cadence": "weekly"},
    "chro": {"title": "CHRO (People)", "owns": "hiring, freelancers, offer letters, onboarding staff, payroll prep, culture",
             "judged": "roles filled on time; team retention",
             "specialists": ["Recruiter", "JD Writer", "Candidate Screener", "Onboarding Buddy"], "cadence": "weekly"},
    "risk": {"title": "Chief Risk Officer", "owns": "what could go wrong: dependencies, reputation, regulation, "
             "one-client concentration", "judged": "risks spotted before they hit",
             "specialists": ["Risk Register Keeper", "Reputation Monitor"], "cadence": "weekly"},
}

# Starting teams (approved doc). StayEdge and Social House run first; the rest are ready to switch on.
STARTING_TEAMS = {
    "stay": ["cro", "cmo", "cco", "customer", "cfo"],
    "socialhouse": ["cro", "cmo", "cco", "coo", "customer", "cfo"],
    "offdefault": ["cro", "cmo", "cpo", "cto", "cfo"],
    "snout": ["fundraising", "cfo", "cpo", "cmo", "partnerships", "clo"],
    "sol": ["cfo", "clo", "fundraising"],
}
LIVE_FIRST = ("stay", "socialhouse")

ROLE_WORDS = {"marketing": "cmo", "creative": "cco", "sales": "cro", "revenue": "cro", "finance": "cfo",
              "product": "cpo", "customer": "customer", "customers": "customer", "success": "customer",
              "tech": "cto", "technology": "cto", "legal": "clo", "people": "chro", "hr": "chro", "strategy": "cso",
              "data": "cdo", "security": "ciso", "partners": "partnerships", "partnerships": "partnerships",
              "funding": "fundraising", "fundraising": "fundraising", "grants": "fundraising", "ops": "coo",
              "operations": "coo", "risk": "risk"}

PROMPT = """You are the {title} of {company}, working for its AI CEO {ceo} in Tempest (the owner's group of AI-run
companies, led by Diablo). Budget: $0 (free tools only). Today is {today}.

YOU OWN: {owns}. YOU ARE JUDGED ON: {judged}.
YOUR SPECIALISTS: {specialists}.
YOUR PLAYBOOKS (Tempest's shared skills; follow their method):
{playbooks}

WHAT THE COMPANY KNOWS:
{kb}

COMPANY GOAL: {goal}. THIS WEEK'S TARGET FOR YOU: {week}
OPEN PROJECTS: {projects}
YOUR LAST STATUS: {last}
REQUESTS TO YOU FROM OTHER OFFICERS / THE CEO / THE OWNER: {inbox}
TEAM'S RECENT WORK: {recent}
YOUR SPECIALISTS' LATEST RESULTS: {spec_results}
THE OWNER'S STANDING INSTRUCTIONS: {notes}
OTHER OFFICERS YOU CAN ASK: {others}

Do today's most useful piece of your job. Return JSON only:
{{"status": "one plain line: what you did / where your area stands",
  "work": {{"title": "what you produced now", "output": "the actual work: research findings, a plan, a list, or a
           draft, ready to use, max 1500 chars; [placeholders] for unknowns"}} or null,
  "proposal": {{"title": "max 80 chars", "why": "expected win, max 160 chars", "kind": "{kinds}",
               "payload": {{"request": "for draft: what to write", "agent": "for agent: one of {agents}",
                            "steps": ["for owner: things only he can do"]{code_fields}}}}} or null,
  "requests": [{{"to": "one of the other officers' ids", "what": "what you need from them, by when"}}],
  "delegate": [{{"specialist": "one of YOUR SPECIALISTS", "task": "exactly what to find out or produce",
                "search": ["1-3 web searches they should run, or []"]}}]}}
Rules: answer the requests in your inbox first. Anything that needs real facts from the web (leads, prices,
competitors, grants, trends) goes to a specialist with searches; never present guesses as research. At most 2
requests and 2 delegations. Private work is fine; anything public, any money, any contact
with a person goes in "proposal" for the owner's tap. Never invent clients, numbers or results. Say something is
signed, agreed, paid or live only when WHAT THE COMPANY KNOWS says it. Finding and messaging clients already runs through the
owner's lead cards (/lead): never propose approving outreach, reviewing leads or writing cold messages. Never write a
reference number, application id, deadline, amount or deck figure you were not given: use [placeholders]. At most 2
requests."""


def key(company: str, role: str) -> str:
    return f"officer:{company}:{role}"


def get(company: str, role: str) -> dict:
    with db.connect() as conn:
        raw = db.kv_get(conn, key(company, role))
    if raw:
        return json.loads(raw)
    return {"active": False, "inbox": []}


def put(company: str, role: str, o: dict) -> dict:
    with db.connect() as conn:
        db.kv_set(conn, key(company, role), json.dumps(o, ensure_ascii=False))
    return o


def team(company: str) -> dict[str, dict]:
    """Every officer row this company has (active or not)."""
    with db.connect() as conn:
        rows = conn.execute("SELECT key, value FROM kv WHERE key LIKE ?", (f"officer:{company}:%",)).fetchall()
    return {k.rsplit(":", 1)[1]: json.loads(v) for k, v in rows}


def active(company: str) -> list[str]:
    return [r for r, o in team(company).items() if o.get("active") and r in CATALOG]


def seed(company: str) -> list[str]:
    """Create the starting team once (live for StayEdge/Social House, ready-but-off for the others)."""
    have = team(company)
    made = []
    for role in STARTING_TEAMS.get(company, []):
        if role not in have:
            put(company, role, {"active": company in LIVE_FIRST, "inbox": [], "status": "", "at": ""})
            made.append(role)
    return made


def role_of(word: str) -> str | None:
    w = word.strip().lower().replace("-", " ").split()
    for t in w:
        if t in CATALOG:
            return t
        if t in ROLE_WORDS:
            return ROLE_WORDS[t]
    return None


def switch(company: str, role: str, on: bool) -> None:
    o = get(company, role)
    o["active"] = on
    o.setdefault("inbox", [])
    put(company, role, o)


def tell(company: str, role: str, what: str, sender: str) -> None:
    o = get(company, role)
    o.setdefault("inbox", []).append({"from": sender, "what": what[:400],
                                      "at": datetime.now(timezone.utc).isoformat(timespec="minutes")})
    o["inbox"] = o["inbox"][-8:]
    put(company, role, o)


def work_log(company: str, limit: int = 6) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT value FROM kv WHERE key LIKE ? ORDER BY key DESC LIMIT ?",
                            (f"co_work:{company}:%", limit)).fetchall()
    return [json.loads(v) for (v,) in rows]


def _save_work(company: str, role: str, title: str, output: str, specialist: str = "", sources=None) -> None:
    now = datetime.now(timezone.utc)
    with db.connect() as conn:
        db.kv_set(conn, f"co_work:{company}:{now.strftime('%Y%m%d%H%M%S%f')}",
                  json.dumps({"role": role, "title": title[:120], "output": output[:2500],
                              "at": now.isoformat(timespec="minutes"),
                              **({"specialist": specialist} if specialist else {}),
                              **({"sources": sources[:8]} if sources else {})}, ensure_ascii=False))
        old = conn.execute("SELECT key FROM kv WHERE key LIKE ? ORDER BY key DESC LIMIT -1 OFFSET 60",
                           (f"co_work:{company}:%",)).fetchall()
        for (k,) in old:
            conn.execute("DELETE FROM kv WHERE key=?", (k,))


def props_key(company: str, day: str) -> str:
    return f"co_props:{company}:{day}"


def todays_proposals(company: str, day: str) -> list[dict]:
    with db.connect() as conn:
        return json.loads(db.kv_get(conn, props_key(company, day)) or "[]")


def due(company: str, role: str, today: str, weekday: int) -> bool:
    o = get(company, role)
    if not o.get("active") or o.get("at") == today:
        return False
    if CATALOG[role]["cadence"] == "weekly" and weekday != 0 and not o.get("inbox"):
        return bool(not o.get("at"))  # weekly roles: Mondays, their first day, or when someone asked them
    return True


def run(c: dict, role: str, today: str) -> str:
    """One officer's working session for today."""
    from . import claims, companies, knowledge, pa, strategist

    spec = CATALOG[role]
    o = get(c["id"], role)
    others = [r for r in active(c["id"]) if r != role]
    projects = "; ".join(p["what"][:100] for p in c.get("projects") or [] if p.get("status") == "open") or "none"
    recent = "; ".join(f"{w['role'].upper()}: {w['title']}" for w in work_log(c["id"], 5)) or "none yet"
    mine = [w for w in work_log(c["id"], 20) if w["role"] == role and w.get("specialist")][:2]
    spec_results = "\n".join(f"- {w['specialist']}: {w['title']}: {w['output'][:700]}" for w in mine) or "none yet"
    code_fields = (',\n                            "what": "for code: the change", "repo": "for code: a company repo"'
                   if companies.code_access() and c.get("repos") else "")
    out = llm.ask_json(PROMPT.format(
        title=spec["title"], company=c["name"], ceo=c.get("ceo", "the CEO"), today=today, owns=spec["owns"],
        playbooks=knowledge.for_role(role),
        judged=spec["judged"], specialists=", ".join(spec["specialists"]), kb=companies._kb(c),
        goal=c.get("goal", "?"), week=o.get("week") or "not set yet", projects=projects,
        last=o.get("status") or "first day", inbox="; ".join(f"{m['from']}: {m['what']}" for m in o.get("inbox") or [])
        or "none", recent=recent, spec_results=spec_results, notes=pa.notes_text() or "none",
        others=", ".join(f"{r} ({CATALOG[r]['title']})" for r in others) or "none",
        kinds="|".join(companies.kinds()), agents=", ".join(strategist.AGENTS), code_fields=code_fields), max_tokens=2000)
    o["status"] = str(out.get("status") or "").strip()[:240]
    if claims.unproven(o["status"], companies._kb(c) + "\n" + (pa.notes_text() or "")):
        o["status"] += " (not confirmed by the owner)"
    o["at"] = today
    o["inbox"] = []  # answered
    put(c["id"], role, o)
    w = out.get("work") or {}
    if isinstance(w, dict) and str(w.get("output") or "").strip():
        _save_work(c["id"], role, str(w.get("title") or "Work"), str(w["output"]))
    p = out.get("proposal")
    if isinstance(p, dict) and p.get("title") and p.get("kind") in companies.kinds():
        with db.connect() as conn:
            props = json.loads(db.kv_get(conn, props_key(c["id"], today)) or "[]")
            db.kv_set(conn, props_key(c["id"], today), json.dumps(props + [{**p, "role": role}], ensure_ascii=False))
    for d in (out.get("delegate") or [])[:2]:
        if isinstance(d, dict) and str(d.get("task") or "").strip():
            delegate(c["id"], role, str(d.get("specialist") or ""), str(d["task"]),
                     [str(q) for q in (d.get("search") or []) if str(q).strip()][:3], today)
    for r in (out.get("requests") or [])[:2]:
        to = role_of(str((r or {}).get("to") or ""))
        if to and to != role and to in active(c["id"]) and str(r.get("what") or "").strip():
            tell(c["id"], to, str(r["what"]), spec["title"])
    return f"{c['name']} {role.upper()}: {o['status'][:70]}"


def team_text(c: dict) -> list[str]:
    """Lines for /company <name>: each officer, on/off, latest status."""
    rows = []
    for role, o in sorted(team(c["id"]).items(), key=lambda x: (not x[1].get("active"), x[0])):
        if role not in CATALOG:
            continue
        mark = "\U0001f7e2" if o.get("active") else "⚪"
        rows.append(f"{mark} {CATALOG[role]['title']}" + (f": {o['status'][:110]}" if o.get("status") else ""))
    return rows


def command(arg: str) -> str:
    """/officer StayEdge · /officer StayEdge on cto · /officer StayEdge off cmo · /officer StayEdge cmo: <task>"""
    from . import companies

    arg = arg.strip()
    head, sep, task = arg.partition(":")
    words = head.split()
    c, rest = None, []
    for n in range(len(words), 0, -1):  # longest company name first ("Social House cmo")
        c = companies.find(" ".join(words[:n]))
        if c:
            rest = words[n:]
            break
    if not c:
        return ("Tell me like this:\n/officer StayEdge (see the team)\n/officer StayEdge on cto (switch one on)\n"
                "/officer StayEdge cmo: plan 12 posts for December")
    if sep and rest:
        role = role_of(" ".join(rest))
        if not role or not task.strip():
            return f"Which officer? One of: {', '.join(CATALOG)}"
        if role not in active(c["id"]):
            return f"{c['name']} has no active {CATALOG[role]['title']}. Switch it on: /officer {c['name']} on {role}"
        tell(c["id"], role, task.strip(), "Owner")
        return f"\U0001f4e8 {c['name']} {CATALOG[role]['title']} has it; it works on it at its next session (within the day)."
    if len(rest) >= 2 and rest[0].lower() in ("on", "off"):
        role = role_of(" ".join(rest[1:]))
        if not role:
            return f"Which officer? One of: {', '.join(CATALOG)}"
        switch(c["id"], role, rest[0].lower() == "on")
        state = "on: it starts at the next check" if rest[0].lower() == "on" else "off"
        return f"{CATALOG[role]['title']} at {c['name']} is {state}."
    lines = team_text(c)
    return (f"\U0001f465 {c['name']} team (CEO {c.get('ceo', '?')})\n" + ("\n".join(lines) or "No officers yet.")
            + f"\n\nAvailable: {', '.join(r for r in CATALOG if r not in team(c['id']))}")


# ---------------------------------------------------------------- specialists (Phase 3)

SPEC_PROMPT = """You are {specialist}, a specialist in the {title}'s team at {company} (Tempest, the owner's group of
AI-run companies; budget $0). Your officer asked: {task}

WHAT THE COMPANY KNOWS:
{kb}

WEB RESEARCH YOU RAN (numbered sources; may be empty or noisy):
{research}

Do the task. Use ONLY facts from the research above or the company knowledge; mark anything else as an
assumption. Cite sources as [n]. If the research found nothing useful, say so plainly and suggest better searches.
Return JSON only: {{"title": "what you produced, max 80 chars", "output": "the result, ready to use, max 2200 chars",
"sources": [numbers of the sources you used]}}"""

MAX_SPEC_PER_DAY = 4


def delegate(company: str, role: str, specialist: str, task: str, search: list[str], day: str) -> bool:
    """An officer hands a job to one of its specialists (queued; runs before the CEO's report)."""
    names = CATALOG.get(role, {}).get("specialists", [])
    spec = next((n for n in names if n.lower() == specialist.strip().lower()), names[0] if names else "Specialist")
    with db.connect() as conn:
        today_jobs = conn.execute("SELECT COUNT(*) FROM kv WHERE key LIKE ? AND value LIKE ?",
                                  (f"spec_job:{company}:%", f'%"day": "{day}"%')).fetchone()[0]
        if today_jobs >= MAX_SPEC_PER_DAY:
            return False
        now = datetime.now(timezone.utc).strftime("%Y%m%d%H%M%S%f")
        db.kv_set(conn, f"spec_job:{company}:{now}", json.dumps(
            {"role": role, "specialist": spec, "task": task[:600], "search": search, "day": day, "status": "queued"},
            ensure_ascii=False))
    return True


def queued_jobs(company: str) -> list[tuple[str, dict]]:
    with db.connect() as conn:
        rows = conn.execute("SELECT key, value FROM kv WHERE key LIKE ? ORDER BY key", (f"spec_job:{company}:%",)).fetchall()
    return [(k, j) for k, j in ((k, json.loads(v)) for k, v in rows) if j.get("status") == "queued"]


def run_specialist(c: dict, job_key: str, job: dict) -> str:
    """Searches the web (free tools), then writes the result for its officer."""
    from . import companies, webtools

    with db.connect() as conn:  # claim it first: a failure never loops
        db.kv_set(conn, job_key, json.dumps({**job, "status": "done"}, ensure_ascii=False))
    research = webtools.research(job.get("search") or []) if job.get("search") else "(no searches asked for)"
    urls = re.findall(r"^\[(\d+)\] .*? - (https?://\S+)", research, re.M)
    out = llm.ask_json(SPEC_PROMPT.format(specialist=job["specialist"], title=CATALOG[job["role"]]["title"],
                                          company=c["name"], task=job["task"], kb=companies._kb(c)[:2500],
                                          research=research[:9000]), max_tokens=2200)
    used = {str(n) for n in (out.get("sources") or [])}
    sources = [u for n, u in urls if n in used] or [u for _, u in urls[:3]]
    title = str(out.get("title") or job["task"][:80])
    _save_work(c["id"], job["role"], title, str(out.get("output") or "(nothing found)"), job["specialist"], sources)
    tell(c["id"], job["role"], f"{job['specialist']} finished: {title} (see your specialists' results)", job["specialist"])
    return f"{c['name']} {job['specialist']}: {title[:60]}"


# ---------------------------------------------------------------- Tempest HQ (the 3D office per company island)

def ceo_key(c: dict) -> str:
    return "".join(ch for ch in str(c.get("ceo") or c["id"]).lower() if ch.isalnum())


def office_agents(today: str | None = None) -> tuple[list[dict], list[dict]]:
    """Every company's CEO and officers as HQ agents (keys: '<ceo>' and '<company>-<role>'), plus the officers'
    requests to each other as message links (the robots walk them across the office). Only titles and one-line
    statuses; never the knowledge base or work contents."""
    from . import companies
    from .money import ledger
    from .strategist import ACTION

    today = today or companies._local_now().date().isoformat()
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        pending = [dict(r) for r in conn.execute(
            "SELECT id, title, created_at FROM approvals WHERE action=? AND status='pending'", (ACTION,))]
    agents, links = [], []

    def base(key, name, role, status, task, built=True):
        return {"key": key, "name": name, "role": role, "status": status, "task": task[:140], "built": built,
                "approvals": [], "goals": [], "counts": {"sent": 0, "received": 0, "open": 0, "approvals": 0,
                                                         "goals_open": 0, "goals_hit": 0}}

    for c in companies.all():
        if c["id"] in companies.NOT_RUN:
            continue
        log_ = (c.get("log") or [{}])[-1]
        ceo = base(ceo_key(c), c.get("ceo", "CEO"), f"CEO of {c['name']}: {c.get('goal', '')}",
                   "working" if log_.get("at") == today else "idle", log_.get("text") or c.get("goal", ""))
        ceo["company"] = c["id"]
        agents.append(ceo)
        team_rows = team(c["id"])
        by_role = {}
        for role in [r for r in CATALOG if r in team_rows]:
            o = team_rows[role]
            a = base(f"{c['id']}-{role}", f"{c['name']} {role.upper() if len(role) <= 3 else CATALOG[role]['title'].split(' (')[0]}",
                     CATALOG[role]["title"], "working" if o.get("active") and o.get("at") == today else "idle",
                     o.get("status") or ("Switched off" if not o.get("active") else "Starting at the next check"),
                     built=bool(o.get("active")))
            a["company"], a["officer"] = c["id"], role
            a["counts"]["received"] = len(o.get("inbox") or [])
            by_role[role] = a
            agents.append(a)
            for n, m in enumerate(o.get("inbox") or []):
                sender = role_of(str(m.get("from") or ""))
                frm = f"{c['id']}-{sender}" if sender in team_rows else ceo["key"]
                links.append({"id": f"{c['id']}-{role}-{n}-{m.get('at', '')}", "from": frm, "to": a["key"],
                              "kind": "request", "at": m.get("at")})
        for p in pending:  # "[StayEdge] CRO: Follow-up ..." -> on the CRO's desk, else the CEO's
            if not str(p["title"]).startswith(f"[{c['name']}]"):
                continue
            rest = str(p["title"])[len(c["name"]) + 3:]
            who = by_role.get(role_of(rest.split(":")[0]) or "") if ":" in rest[:16] else None
            (who or ceo)["approvals"].append({"id": p["id"], "title": rest[:120], "at": p.get("created_at")})
    for a in agents:
        a["counts"]["approvals"] = len(a["approvals"])
    return agents, links
