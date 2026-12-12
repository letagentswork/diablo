"""Agent factory: Diablo hires new sub-agents at runtime, each only after the owner's approval.

A custom agent is DATA, not code: one row in `custom_agents` (name, role, goal, instructions, schedule, tools).
`CustomAgent` runs any row with the full agent contract. On its schedule it reads its context (its weekly goals,
its inbox, the read-only data its tools grant) and makes ONE llm.ask_json call that returns actions. Only the
whitelisted action types below are executed; anything else is rejected and counted:

    post          bus message to a team agent / custom agent / "diablo" (through orchestrator.send guardrails)
    goal_progress update one of ITS OWN goals this week
    approval      ledger.queue_approval (anything public, money or contact goes to the owner's digest)
    make_reel     ask Diablo for a reel (orchestrator's queue + daily cap)
    note          write a finding to its own notes
    query         run a NAMED, pre-written read-only query its tools allow (never SQL from the LLM)
    research      llm.grounded web research (only with the 'research' tool; counts as an LLM call)

No shell, no network besides `research`, no direct posting or sending. Budgets: per-agent LLM calls per day
(settings factory.max_llm_calls_per_agent_day, default 2) on top of the orchestrator's daily team cap.
"""
from __future__ import annotations

import json
import logging
import re

from .. import bus, db, llm
from ..config import settings
from ..money import ledger
from . import orchestrator as orch

log = logging.getLogger("diablo.factory")

SCHEDULES = ("daily", "weekly", "every_tick")
TOOLS = {"reels": "recent reels and their status", "insights": "posted reels with views/saves/shares",
         "revenue": "this week's revenue by source", "leads": "open leads (no contact details)",
         "calendar": "the content calendar from today", "research": "Google-grounded web research (1 LLM call)"}
ACTIONS = ("post", "goal_progress", "approval", "make_reel", "note", "query", "research")
MAX_ACTIONS = 8
CAR_NAMES = ["Jesko", "Regera", "Agera", "Aventador", "Murcielago", "Gallardo", "Stratos", "Mistral", "Sesto",
             "Evija", "Nevera", "Daytona", "Valhalla", "Speedtail", "Revuelto", "Sian", "Tuatara", "Battista",
             "Countach", "Miura2", "Elva", "Purosangue"]
RESERVED = {"diablo", "owner", "huracan", "senna", "testarossa", "ultima", "carrera", "chiron", "miura", "enzo", "valkyrie",
            "veyron", "zonda", "huayra", "monza", "countach"}

# Owner, 12 Dec 2026: "check diablo if he is creating agents like this [quality control], if not, give him instruction
# on how to create useful agents". In 12 days Diablo hired one agent (a weekly transcript curator) and never a QC.
HIRING_RULES = """How to hire a USEFUL agent (all must be true, else don't hire):
1. It fixes a real gap on the path to money: followers, leads/clients, quality of what we publish, or revenue.
   Name the gap with today's evidence (a number, a failure, a complaint from the owner).
2. No current agent already owns that job (check the team list; if one does, give that agent a goal instead).
3. Every run it produces one concrete thing someone uses: a checked draft, a list, a fix, a decision for the owner,
   a message to a teammate with the data it needs. Never "monitor", "analyse" or "curate" with no output.
4. Its goal is a number it can move in a week (e.g. "0 editing errors reach the owner", "10 qualified leads").
5. It knows what it must NOT do: post, send, spend, contact people, or redo another agent's job.
Good hires: quality control on everything public (redo before the owner sees it), a reply-drafter for comments and
DMs, a follow-up chaser for leads who went quiet. Bad hires: curators, trackers, "strategy" agents with no output."""

SCHEMA = """
CREATE TABLE IF NOT EXISTS custom_agents (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    name         TEXT NOT NULL UNIQUE,      -- car-themed display name, e.g. Jesko
    role         TEXT NOT NULL,
    goal         TEXT,
    instructions TEXT,
    schedule     TEXT NOT NULL DEFAULT 'daily',   -- daily | weekly | every_tick
    tools        TEXT NOT NULL DEFAULT '[]',      -- JSON list from TOOLS
    status       TEXT NOT NULL DEFAULT 'proposed', -- proposed | active | paused | retired
    created_by   TEXT,
    created_at   TEXT,
    stats        TEXT DEFAULT '{}',
    updated_at   TEXT
);
CREATE TABLE IF NOT EXISTS custom_notes (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    agent  TEXT NOT NULL,                   -- lower-case agent key
    kind   TEXT NOT NULL,                   -- note | inbox | query | research | rejected
    text   TEXT,
    data   TEXT,
    done   INTEGER DEFAULT 0,
    at     TEXT
);
"""

