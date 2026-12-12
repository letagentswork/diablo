"""Diablo the CEO on the team bus ("diablo"): sets weekly goals, routes work between agents, nudges, scores.

- weekly_plan()  Monday (kv-gated): company goal + revenue + last week's results -> ONE ask_json sets 1-3
                 measurable goals per agent (bus.set_goal) and a few cross-agent requests. Rule-based fallback.
- on_message()   messages addressed to "diablo": make reel, need approval, help/blocked (routing), hire, results.
- review()       daily: measures goals from the database, marks hits, nudges goals stuck for 3 days.
- proactive()    daily: turns data into handoffs (top-earning topic -> Ultima kit + follow-up reel; hot radar
                 story -> Miura's newsletter).
- scorecard()    phone-friendly weekly scorecard for the Sunday report.

Guardrails: every new message the orchestrator (or a custom agent) creates goes through `send()`, which caps
messages per sender per day and stops request chains deeper than `max_depth`. LLM calls go through
`spend_llm()` (daily cap shared with the agent factory). Anything public/money still goes to the owner's digest.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import bus, db, llm
from ..config import settings
from ..money import ledger

log = logging.getLogger("diablo.orchestrator")

NAME = "Diablo"
ROLE = "CEO: sets weekly goals for every agent, routes work between them and escalates to the owner."
ME = "diablo"

DEFAULTS = {"max_msgs_per_agent_day": 10, "max_llm_calls_day": 6, "max_depth": 4, "stall_days": 3,
            "max_auto_reels_day": 1, "plan_weekday": 0, "max_requests_per_plan": 8}

# Keyword router: who is best placed for a free-text ask. Ties/no hit -> one LLM call with the roster.
ROUTES: dict[str, tuple[str, ...]] = {
    "senna": ("revenue", "money", "income", "summary", "profit", "per reel", "pipeline", "fx", "earn"),
    "testarossa": ("lead", "offdefault", "client", "audit", "case study", "service page", "follow-up"),
    "ultima": ("kit", "product", "gumroad", "payhip", "shop", "store", "bundle", "featured product"),
    "carrera": ("affiliate", "sponsor", "collab", "media kit", "brand deal", "commission", "pitch"),
    "chiron": ("crosspost", "cross-post", "facebook", "threads", "bluesky", "linkedin", "distribution"),
    "miura": ("newsletter", "email list", "subscriber", "blog", "seo", "radar", "news", "community"),
    "enzo": ("skill", "open source", "open-source", "scout", "github repo", "remotion skill"),
    "valkyrie": ("health", "quota", "budget", "usage", "token", "minutes", "error", "alert", "broken"),
}

# Measurable metrics the plan may use; all are read-only queries over the local database.
METRICS = {
    "followers": "Instagram followers now (goal tracker)",
    "reels_posted": "reels posted this week",
    "revenue_inr": "revenue this week in ₹ (Senna)",
    "leads_new": "new leads this week (by the agent)",
    "crossposts": "cross-posts live this week (Chiron)",
    "products_listed": "products listed this week (Ultima)",
    "approvals_done": "owner-approved items done this week (by the agent)",
    "messages_done": "team requests the agent answered this week",
}

FALLBACK: dict[str, list[tuple[str, str, float]]] = {
    "senna": [("Answer every money question from the team", "messages_done", 2)],
    "testarossa": [("Bring in new Offdefault leads", "leads_new", 2)],
    "ultima": [("List one new kit in the shop", "products_listed", 1)],
    "carrera": [("Get one income item approved and done (pitch, page, experiment)", "approvals_done", 1)],
    "chiron": [("Cross-post this week's reels", "crossposts", 6)],
    "miura": [("Send the Friday newsletter", "approvals_done", 1)],
    "enzo": [("Get one useful skill approved for a trial", "approvals_done", 1)],
    "valkyrie": [("Answer the team's health and budget questions", "messages_done", 1)],
}


# ---------------------------------------------------------------- basics

def opts() -> dict:
    return {**DEFAULTS, **((settings() or {}).get("orchestrator") or {})}


def _tz() -> ZoneInfo:
    return ZoneInfo((settings() or {}).get("timezone", "Asia/Kolkata"))


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _today() -> date:
    return _now().astimezone(_tz()).date()


def week_id(d: date | None = None) -> str:
    y, w, _ = (d or _today()).isocalendar()
    return f"{y}-W{w:02d}"


def _utc_iso(d: date) -> str:
    """Start of IST day `d` as a UTC ISO string (same format as db.now(), so strings compare)."""
    return datetime.combine(d, time(0), _tz()).astimezone(timezone.utc).isoformat(timespec="seconds")


def _week_start() -> str:
    t = _today()
    return _utc_iso(t - timedelta(days=t.weekday()))


def _kv(key: str, default=None):
    with db.connect() as conn:
        raw = db.kv_get(conn, key)
    if raw is None:
        return default
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def _kv_set(key: str, value) -> None:
    with db.connect() as conn:
        db.kv_set(conn, key, json.dumps(value))


def roster() -> dict[str, str]:
    """{agent key: ROLE} for every enabled team agent plus active custom agents."""
    from .. import team

    out: dict[str, str] = {}
    for name in team.enabled():
        mod = team.load(name) if name in team.AGENTS else None
        out[name] = getattr(mod, "ROLE", "") if mod else ""
    try:
        from . import factory

        for a in factory.active_agents():
            out.setdefault(a.key, a.ROLE)
    except Exception as e:  # noqa: BLE001 - factory optional
        log.debug("factory unavailable: %s", e)
    return out


# ---------------------------------------------------------------- guardrails

def depth(msg_id: int | None) -> int:
    """How many messages deep this one sits in its request chain (a fresh request = 1)."""
    n, seen = 0, set()
    with db.connect() as conn:
        bus.ensure_tables(conn)
        while msg_id and msg_id not in seen and n < 50:
            seen.add(msg_id)
            row = conn.execute("SELECT parent_id FROM messages WHERE id=?", (msg_id,)).fetchone()
            if not row:
                break
            n += 1
            msg_id = row["parent_id"]
    return n


def send(sender: str, to: str, subject: str, body: str = "", payload: dict | None = None,
         kind: str = "request", parent_id: int | None = None) -> int | None:
    """bus.post with guardrails: per-sender daily cap and request-chain depth. Returns the id or None."""
    o = opts()
    if parent_id and depth(parent_id) + 1 > int(o["max_depth"]):
        log.info("loop guard: %s -> %s '%s' stopped (chain deeper than %s)", sender, to, subject, o["max_depth"])
        return None
    key = f"orch.sent.{_today().isoformat()}"
    sent = _kv(key, {}) or {}
    if sent.get(sender, 0) >= int(o["max_msgs_per_agent_day"]):
        log.info("message cap: %s already sent %s today", sender, sent[sender])
        return None
    sent[sender] = sent.get(sender, 0) + 1
    _kv_set(key, sent)
    return bus.post(sender, to, subject, body, payload, kind=kind, parent_id=parent_id)


def spend_llm(who: str = ME, per_who: int | None = None) -> bool:
    """Reserve one LLM call for today. False when the daily team cap (or `who`'s own cap) is used up."""
    key = f"orch.llm.{_today().isoformat()}"
    c = _kv(key, {}) or {}
    by = c.setdefault("by", {})
    if c.get("total", 0) >= int(opts()["max_llm_calls_day"]) or (per_who is not None and by.get(who, 0) >= per_who):
        return False
    c["total"] = c.get("total", 0) + 1
    by[who] = by.get(who, 0) + 1
    _kv_set(key, c)
    return True


def llm_used(who: str | None = None) -> int:
    c = _kv(f"orch.llm.{_today().isoformat()}", {}) or {}
    return (c.get("by") or {}).get(who, 0) if who else c.get("total", 0)


def _ask_json(prompt: str, who: str = ME, per_who: int | None = None, max_tokens: int = 2500):
    if not spend_llm(who, per_who):
        raise RuntimeError("daily LLM budget used")
    return llm.ask_json(prompt, tier="smart", max_tokens=max_tokens)


# ---------------------------------------------------------------- reels queue (same as /make)

@ledger.register_action("diablo.make_reel")
def _act_make_reel(payload: dict) -> None:
    _push_queue(str(payload.get("topic") or ""))


@ledger.register_action("diablo.note")
def _act_note(payload: dict) -> None:
    """Owner OK'd an escalation that needs no automatic action; tell the asker."""
    if payload.get("agent"):
        bus.post(ME, payload["agent"], f"Owner approved: {payload.get('title', '')}"[:200], kind="fyi",
                 payload=payload)


def _push_queue(topic: str) -> bool:
    topic = topic.strip()
    if not topic:
        return False
    with db.connect() as conn:
        q = json.loads(db.kv_get(conn, "queue", "[]") or "[]")
        if topic in q:
            return False
        db.kv_set(conn, "queue", json.dumps(q + [topic]))
    return True


def queue_reel(topic: str, by: str) -> str:
    """Add a team-requested reel to Diablo's /make queue (it still needs the owner's Approve before posting).

    Up to `max_auto_reels_day` go straight in; more become an approval item. Returns queued|duplicate|approval|empty.
    """
    topic = (topic or "").strip()[:300]
    if not topic:
        return "empty"
    key = f"orch.reels.{_today().isoformat()}"
    n = int(_kv(key, 0) or 0)
    if n >= int(opts()["max_auto_reels_day"]):
        ledger.queue_approval(ME, "diablo.make_reel", f"Make an extra reel for {by.title()}: {topic[:100]}",
                              f"{by.title()} asked for this reel. Approve to add it to today's make queue.\n\n{topic}",
                              {"topic": topic, "by": by})
        return "approval"
    if not _push_queue(topic):
        return "duplicate"
    _kv_set(key, n + 1)
    return "queued"


# ---------------------------------------------------------------- routing

def _keyword_route(text: str, exclude: str = "") -> str | None:
    text = (text or "").lower()
    names = roster()
    scores = {a: sum(w in text for w in words) for a, words in ROUTES.items() if a in names and a != exclude}
    best = max(scores.values(), default=0)
    top = [a for a, s in scores.items() if s == best and s > 0]
    return top[0] if len(top) == 1 else None


def route(text: str, exclude: str = "") -> str | None:
    """Agent best placed to help with `text`: keyword router, then at most one LLM call when unclear."""
    hit = _keyword_route(text, exclude)
    if hit:
        return hit
    names = {a: r for a, r in roster().items() if a != exclude}
    if not names:
        return None
    lines = "\n".join(f"- {a}: {r}" for a, r in names.items())
    try:
        got = _ask_json(f"Which ONE team agent should handle this request?\nRequest: {text[:600]}\nTeam:\n{lines}\n"
                        'Return JSON {"agent": "<name from the list or empty>"}', max_tokens=100) or {}
    except Exception as e:  # noqa: BLE001
        log.info("route LLM unavailable: %s", e)
        return None
    a = str(got.get("agent") or "").lower().strip() if isinstance(got, dict) else ""
    return a if a in names else None


# ---------------------------------------------------------------- inbox

def _subject(msg: dict) -> str:
    return (msg.get("subject") or "").lower().strip()


def _relay(msg: dict) -> None:
    """A reply to something Diablo forwarded: pass the answer back to whoever originally asked."""
    if not msg.get("parent_id"):
        return
    with db.connect() as conn:
        bus.ensure_tables(conn)
        parent = conn.execute("SELECT payload FROM messages WHERE id=?", (msg["parent_id"],)).fetchone()
    info = (json.loads(parent["payload"] or "{}") if parent else {}).get("_relay") or {}
    if info.get("to"):
        bus.post(ME, info["to"], msg.get("subject") or "Re:", msg.get("body") or "", msg.get("payload") or {},
                 kind="reply", parent_id=info.get("msg"))


def on_message(msg: dict) -> dict | None:
    """Handle a message addressed to "diablo". Returns the answer for the asker (or None for fyi/replies)."""
    subj, p, sender, kind = _subject(msg), msg.get("payload") or {}, msg.get("sender") or "", msg.get("kind")
    if depth(msg.get("id")) > int(opts()["max_depth"]):
        log.info("loop guard: dropped message %s from %s", msg.get("id"), sender)
        return None
    if kind == "reply" or subj.startswith("re:"):
        _relay(msg)
        return None
    if "goal_id" in p and ("current" in p or "status" in p):  # progress report
        bus.update_goal(int(p["goal_id"]), current=p.get("current"),
                        status=p.get("status") if p.get("status") in ("open", "hit") else None)
        return None
    if "make reel" in subj or subj in ("reel", "make a reel"):
        topic = str(p.get("topic") or msg.get("body") or "")
        st = queue_reel(topic, sender)
        return {"text": {"queued": f"Queued a reel about '{topic[:80]}'; the owner approves it before it posts.",
                         "duplicate": "That reel is already in the queue.",
                         "approval": "Asked the owner (daily auto-reel limit reached).",
                         "empty": "Send payload {\"topic\": ...} for a reel."}[st], "status": st}
    if any(w in subj for w in ("approval", "escalat", "owner ok", "ask owner")):
        title = str(p.get("title") or msg.get("subject") or "Team request")[:150]
        action = str(p.get("action") or "diablo.note")
        aid = ledger.queue_approval(sender or ME, action, title, str(p.get("detail") or msg.get("body") or ""),
                                    p.get("payload") if isinstance(p.get("payload"), dict) else {"agent": sender, "title": title})
        return {"text": f"Added to the owner's digest (#{aid}).", "approval_id": aid}
    if any(w in subj for w in ("need agent", "hire", "new agent")):
        from . import factory

        res = factory.propose(str(p.get("reason") or msg.get("body") or msg.get("subject")), created_by=sender or ME)
        return {"text": res["text"], **{k: v for k, v in res.items() if k != "text"}}
    if kind in ("fyi", "handoff") or any(w in subj for w in ("result", "fyi", "done", "progress", "report")):
        log.info("fyi from %s: %s", sender, msg.get("subject"))
        return None
    # help / blocked / anything else: find who can do it and forward
    text = f"{msg.get('subject', '')} {msg.get('body') or ''} {json.dumps(p)[:300]}"
    agent = route(text, exclude=sender)
    if not agent:
        return {"text": "Nobody on the team fits this yet; Diablo noted it for the weekly plan.", "routed": None}
    fid = send(ME, agent, msg.get("subject") or "help", msg.get("body") or "",
               {**p, "_relay": {"to": sender, "msg": msg["id"]}}, parent_id=msg["id"])
    if not fid:
        return {"text": "Could not forward (daily message limit or loop guard).", "routed": None}
    return {"text": f"Forwarded to {agent.title()}; their answer will come back to you.", "routed": agent,
            "forward_id": fid}


# ---------------------------------------------------------------- measuring

def _count(sql: str, args: tuple) -> float:
    try:
        with db.connect() as conn:
            return float(conn.execute(sql, args).fetchone()[0] or 0)
    except Exception:  # noqa: BLE001 - table not there yet = 0
        return 0.0


def measure(metric: str, agent: str = "") -> float | None:
    """Current value of a known metric this week (None for unknown metrics)."""
    since = _week_start()
    if metric == "followers":
        try:
            from . import goal

            return float(goal.pace()["current"])
        except Exception:  # noqa: BLE001
            return None
    if metric == "revenue_inr":
        try:
            from ..money import senna

            return float(senna.summary("week")["total_inr"])
        except Exception:  # noqa: BLE001
            return None
    queries = {
        "reels_posted": ("SELECT COUNT(*) FROM reels WHERE status='posted' AND posted_at>=?", (since,)),
        "crossposts": ("SELECT COUNT(*) FROM crossposts WHERE status='posted' AND posted_at>=?", (since,)),
        "products_listed": ("SELECT COUNT(*) FROM products WHERE status='listed' AND listed_at>=?", (since,)),
        "leads_new": ("SELECT COUNT(*) FROM leads WHERE created_at>=?" + (" AND agent=?" if agent and agent != ME else ""),
                      (since, agent) if agent and agent != ME else (since,)),
        "approvals_done": ("SELECT COUNT(*) FROM approvals WHERE status='done' AND agent=? AND decided_at>=?", (agent, since)),
        "messages_done": ("SELECT COUNT(*) FROM messages WHERE recipient=? AND status='done' AND kind='request' "
                          "AND done_at>=?", (agent, since)),
    }
    if metric not in queries:
        return None
    return _count(*queries[metric])


# ---------------------------------------------------------------- weekly plan

def _company() -> dict:
    out: dict = {}
    try:
        from . import goal

        p = goal.pace()
        out["followers"] = {k: p[k] for k in ("current", "target", "deadline", "days_left", "needed_per_day",
                                              "actual_per_day", "status", "level")}
    except Exception as e:  # noqa: BLE001
        log.info("pace unavailable: %s", e)
    try:
        from ..money import senna

        s = senna.summary("week")
        out["money"] = {"revenue_week_inr": s["total_inr"], "pipeline_inr": s["pipeline_inr"],
                        "leads_new": s["leads_new"], "by_agent": s["by_agent"]}
    except Exception as e:  # noqa: BLE001
        log.info("senna unavailable: %s", e)
    return out


def _last_week() -> dict[str, list[dict]]:
    prev = week_id(_today() - timedelta(days=7))
    with db.connect() as conn:
        bus.ensure_tables(conn)
        rows = [dict(r) for r in conn.execute("SELECT agent, goal, metric, target, current, status FROM goals "
                                              "WHERE week=?", (prev,))]
    out: dict[str, list[dict]] = {}
    for r in rows:
        out.setdefault(r["agent"], []).append(r)
    return out


def _close_week(week: str) -> None:
    """Goals of a finished week: open + target reached -> hit, else missed."""
    with db.connect() as conn:
        bus.ensure_tables(conn)
        conn.execute("UPDATE goals SET status='hit' WHERE week=? AND status='open' AND target IS NOT NULL "
                     "AND current IS NOT NULL AND current>=target", (week,))
        conn.execute("UPDATE goals SET status='missed' WHERE week=? AND status='open'", (week,))


def _fallback_plan(names: list[str], company: dict) -> dict:
    goals = []
    for a in names:
        for g, metric, target in FALLBACK.get(a, [("Answer the team's requests", "messages_done", 1)]):
            goals.append({"agent": a, "goal": g, "metric": metric, "target": target})
    f = company.get("followers") or {}
    if f:
        goals.append({"agent": ME, "goal": "Grow Instagram followers on pace for the goal", "metric": "followers",
                      "target": round(f["current"] + max(f.get("needed_per_day") or 0, 1) * 7)})
    goals.append({"agent": ME, "goal": "Post a reel every day", "metric": "reels_posted", "target": 7})
    return {"goals": goals, "requests": []}


def weekly_plan(force: bool = False) -> list[str]:
    """Mondays: set this week's goals for every agent + a few cross-agent requests. Returns status lines."""
    week = week_id()
    if not force and (_today().weekday() != int(opts()["plan_weekday"]) or _kv("orch.plan_week") == week):
        return []
    _close_week(week_id(_today() - timedelta(days=7)))
    team = roster()
    names = list(team)
    company, last = _company(), _last_week()
    prompt = (
        "You are Diablo, CEO agent of the faceless Instagram/YouTube account Let Agents Work (AI agents & workflows). "
        "The owner runs Offdefault (builds AI agents for businesses). $0 budget, free tools only.\n"
        f"Company goal: 1,000 Instagram followers by {(company.get('followers') or {}).get('deadline', '2027-01-01')}, "
        "plus first revenue.\n"
        f"Numbers now: {json.dumps(company, ensure_ascii=False)}\n"
        f"Team (name: role):\n" + "\n".join(f"- {a}: {r}" for a, r in team.items()) + "\n"
        f"Last week's goals and results: {json.dumps(last, ensure_ascii=False)[:3000]}\n"
        f"Measurable metrics you may use: {json.dumps(METRICS)}\n"
        "Set 1-3 measurable goals for each agent this week (and 1-2 for 'diablo' itself), each with one metric from "
        "the list and a realistic numeric target. Then list up to 6 cross-agent requests that make agents work "
        "together toward the goals (to = agent name, subject = short ask such as 'build kit', 'money per reel', "
        "'affiliate links', 'crosspost', 'newsletter item', 'radar topic', 'case study', 'health').\n"
        'Return JSON {"goals":[{"agent","goal","metric","target"}],"requests":[{"to","subject","body","payload":{}}],'
        '"hire":[{"reason": "the gap, its evidence and what the new agent makes each run"}]}\n'
        "Hire only by these rules:\n" + _hiring_rules())
    used_llm = True
    try:
        plan = _ask_json(prompt)
        if not isinstance(plan, dict) or not plan.get("goals"):
            raise ValueError("empty plan")
    except Exception as e:  # noqa: BLE001 - never leave the week without goals
        log.warning("weekly plan LLM failed, using rule-based goals: %s", e)
        plan, used_llm = _fallback_plan(names, company), False
    valid = set(names) | {ME}
    per: dict[str, int] = {}
    n_goals = 0
    for g in plan.get("goals") or []:
        a = str(g.get("agent") or "").lower()
        if a not in valid or per.get(a, 0) >= 3 or not g.get("goal"):
            continue
        metric = str(g.get("metric") or "")
        try:
            target = float(g.get("target")) if g.get("target") is not None else None
        except (TypeError, ValueError):
            target = None
        bus.set_goal(week, a, str(g["goal"])[:200], metric if metric in METRICS else "", target)
        per[a] = per.get(a, 0) + 1
        n_goals += 1
    if used_llm:  # agents the LLM forgot still get a fallback goal
        for a in names:
            if not per.get(a):
                for goal_text, metric, target in FALLBACK.get(a, [("Answer the team's requests", "messages_done", 1)]):
                    bus.set_goal(week, a, goal_text, metric, target)
                    n_goals += 1
    n_req = 0
    for r in (plan.get("requests") or [])[: int(opts()["max_requests_per_plan"])]:
        to = str(r.get("to") or "").lower()
        if to in names and r.get("subject"):
            if send(ME, to, str(r["subject"])[:120], str(r.get("body") or "")[:1000],
                    r.get("payload") if isinstance(r.get("payload"), dict) else {}):
                n_req += 1
    hires = 0
    for h in (plan.get("hire") or [])[:1]:
        if isinstance(h, dict) and h.get("reason"):
            try:
                from . import factory

                factory.propose(str(h["reason"]), created_by=ME)
                hires += 1
            except Exception as e:  # noqa: BLE001
                log.warning("hire proposal failed: %s", e)
    try:
        from . import factory

        factory.review_hires()  # probation: agents that make little get a Retire? tap
    except Exception as e:  # noqa: BLE001
        log.warning("hire review failed: %s", e)
    _kv_set("orch.plan_week", week)
    line = f"Diablo: weekly plan {week} — {n_goals} goals, {n_req} handoffs" + (" (rule-based)" if not used_llm else "")
    return [line + (f", {hires} hire proposal" if hires else "")]


# ---------------------------------------------------------------- daily review

def _goals(week: str | None = None) -> list[dict]:
    with db.connect() as conn:
        bus.ensure_tables(conn)
        return [dict(r) for r in conn.execute("SELECT * FROM goals WHERE week=? ORDER BY agent, id", (week or week_id(),))]


def review(force: bool = False) -> list[str]:
    """Daily: measure each goal, mark hits, nudge agents whose goal hasn't moved for `stall_days`."""
    today = _today().isoformat()
    if not force and _kv("orch.review_day") == today:
        return []
    stall = int(opts()["stall_days"])
    hit = nudged = 0
    for g in _goals():
        if g["status"] != "open":
            continue
        cur = measure(g["metric"], g["agent"]) if g["metric"] else None
        if cur is not None and cur != g["current"]:
            bus.update_goal(g["id"], current=cur)
            g["current"] = cur
        if g["target"] is not None and g["current"] is not None and g["current"] >= g["target"]:
            bus.update_goal(g["id"], status="hit")
            hit += 1
            continue
        key = f"orch.progress.{g['id']}"
        prog = _kv(key) or {}
        if prog.get("v") != g["current"]:
            _kv_set(key, {"v": g["current"], "at": today})
            continue
        since = date.fromisoformat(prog.get("at") or today)
        if (_today() - since).days >= stall and g["agent"] != ME:
            if send(ME, g["agent"], f"Nudge: goal stuck — {g['goal']}"[:150],
                    f"No progress for {stall} days ({g['current'] or 0:g}/{g['target'] or 0:g}). What's blocking you? "
                    "Reply 'help' to Diablo and I'll route it.", {"goal_id": g["id"]}, kind="fyi"):
                nudged += 1
            _kv_set(key, {"v": g["current"], "at": today})
    _kv_set("orch.review_day", today)
    out = []
    if hit:
        out.append(f"Diablo: {hit} goal{'s' if hit != 1 else ''} hit 🎯")
    if nudged:
        out.append(f"Diablo: nudged {nudged} agent{'s' if nudged != 1 else ''} on stuck goals")
    return out


# ---------------------------------------------------------------- proactive handoffs

def proactive(force: bool = False) -> list[str]:
    """Daily: turn data into work. Top-earning topic -> Ultima 'build kit' + a follow-up reel; hot radar -> newsletter."""
    today = _today().isoformat()
    if not force and _kv("orch.proactive_day") == today:
        return []
    _kv_set("orch.proactive_day", today)
    names, out = roster(), []
    try:
        from ..money import senna

        top = next((r for r in senna.per_reel() if r["revenue_inr"] > 0), None)
    except Exception:  # noqa: BLE001
        top = None
    if top and not _kv(f"orch.pushed.reel.{top['reel_id']}"):
        topic = top["keyword"] or top["title"]
        _kv_set(f"orch.pushed.reel.{top['reel_id']}", today)
        if "ultima" in names and send(ME, "ultima", "build kit", f"'{topic}' earns the most "
                                      f"(₹{top['revenue_inr']:g}); package it.", {"topic": topic, "reel_ids": [top["reel_id"]]}):
            out.append(f"Diablo → Ultima: build a kit on '{topic}'")
        st = queue_reel(f"{topic} — a follow-up reel with a new angle (our best earner)", ME)
        if st in ("queued", "approval"):
            out.append(f"Diablo: follow-up reel on '{topic}' {'queued' if st == 'queued' else 'sent for approval'}")
    try:
        with db.connect() as conn:
            hot = conn.execute("SELECT id, title, url, angle FROM radar_items WHERE score>=8 AND seen_at>=? "
                               "ORDER BY score DESC, seen_at DESC LIMIT 1",
                               (_utc_iso(_today() - timedelta(days=2)),)).fetchone()
    except Exception:  # noqa: BLE001 - radar table not there yet
        hot = None
    if hot and "miura" in names and not _kv(f"orch.pushed.radar.{hot['id']}"):
        _kv_set(f"orch.pushed.radar.{hot['id']}", today)
        if send(ME, "miura", "newsletter item", hot["angle"] or "", {"text": hot["title"], "url": hot["url"]}, kind="request"):
            out.append("Diablo → Miura: hot radar story saved for Friday's newsletter")
    return out


# ---------------------------------------------------------------- contract

def tick() -> list[str]:
    """Every 2-hour check: cheap; the plan/review/proactive steps each run once a day/week (kv-gated)."""
    lines: list[str] = []
    for step in (weekly_plan, review, proactive):
        try:
            lines += step()
        except Exception as e:  # noqa: BLE001
            log.warning("orchestrator %s failed: %s", step.__name__, e)
            lines.append(f"Diablo: {step.__name__} failed ({type(e).__name__})")
    return lines


def _on_track(g: dict) -> bool:
    if g["status"] == "hit":
        return True
    if g["target"] in (None, 0):
        return g["status"] != "missed"
    elapsed = (_today().weekday() + 1) / 7
    return (g["current"] or 0) >= g["target"] * elapsed * 0.8


def _handoffs_today() -> int:
    return int(_count("SELECT COUNT(*) FROM messages WHERE created_at>=? AND sender!='owner'", (_utc_iso(_today()),)))


def _hiring_rules() -> str:
    from .factory import HIRING_RULES

    return HIRING_RULES


def morning() -> str:
    goals = _goals()
    ok, n = sum(_on_track(g) for g in goals), _handoffs_today()
    line = f"Diablo: {len(goals)} goals this week · {ok} on track · {n} handoff{'s' if n != 1 else ''} today"
    try:  # finding clients is the point: the funnel every morning
        from .. import outreach

        line += "\n" + outreach.funnel()
    except Exception as e:  # noqa: BLE001
        log.warning("Client funnel failed: %s", e)
    try:
        from .. import qc

        line += ("\n" + qc.morning()) if qc.morning() else ""
    except Exception as e:  # noqa: BLE001
        log.warning("QC line failed: %s", e)
    return line


def scorecard(week: str | None = None) -> str:
    """Short weekly scorecard for the Sunday report: one line per goal, grouped by agent."""
    week = week or week_id()
    goals = _goals(week)
    if not goals:
        return f"📊 {week}: no goals set yet."
    lines = [f"📊 Scorecard {week} · {sum(_on_track(g) for g in goals)}/{len(goals)} on track"]
    by: dict[str, list[dict]] = {}
    for g in goals:
        by.setdefault(g["agent"], []).append(g)
    for agent, gs in by.items():
        lines.append(f"{agent.title()}")
        for g in gs:
            mark = "✅" if _on_track(g) else "⚠️"
            num = f" {g['current'] or 0:g}/{g['target']:g}" if g["target"] is not None else ""
            lines.append(f"  {mark} {g['goal'][:60]}{num}")
    return "\n".join(lines)


def sheet_tab() -> tuple[str, list[str], list[list]]:
    header = ["Type", "Week / time", "Agent / from", "Goal / subject", "Target / to", "Current / kind", "Status"]
    rows: list[list] = [["goal", g["week"], g["agent"], g["goal"], g["target"], g["current"], g["status"]]
                        for g in _goals()]
    rows += [["message", (m["created_at"] or "")[:16], m["sender"], m["subject"], m["recipient"], m["kind"], m["status"]]
             for m in bus.recent(50)]
    return "Goals & messages", header, rows


def health() -> list[dict]:
    out = []
    used, cap = llm_used(), int(opts()["max_llm_calls_day"])
    out.append({"check": "Diablo LLM budget", "status": "amber" if used >= cap else "green",
                "detail": f"{used}/{cap} orchestrator+factory LLM calls today",
                "fix": "" if used < cap else "Raise orchestrator.max_llm_calls_day or hire fewer custom agents"})
    planned = _kv("orch.plan_week") == week_id()
    out.append({"check": "Diablo weekly plan", "status": "green" if planned or _today().weekday() == 0 else "amber",
                "detail": "goals set this week" if planned else "no goals yet this week",
                "fix": "" if planned else "Run python -c 'from diablo.agents import orchestrator as o; print(o.weekly_plan(True))'"})
    backlog = int(_count("SELECT COUNT(*) FROM messages WHERE status='open'", ()))
    out.append({"check": "Team message bus", "status": "amber" if backlog > 40 else "green",
                "detail": f"{backlog} open message(s)", "fix": "" if backlog <= 40 else "Check agents' on_message errors in the log"})
    return out