# Named read-only queries: (tool, sql, args builder). The LLM can only pick a name.
QUERIES: dict[str, tuple[str, str]] = {
    "recent_reels": ("reels", "SELECT id, keyword, status, posted_at FROM reels ORDER BY id DESC LIMIT 10"),
    "top_reels": ("insights", "SELECT id, keyword, insights_json FROM reels WHERE status='posted' "
                              "AND insights_json IS NOT NULL ORDER BY posted_at DESC LIMIT 20"),
    "revenue_week": ("revenue", "SELECT source, kind, currency, ROUND(SUM(amount), 2) AS amount FROM revenue "
                                "WHERE at>=:since GROUP BY source, kind, currency"),
    "open_leads": ("leads", "SELECT id, agent, kind, company, stage, score, value, currency FROM leads "
                            "WHERE stage NOT IN ('won','lost') ORDER BY id DESC LIMIT 10"),
    "calendar_week": ("calendar", "SELECT date, slot_time, format, topic, status FROM calendar WHERE date>=:today "
                                  "ORDER BY date, slot_time LIMIT 20"),
}


def opts() -> dict:
    return {"max_llm_calls_per_agent_day": 2, **((settings() or {}).get("factory") or {})}


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)


def _loads(raw, default):
    try:
        return json.loads(raw) if raw else default
    except ValueError:
        return default


def run_query(name: str) -> list[dict]:
    """Run one named read-only query. Unknown names raise KeyError; a missing table gives []."""
    _tool, sql = QUERIES[name]
    args = {"since": orch._week_start(), "today": orch._today().isoformat()}
    try:
        with db.connect() as conn:
            rows = [dict(r) for r in conn.execute(sql, {k: v for k, v in args.items() if f":{k}" in sql})]
    except Exception:  # noqa: BLE001 - table not created yet
        return []
    if name == "top_reels":
        out = []
        for r in rows:
            ins = _loads(r.pop("insights_json"), {})
            out.append({**r, **{k: ins.get(k) for k in ("views", "reach", "saved", "shares", "comments")}})
        rows = sorted(out, key=lambda x: -(x.get("views") or 0))[:10]
    return rows


# ---------------------------------------------------------------- the runner

class CustomAgent:
    """Generic agent driven by its custom_agents row; implements the full agent contract."""

    def __init__(self, row: dict):
        self.row = dict(row)
        self.NAME = self.row["name"]
        self.ROLE = self.row["role"]
        self.key = self.NAME.lower()

    # --- helpers
    @property
    def tools(self) -> list[str]:
        return [t for t in _loads(self.row.get("tools"), []) if t in TOOLS]

    def _stats(self) -> dict:
        with db.connect() as conn:
            ensure_tables(conn)
            r = conn.execute("SELECT stats FROM custom_agents WHERE id=?", (self.row["id"],)).fetchone()
        return _loads(r["stats"] if r else None, {})

    def _save_stats(self, st: dict) -> None:
        with db.connect() as conn:
            conn.execute("UPDATE custom_agents SET stats=?, updated_at=? WHERE id=?",
                         (json.dumps(st), db.now(), self.row["id"]))

    def _note(self, kind: str, text: str, data=None, done: int = 0) -> int:
        with db.connect() as conn:
            ensure_tables(conn)
            return conn.execute("INSERT INTO custom_notes (agent, kind, text, data, done, at) VALUES (?,?,?,?,?,?)",
                                (self.key, kind, str(text)[:2000], json.dumps(data) if data is not None else None,
                                 done, db.now())).lastrowid

    def notes(self, kind: str | None = None, open_only: bool = False, limit: int = 20) -> list[dict]:
        sql = "SELECT * FROM custom_notes WHERE agent=?" + (" AND kind=?" if kind else "") + (" AND done=0" if open_only else "")
        args = (self.key, kind) if kind else (self.key,)
        with db.connect() as conn:
            ensure_tables(conn)
            return [dict(r) for r in conn.execute(sql + " ORDER BY id DESC LIMIT ?", (*args, limit))]

    def due(self) -> bool:
        sched, last = self.row.get("schedule") or "daily", self._stats().get("last_run")
        if sched == "every_tick" or not last:
            return True
        if sched == "weekly":
            return self._stats().get("last_week") != orch.week_id()
        return last[:10] < orch._today().isoformat()

    # --- contract
    def tick(self) -> list[str]:
        if self.row.get("status") != "active" or not self.due():
            return []
        return self.run()

    def context(self) -> dict:
        week = orch.week_id()
        ctx = {"goals": [{k: g[k] for k in ("id", "goal", "metric", "target", "current", "status")}
                         for g in bus.goals_for(self.key, week)],
               "inbox": [_loads(n["data"], {}) for n in reversed(self.notes("inbox", open_only=True, limit=10))],
               "recent_notes": [n["text"] for n in self.notes("note", limit=5)],
               "data": {}}
        for name, (tool, _sql) in QUERIES.items():
            if tool in self.tools:
                ctx["data"][name] = run_query(name)
        return ctx

    def _prompt(self, ctx: dict) -> str:
        r = self.row
        team = ", ".join(sorted((set(orch.roster()) | {"diablo"}) - {self.key}))
        queries = [q for q, (t, _s) in QUERIES.items() if t in self.tools]
        return (
            f"You are {self.NAME}, a sub-agent of Diablo (CEO agent of the Instagram account Let Agents Work, "
            f"AI agents & workflows). Role: {r['role']}\nYour standing goal: {r.get('goal') or ''}\n"
            f"Instructions from the owner: {r.get('instructions') or ''}\n"
            f"Context: {json.dumps(ctx, ensure_ascii=False, default=str)[:6000]}\n"
            f"Team you can message: {team}\n"
            "You cannot post publicly, send emails/DMs, spend money or run code. Choose up to 8 actions from:\n"
            '- {"type":"post","to":"<team name>","subject":"short ask","body":"...","payload":{},"kind":"request|fyi",'
            '"reply_to":<inbox message id or null>}\n'
            '- {"type":"goal_progress","goal_id":<id of YOUR goal>,"current":<number>,"status":"open|hit"}\n'
            '- {"type":"approval","title":"one line for the owner","detail":"what and why","payload":{}} '
            "(anything public, money or contacting a person)\n"
            '- {"type":"make_reel","topic":"..."}\n- {"type":"note","text":"finding"}\n'
            f'- {{"type":"query","name":"one of {queries}"}}\n'
            + ('- {"type":"research","q":"web question"}\n' if "research" in self.tools else "")
            + 'Return JSON {"actions":[...],"summary":"one line"}')

    def run(self) -> list[str]:
        st = self._stats()
        st["last_run"], st["last_week"] = db.now(), orch.week_id()
        if not orch.spend_llm(self.key, int(opts()["max_llm_calls_per_agent_day"])):
            st["skipped_budget"] = st.get("skipped_budget", 0) + 1
            self._save_stats(st)
            return [f"{self.NAME}: LLM budget used for today, next run tomorrow"]
        ctx = self.context()
        try:
            out = llm.ask_json(self._prompt(ctx), tier="fast", max_tokens=1500) or {}
        except Exception as e:  # noqa: BLE001
            st["llm_errors"] = st.get("llm_errors", 0) + 1
            self._save_stats(st)
            return [f"{self.NAME}: model unavailable ({type(e).__name__})"]
        actions = out.get("actions") if isinstance(out, dict) else out
        done, rejected = self.execute(actions if isinstance(actions, list) else [])
        with db.connect() as conn:
            conn.execute("UPDATE custom_notes SET done=1 WHERE agent=? AND kind='inbox' AND done=0", (self.key,))
        st = {**self._stats(), "last_run": st["last_run"], "last_week": st["last_week"],
              "runs": st.get("runs", 0) + 1, "actions": st.get("actions", 0) + done,
              "rejected": st.get("rejected", 0) + rejected, "last_actions": done, "last_rejected": rejected,
              "last_summary": str(out.get("summary") or "")[:200] if isinstance(out, dict) else ""}
        self._save_stats(st)
        return [f"{self.NAME}: {done} action{'s' if done != 1 else ''}" + (f", {rejected} rejected" if rejected else "")]

    def execute(self, actions: list) -> tuple[int, int]:
        """Run whitelisted actions only. Returns (done, rejected)."""
        done = rejected = 0
        for a in actions[:MAX_ACTIONS]:
            try:
                ok = self._do(a) if isinstance(a, dict) and a.get("type") in ACTIONS else False
            except Exception as e:  # noqa: BLE001
                log.warning("%s action failed: %s", self.NAME, e)
                ok = False
            if ok:
                done += 1
            else:
                rejected += 1
                self._note("rejected", json.dumps(a, default=str)[:500], done=1)
        rejected += max(0, len(actions) - MAX_ACTIONS)
        return done, rejected

    def _do(self, a: dict) -> bool:
        t = a["type"]
        if t == "post":
            to = str(a.get("to") or "").lower()
            valid = (set(orch.roster()) | {"diablo"}) - {self.key}
            kind = a.get("kind") if a.get("kind") in ("request", "fyi", "reply") else "request"
            if to not in valid or not a.get("subject"):
                return False
            parent = a.get("reply_to") if isinstance(a.get("reply_to"), int) else None
            payload = a.get("payload") if isinstance(a.get("payload"), dict) else {}
            return bool(orch.send(self.key, to, str(a["subject"])[:150], str(a.get("body") or "")[:1500],
                                  payload, kind=kind, parent_id=parent))
        if t == "goal_progress":
            own = {g["id"] for g in bus.goals_for(self.key, orch.week_id())}
            gid = a.get("goal_id")
            if gid not in own:
                return False
            cur = float(a["current"]) if isinstance(a.get("current"), (int, float)) else None
            status = a.get("status") if a.get("status") in ("open", "hit") else None
            bus.update_goal(gid, current=cur, status=status)
            return cur is not None or status is not None
        if t == "approval":
            if not a.get("title"):
                return False
            ledger.queue_approval(self.key, "factory.custom_approved", f"[{self.NAME}] {str(a['title'])[:140]}",
                                  str(a.get("detail") or "")[:3000],
                                  {"agent": self.key, "title": str(a["title"])[:140],
                                   "data": a.get("payload") if isinstance(a.get("payload"), dict) else {}})
            return True
        if t == "make_reel":
            topic = str(a.get("topic") or "").strip()
            return bool(topic) and bool(orch.send(self.key, "diablo", "make reel", topic, {"topic": topic[:300]}))
        if t == "note":
            return bool(str(a.get("text") or "").strip()) and bool(self._note("note", a["text"]))
        if t == "query":
            name = a.get("name")
            if name not in QUERIES or QUERIES[name][0] not in self.tools:
                return False
            self._note("query", name, run_query(name))
            return True
        if t == "research":
            q = str(a.get("q") or "").strip()
            if "research" not in self.tools or not q or not orch.spend_llm(self.key, int(opts()["max_llm_calls_per_agent_day"])):
                return False
            self._note("research", q, {"answer": llm.grounded(q[:500])[:3000]})
            return True
        return False

    def on_message(self, msg: dict) -> dict | None:
        """Store the message for the next run; acknowledge requests so the asker knows."""
        self._note("inbox", msg.get("subject") or "", {k: msg.get(k) for k in ("id", "sender", "kind", "subject", "body", "payload")})
        if msg.get("kind") == "request":
            return {"text": f"{self.NAME} got it; I'll act on it in my next run ({self.row.get('schedule')})."}
        return None

    def morning(self) -> str:
        st = self._stats()
        if not st.get("runs"):
            return f"{self.NAME}: hired, first run pending"
        return (f"{self.NAME}: {st.get('last_actions', 0)} actions last run"
                + (f", {st['last_rejected']} rejected" if st.get("last_rejected") else "")
                + (f" · {st['last_summary']}" if st.get("last_summary") else ""))[:200]

    def sheet_tab(self) -> tuple[str, list[str], list[list]]:
        rows = [[n["at"], n["kind"], n["text"], (n["data"] or "")[:300]] for n in self.notes(limit=50)]
        return f"Agent {self.NAME}", ["At", "Kind", "Text", "Data"], rows

    def health(self) -> list[dict]:
        st = self._stats()
        bad = st.get("last_rejected", 0) or st.get("llm_errors", 0)
        return [{"check": f"Custom agent {self.NAME}", "status": "amber" if bad else "green",
                 "detail": f"{st.get('runs', 0)} runs, {st.get('rejected', 0)} rejected actions, "
                           f"{st.get('llm_errors', 0)} model errors",
                 "fix": "" if not bad else f"See its 'Agent {self.NAME}' tab; tighten its instructions or /fire {self.NAME}"}]


# ---------------------------------------------------------------- registry

def _rows(status: str | None = None) -> list[dict]:
    with db.connect() as conn:
        ensure_tables(conn)
        sql = "SELECT * FROM custom_agents" + (" WHERE status=?" if status else "") + " ORDER BY id"
        return [dict(r) for r in conn.execute(sql, (status,) if status else ())]


def active_agents() -> list[CustomAgent]:
    return [CustomAgent(r) for r in _rows("active")]


def get(name: str) -> CustomAgent | None:
    """An active custom agent by key (lower-case name), for team.load()."""
    return next((a for a in active_agents() if a.key == (name or "").lower()), None)


def _taken() -> set[str]:
    return RESERVED | {r["name"].lower() for r in _rows()}


def _clean_name(name: str) -> str:
    n = re.sub(r"[^A-Za-z0-9]", "", str(name or ""))[:20]
    n = n[:1].upper() + n[1:]
    if n and n.lower() not in _taken():
        return n
    for car in CAR_NAMES:
        if car.lower() not in _taken():
            return car
    i = 2
    while f"Agent{i}".lower() in _taken():
        i += 1
    return f"Agent{i}"


def _spec(reason: str) -> dict:
    team = "\n".join(f"- {a}: {r}" for a, r in orch.roster().items())
    prompt = (
        "Diablo (CEO agent of the AI-agents Instagram account Let Agents Work) wants to hire a new sub-agent.\n"
        f"Why: {reason[:800]}\nCurrent team:\n{team}\n"
        f"Available tools (read-only data unless noted): {json.dumps(TOOLS)}\n"
        "The agent can only message teammates, update its goals, note findings, run named read-only queries, ask for "
        "reels and queue owner approvals; it can never post, send or spend by itself.\n"
        f"{HIRING_RULES}\n"
        f"Pick a supercar model name not in use (not: {', '.join(sorted(_taken()))}).\n"
        'Return JSON {"name","role":"one line","goal":"a number to move this week","instructions":"5-10 lines: '
        'what it makes each run, for whom, and what it must not do","schedule":"daily|weekly|every_tick",'
        '"tools":["..."],"gap":"the gap + evidence","deliverable":"what each run produces","overlaps":"name of a '
        'current agent that already does this, or empty","useful":true|false}')
    try:
        spec = orch._ask_json(prompt, who="factory", max_tokens=1200)
        if not isinstance(spec, dict) or not spec.get("role"):
            raise ValueError("no spec")
    except Exception as e:  # noqa: BLE001 - rule-based spec still gives the owner something to approve
        log.info("factory spec LLM unavailable: %s", e)
        spec = {"name": "", "role": reason[:120], "goal": reason[:200],
                "instructions": f"Each run: work toward this — {reason[:400]}. Note findings, ask teammates for data, "
                                "queue anything public for the owner's approval.", "schedule": "daily", "tools": ["reels"]}
    team = {a.lower() for a in orch.roster()}
    worry = []
    if str(spec.get("overlaps") or "").strip().lower() in team:
        worry.append(f"overlaps {str(spec['overlaps']).strip()}")
    if spec.get("useful") is False:
        worry.append("fails the usefulness rules")
    if "gap" in spec and not re.search(r"\d", str(spec.get("goal") or "")):  # (rule-based fallback has no gap)
        worry.append("goal has no number")
    return {"name": _clean_name(spec.get("name")), "role": str(spec.get("role") or reason)[:200], "worry": worry,
            "gap": str(spec.get("gap") or "")[:300], "deliverable": str(spec.get("deliverable") or "")[:200],
            "goal": str(spec.get("goal") or "")[:300], "instructions": str(spec.get("instructions") or "")[:2000],
            "schedule": spec.get("schedule") if spec.get("schedule") in SCHEDULES else "daily",
            "tools": [t for t in (spec.get("tools") or []) if t in TOOLS][:6] or ["reels"]}


def propose(reason: str, created_by: str = "diablo") -> dict:
    """Draft a new agent (status proposed) and queue the owner's approval 'factory.activate'."""
    s = _spec(reason)
    if s["worry"] and created_by != "owner":  # Diablo's own idea that fails the hiring rules: no approval spam
        log.info("Hire not proposed (%s): %s", ", ".join(s["worry"]), s["role"][:80])
        return {"text": f"Not hired: {', '.join(s['worry'])}.", "agent_id": None, "approval_id": None, "name": ""}
    with db.connect() as conn:
        ensure_tables(conn)
        aid = conn.execute(
            "INSERT INTO custom_agents (name, role, goal, instructions, schedule, tools, status, created_by, created_at, "
            "stats, updated_at) VALUES (?,?,?,?,?,?,'proposed',?,?,'{}',?)",
            (s["name"], s["role"], s["goal"], s["instructions"], s["schedule"], json.dumps(s["tools"]), created_by,
             db.now(), db.now())).lastrowid
    detail = (f"Name: {s['name']}\nRole: {s['role']}\nGap: {s['gap']}\nEach run makes: {s['deliverable']}\n"
              + (f"⚠️ {', '.join(s['worry'])}\n" if s["worry"] else "")
              + f"Goal: {s['goal']}\nSchedule: {s['schedule']}\n"
              f"Tools: {', '.join(s['tools'])}\nAsked by: {created_by}\n\nInstructions:\n{s['instructions']}\n\n"
              "It can only message the team, note findings, read data and queue approvals; never posts or spends.")
    apid = ledger.queue_approval("diablo", "factory.activate", f"Hire new agent {s['name']} — {s['role'][:90]}",
                                 detail, {"agent_id": aid})
    return {"text": f"Proposed {s['name']} ({s['role'][:80]}); it's in the owner's approvals digest.",
            "agent_id": aid, "approval_id": apid, "name": s["name"]}


@ledger.register_action("factory.activate")
def activate(payload: dict) -> None:
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT * FROM custom_agents WHERE id=?", (int(payload["agent_id"]),)).fetchone()
        if not row or row["status"] not in ("proposed", "paused"):
            raise ValueError("agent not waiting for activation")
        conn.execute("UPDATE custom_agents SET status='active', updated_at=? WHERE id=?", (db.now(), row["id"]))
    bus.post("diablo", row["name"].lower(), "Welcome to the team", f"Your goal: {row['goal']}", kind="fyi")


@ledger.register_action("factory.custom_approved")
def _custom_approved(payload: dict) -> None:
    """Owner OK'd something a custom agent asked for: tell the agent (the owner/lead does any public step)."""
    bus.post("diablo", str(payload.get("agent") or ""), f"Owner approved: {payload.get('title', '')}"[:200],
             kind="fyi", payload=payload.get("data") or {})


def retire(name: str) -> bool:
    with db.connect() as conn:
        ensure_tables(conn)
        cur = conn.execute("UPDATE custom_agents SET status='retired', updated_at=? WHERE lower(name)=? "
                           "AND status!='retired'", (db.now(), (name or "").strip().lower()))
        return cur.rowcount > 0


def review_hires() -> int:
    """Probation, weekly: a custom agent 14+ days old whose work is mostly rejected or that made almost nothing
    gets a 'Retire?' approval (the owner decides). Returns how many were put up."""
    from datetime import datetime, timedelta, timezone

    cutoff = (datetime.now(timezone.utc) - timedelta(days=14)).isoformat()
    n = 0
    for r in _rows("active"):
        st = _loads(r.get("stats"), {})
        made, bad = int(st.get("actions", 0)), int(st.get("rejected", 0))
        if (r.get("created_at") or "") > cutoff or int(st.get("runs", 0)) < 2:
            continue
        if made - bad < 3 or bad * 2 >= made:
            ledger.queue_approval("diablo", "factory.retire_ok", f"Retire {r['name']}? Little useful work",
                                  f"{r['name']} ({r['role'][:90]}): {st.get('runs', 0)} runs, {made} actions, {bad} "
                                  f"rejected. Retire it so its AI calls go to agents that deliver?", {"name": r["name"]})
            n += 1
    return n


@ledger.register_action("factory.retire_ok")
def _retire_ok(payload: dict) -> None:
    retire(str(payload.get("name") or ""))


def listing() -> str:
    rows = [r for r in _rows() if r["status"] != "retired"]
    if not rows:
        return "No custom agents yet. Try /hire an agent that replies to YouTube comments"
    icon = {"active": "🟢", "proposed": "🕓", "paused": "⏸"}
    return "🏭 Custom agents:\n" + "\n".join(
        f"{icon.get(r['status'], '•')} {r['name']} ({r['schedule']}) — {r['role'][:90]}" for r in rows)


def command(cmd: str, arg: str = "") -> str:
    """Owner Telegram commands: /hire <what it should do>, /agents, /fire <name>."""
    cmd, arg = cmd.lstrip("/").lower(), (arg or "").strip()
    if cmd == "hire":
        if len(arg) < 8:
            return "Usage: /hire an agent that replies to YouTube comments"
        return "🏭 " + propose(arg, created_by="owner")["text"].replace("the owner's approvals digest", "your approvals (/approvals)")
    if cmd == "agents":
        return listing()
    if cmd == "fire":
        return f"👋 {arg.title()} retired." if arg and retire(arg) else f"No active custom agent called '{arg}'."
    return "Factory commands: /hire <what it should do>, /agents, /fire <name>"
