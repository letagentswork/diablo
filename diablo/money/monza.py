"""Monza, the treasurer: remembers the subscriptions that keep the company alive, asks for a budget every
Monday and plans how to spend it (keep-alive first, then credits, then 1-3 tools with a stop-loss).

Monza never moves money, buys, subscribes or enters payment details. It plans and asks; the owner pays.
Revenue comes from Senna (`senna.summary`), FX from Senna (`senna.rates/to_inr`).

Tables
- subscriptions: what we pay for (status active | paused | cancelled | planned).
- budgets:       what the owner allows per week/month (from "/budget 5000 INR month").
"""
from __future__ import annotations

import calendar
import html
import json
import logging
import re
from datetime import date, datetime, timedelta

from .. import bus, db, llm
from ..config import settings
from . import ledger, senna
import os

NAME = "Monza"
ROLE = "Treasurer: subscriptions memory, weekly budget ask, spend plan (credits + tools with stop-loss)."

log = logging.getLogger(__name__)
DEFAULTS = {"renew_warn_days": 3, "ask_weekday": 0, "max_tools": 3, "reply_wait_min": 90,
             "credit_warn_days": 7, "credit_check_hour": 9}  # check credits daily at 9 AM IST, warn 7 days before expiry
PERIODS = ("monthly", "yearly", "usage")
STATUSES = ("active", "paused", "cancelled", "planned")
SUB_COLS = ["name", "vendor", "plan", "amount", "currency", "period", "renews_on", "purpose", "essential",
            "status", "paid_from", "notes", "updated_at"]

SCHEMA = """
CREATE TABLE IF NOT EXISTS subscriptions (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL UNIQUE COLLATE NOCASE,
    vendor      TEXT,
    plan        TEXT,
    amount      REAL,                   -- NULL = unknown, ask the owner
    currency    TEXT DEFAULT 'INR',
    period      TEXT DEFAULT 'monthly', -- monthly | yearly | usage
    renews_on   TEXT,                   -- YYYY-MM-DD
    purpose     TEXT,
    essential   INTEGER DEFAULT 0,
    status      TEXT DEFAULT 'active',  -- active | paused | cancelled | planned
    paid_from   TEXT DEFAULT 'business',-- personal | business
    notes       TEXT,
    updated_at  TEXT
);
CREATE TABLE IF NOT EXISTS budgets (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    period      TEXT NOT NULL,          -- week | month
    amount      REAL NOT NULL,
    currency    TEXT NOT NULL DEFAULT 'INR',
    set_at      TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS api_credits (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    provider        TEXT NOT NULL,      -- e.g. 'anthropic', 'openai'
    account_id      TEXT,               -- optional account identifier
    credit_type     TEXT NOT NULL,      -- 'promotional', 'purchased', 'trial'
    amount_usd      REAL NOT NULL,      -- total credit amount in USD
    used_usd        REAL DEFAULT 0,     -- amount used so far in USD
    expires_on      TEXT,               -- YYYY-MM-DD when credits expire
    daily_cap_usd   REAL,               -- optional daily spending cap
    status          TEXT DEFAULT 'active', -- active | exhausted | expired | cancelled
    last_checked    TEXT,               -- when we last polled the API
    notes           TEXT,
    updated_at      TEXT
);
"""

CLAUDE_NOTE = "Owner wrote 'Claude 2k per month' — recorded as ₹2,000; confirm ₹ or $ (/sub set Claude 2000 USD)"
SEED = [
    {"name": "Claude", "vendor": "Anthropic", "amount": 2000, "currency": "INR", "period": "monthly",
     "purpose": "builds and runs Diablo (coding agent)", "essential": 1, "notes": CLAUDE_NOTE},
    {"name": "Higgsfield", "vendor": "Higgsfield AI", "amount": None, "currency": "USD", "period": "monthly",
     "purpose": "AI video for reels", "essential": 1, "notes": "amount unknown — /sub set Higgsfield <amount> <cur>"},
    {"name": "Gemini", "vendor": "Google", "amount": None, "currency": "INR", "period": "monthly",
     "purpose": "owner's Gemini plan", "essential": 1,
     "notes": "amount unknown; Diablo itself uses the FREE Gemini API tier"},
]


# ---------------------------------------------------------------- helpers
def opts() -> dict:
    try:
        return {**DEFAULTS, **(settings().get("monza") or {})}
    except Exception:  # noqa: BLE001
        return dict(DEFAULTS)


def _now() -> datetime:
    return senna._now()


def ensure_tables(conn) -> None:
    conn.executescript(SCHEMA)
    if not db.kv_get(conn, "monza.seeded"):
        for s in SEED:
            conn.execute(
                "INSERT OR IGNORE INTO subscriptions (name, vendor, amount, currency, period, purpose, essential,"
                " status, notes, updated_at) VALUES (?,?,?,?,?,?,?,'active',?,?)",
                (s["name"], s["vendor"], s["amount"], s["currency"], s["period"], s["purpose"], s["essential"],
                 s["notes"], db.now()))
        db.kv_set(conn, "monza.seeded", "1")


def _subs(statuses: tuple[str, ...] = STATUSES) -> list[dict]:
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            f"SELECT * FROM subscriptions WHERE status IN ({','.join('?' * len(statuses))})"
            " ORDER BY essential DESC, name", statuses)]
    return rows


def monthly_inr(sub: dict, fx: dict | None = None) -> float | None:
    """Monthly cost in INR (yearly / 12; usage = the monthly estimate). None when the amount is unknown."""
    if sub.get("amount") is None:
        return None
    v = senna.to_inr(float(sub["amount"]), sub.get("currency") or "INR", fx)
    if v is None:
        return None
    return v / 12 if sub.get("period") == "yearly" else v


def fixed_costs() -> dict:
    """Active subscriptions: monthly INR total, per-sub rows and names with unknown amounts."""
    fx = senna.rates()
    rows, total, unknown = [], 0.0, []
    for s in _subs(("active",)):
        m = monthly_inr(s, fx)
        if m is None:
            unknown.append(s["name"])
        else:
            total += m
        rows.append({**s, "monthly_inr": None if m is None else round(m, 2)})
    return {"total_inr": round(total, 2), "rows": rows, "unknown": unknown}


def _add_months(d: date, n: int) -> date:
    m = d.month - 1 + n
    y, m = d.year + m // 12, m % 12 + 1
    return date(y, m, min(d.day, calendar.monthrange(y, m)[1]))


def _roll_renewals(today: date) -> int:
    """Move past renewal dates of active monthly/yearly subs to the next one."""
    moved = 0
    with db.connect() as conn:
        ensure_tables(conn)
        for r in conn.execute("SELECT id, period, renews_on FROM subscriptions WHERE status='active'"
                              " AND renews_on IS NOT NULL AND renews_on < ?", (today.isoformat(),)).fetchall():
            try:
                d = date.fromisoformat(r["renews_on"])
            except ValueError:
                continue
            step = 12 if r["period"] == "yearly" else 1 if r["period"] == "monthly" else 0
            if not step:
                continue
            while d < today:
                d = _add_months(d, step)
            conn.execute("UPDATE subscriptions SET renews_on=?, updated_at=? WHERE id=?", (d.isoformat(), db.now(), r["id"]))
            moved += 1
    return moved


def renewals(days: int, today: date | None = None) -> list[tuple[dict, int]]:
    """Active subs renewing within `days` days: [(sub, days_left)], soonest first."""
    today = today or _now().date()
    out = []
    for s in _subs(("active",)):
        try:
            left = (date.fromisoformat(s["renews_on"]) - today).days if s["renews_on"] else None
        except ValueError:
            left = None
        if left is not None and 0 <= left <= days:
            out.append((s, left))
    return sorted(out, key=lambda x: x[1])


def _in_days(n: int) -> str:
    return "today" if n == 0 else "tomorrow" if n == 1 else f"in {n} days"


# ---------------------------------------------------------------- budgets
def current_budget(now: datetime | None = None) -> dict | None:
    """Latest budget still in force: 'month' = same calendar month, 'week' = set in the last 7 days."""
    now = now or _now()
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute("SELECT * FROM budgets ORDER BY id DESC LIMIT 10")]
    for b in rows:
        at = senna._parse(b["set_at"])
        if not at:
            continue
        at = at.astimezone(now.tzinfo) if now.tzinfo else at
        if b["period"] == "month" and (at.year, at.month) == (now.year, now.month):
            return b
        if b["period"] == "week" and now - at < timedelta(days=7):
            return b
    return None


def budget_inr(b: dict | None) -> float:
    return 0.0 if not b else (senna.to_inr(b["amount"], b["currency"]) or 0.0)


def set_budget(amount: float, currency: str = "INR", period: str = "month") -> int:
    with db.connect() as conn:
        ensure_tables(conn)
        ledger.ensure_tables(conn)
        cur = conn.execute("INSERT INTO budgets (period, amount, currency, set_at) VALUES (?,?,?,?)",
                           (period, float(amount), currency.upper(), _now().isoformat(timespec="seconds")))
        # the Monday question is answered: close it so it leaves the digest
        conn.execute("UPDATE approvals SET status='done', decided_at=? WHERE action='monza.budget_ask' AND status='pending'",
                     (db.now(),))
        db.kv_set(conn, "monza.plan_due", str(cur.lastrowid))
        db.kv_set(conn, "monza.asked_at", "")
        return cur.lastrowid


@ledger.register_action("monza.budget_ask")
def _budget_ask_action(payload: dict) -> None:
    """Approving the question does nothing: the answer comes as /budget <amount> <cur> <week|month>."""
    return None


@ledger.register_action("monza.plan_purchase")
def _plan_purchase(payload: dict) -> None:
    """Only RECORDS the tool as a planned subscription. The owner buys it; '/sub add' or '/sub active' activates."""
    name = str(payload.get("name") or "").strip()
    if not name:
        raise ValueError("no tool name")
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT status FROM subscriptions WHERE name=?", (name,)).fetchone()
        if row and row["status"] == "active":
            return
        vals = (payload.get("vendor"), payload.get("amount"), (payload.get("currency") or "INR").upper(),
                payload.get("period") if payload.get("period") in PERIODS else "monthly", payload.get("purpose"),
                "Planned by Monza — buy it yourself, then send /sub active " + name
                + (f". Stop-loss: {payload['stop_loss']}" if payload.get("stop_loss") else ""), db.now())
        if row:
            conn.execute("UPDATE subscriptions SET vendor=?, amount=?, currency=?, period=?, purpose=?, notes=?,"
                         " updated_at=?, status='planned' WHERE name=?", (*vals, name))
        else:
            conn.execute("INSERT INTO subscriptions (vendor, amount, currency, period, purpose, notes, updated_at,"
                         " status, name) VALUES (?,?,?,?,?,?,?,'planned',?)", (*vals, name))


def _queue_budget_ask(now: datetime) -> bool:
    """Every Monday (IST, once per ISO week): ask the owner for a budget via the approvals digest."""
    if now.weekday() != int(opts()["ask_weekday"]):
        return False
    week = f"{now.isocalendar()[0]}-W{now.isocalendar()[1]:02d}"
    with db.connect() as conn:
        ensure_tables(conn)
        if db.kv_get(conn, "monza.ask_week") == week:
            return False
        db.kv_set(conn, "monza.ask_week", week)
    fc, rev = fixed_costs(), senna.summary("month")
    detail = (f"Fixed subscriptions: {senna.inr(fc['total_inr'])}/month"
              + (f" (+{len(fc['unknown'])} unknown: {', '.join(fc['unknown'])})" if fc["unknown"] else "")
              + f"\nMoney in this month (Senna): {senna.inr(rev['total_inr'])}"
              + "\n\nReply in Telegram: /budget 5000 INR month  (or /budget 1500 INR week, or /budget 0 for none)."
              "\nMonza then plans keep-alive costs, credits and 1-3 tools to try. It never buys anything.")
    ledger.queue_approval("monza", "monza.budget_ask", "Budget for this week/month?", detail, {"week": week})
    return True


# ---------------------------------------------------------------- spend plan
def _usage_numbers() -> list[str]:
    """Valkyrie's latest usage checks (GitHub minutes, Gemini quota/429s, ReplyKaro), from replies or kv."""
    with db.connect() as conn:
        reply = senna._loads(db.kv_get(conn, "monza.reply.valkyrie"))
        last = senna._loads(db.kv_get(conn, "valkyrie_last"))
    lines = [str(reply["text"])[:400]] if reply.get("text") else []
    for c in last.get("checks") or []:
        name = str(c.get("check", ""))
        if any(k in name.lower() for k in ("minutes", "gemini", "replykaro", "quota")):
            lines.append(f"{name}: {c.get('status')} — {c.get('detail', '')}"[:200])
    return lines


def _enzo_finds(limit: int = 8) -> list[dict]:
    with db.connect() as conn:
        reply = senna._loads(db.kv_get(conn, "monza.reply.enzo"))
        rows = []
        if senna._table_exists(conn, "enzo_finds"):
            rows = [dict(r) for r in conn.execute(
                "SELECT name, url, what_it_improves, why, score, status FROM enzo_finds ORDER BY score DESC LIMIT ?",
                (limit,))]
    if reply.get("text"):
        rows.insert(0, {"name": "enzo reply", "why": str(reply["text"])[:400]})
    return rows


PLAN_PROMPT = """You are Monza, treasurer of a tiny faceless Instagram/YouTube business "Let Agents Work"
(AI agents & workflows; owner in India, sells globally). Plan how to use this budget. Never invent numbers:
every item's "why" must cite the data below (a cost, a usage number, a revenue figure or a tool find).

Budget: {budget}
Money in this month (from Senna, INR): {revenue}
Subscriptions (essentials first; amounts monthly INR, null = unknown):
{subs}
Usage (from Valkyrie):
{usage}
Tool finds (from Enzo):
{finds}

Rules: (a) keep-alive = essential active subscriptions that renew this month: cover them first.
(b) credits to buy this month, e.g. Gemini paid tier, extra API credits, Bland call credits — only if usage shows a need.
(c) at most {max_tools} tools to try that can grow followers or earn money, each with expected ROI and a stop-loss
like "cancel if no +500 followers or ₹2,000 in 30 days". Skip (b)/(c) when the budget left is too small.
All amounts in INR. JSON:
{{"keep_alive":[{{"name":"","amount_inr":0,"why":""}}],
 "credits":[{{"name":"","amount_inr":0,"why":""}}],
 "tools":[{{"name":"","vendor":"","price_inr":0,"period":"monthly","roi":"","stop_loss":"","why":""}}],
 "summary":"one short line"}}"""


def _num(x) -> float:
    try:
        return max(0.0, float(x))
    except (TypeError, ValueError):
        return 0.0


def make_plan(budget: dict) -> dict:
    """One LLM call -> plan; Monza recomputes totals itself, drops items without a 'why', and queues purchases."""
    b_inr = budget_inr(budget)
    fc = fixed_costs()
    rev = senna.summary("month")
    subs = [{"name": s["name"], "monthly_inr": s["monthly_inr"], "essential": bool(s["essential"]),
             "renews_on": s["renews_on"], "purpose": s["purpose"]} for s in fc["rows"]]
    subs += [{"name": s["name"], "status": "planned", "monthly_inr": monthly_inr(s)} for s in _subs(("planned",))]
    prompt = PLAN_PROMPT.format(
        budget=f"{senna.inr(b_inr)} per {budget['period']} ({budget['amount']:g} {budget['currency']})",
        revenue=senna.inr(rev["total_inr"]), subs=json.dumps(subs, ensure_ascii=False),
        usage="\n".join(_usage_numbers()) or "no usage numbers yet",
        finds=json.dumps(_enzo_finds(), ensure_ascii=False) or "none", max_tools=opts()["max_tools"])
    try:
        raw = llm.ask_json(prompt, tier="smart", max_tokens=1500)
    except Exception as e:  # noqa: BLE001
        log.warning("Monza plan failed: %s", e)
        raw = {}
    raw = raw if isinstance(raw, dict) else {}
    ok = lambda xs: [x for x in (xs if isinstance(xs, list) else []) if isinstance(x, dict) and x.get("name") and str(x.get("why") or "").strip()]  # noqa: E731
    keep = ok(raw.get("keep_alive"))
    if not keep:  # deterministic fallback: essentials with known amounts
        keep = [{"name": s["name"], "amount_inr": s["monthly_inr"], "why": f"essential subscription, {senna.inr(s['monthly_inr'])}/month"}
                for s in fc["rows"] if s["essential"] and s["monthly_inr"]]
    left = b_inr - sum(_num(k.get("amount_inr")) for k in keep)
    credits, tools = [], []
    for c in ok(raw.get("credits")):
        if 0 < _num(c.get("amount_inr")) <= left:
            credits.append(c)
            left -= _num(c["amount_inr"])
    for t in ok(raw.get("tools"))[: int(opts()["max_tools"])]:
        if 0 < _num(t.get("price_inr")) <= left and str(t.get("stop_loss") or "").strip():
            tools.append(t)
            left -= _num(t["price_inr"])
    plan = {"budget_id": budget["id"], "budget_inr": round(b_inr, 2), "keep_alive": keep, "credits": credits,
            "tools": tools, "left_inr": round(left, 2), "summary": str(raw.get("summary") or "")[:200],
            "at": _now().isoformat(timespec="seconds")}
    for kind, items, key in (("credits", credits, "amount_inr"), ("tool", tools, "price_inr")):
        for it in items:
            price = _num(it[key])
            payload = {"name": it["name"], "vendor": it.get("vendor"), "amount": price, "currency": "INR",
                       "period": "usage" if kind == "credits" else (it.get("period") or "monthly"),
                       "purpose": it.get("roi") or it.get("why"), "stop_loss": it.get("stop_loss")}
            detail = f"Why: {it['why']}" + (f"\nExpected ROI: {it['roi']}" if it.get("roi") else "") \
                + (f"\nStop-loss: {it['stop_loss']}" if it.get("stop_loss") else "") \
                + "\n\nApproving only records it as planned. Buy it yourself, then send /sub active " + it["name"]
            ledger.queue_approval("monza", "monza.plan_purchase", f"Buy: {it['name']} {senna.inr(price)} — {it['why']}"[:200],
                                  detail, payload)
    with db.connect() as conn:
        db.kv_set(conn, "monza.plan", json.dumps(plan, ensure_ascii=False))
        db.kv_set(conn, "monza.plan_due", "")
    return plan


def last_plan() -> dict:
    with db.connect() as conn:
        return senna._loads(db.kv_get(conn, "monza.plan"))


def _run_plan_if_due(now: datetime) -> str | None:
    """A new budget -> ask Valkyrie and Enzo once, wait up to reply_wait_min (or both replies), then plan."""
    with db.connect() as conn:
        due = db.kv_get(conn, "monza.plan_due") or ""
        asked = db.kv_get(conn, "monza.asked_at") or ""
    if not due:
        return None
    b = current_budget(now)
    if not b or str(b["id"]) != due:
        with db.connect() as conn:
            db.kv_set(conn, "monza.plan_due", "")
        return None
    if b["amount"] <= 0:
        plan = {"budget_id": b["id"], "budget_inr": 0.0, "keep_alive": [], "credits": [], "tools": [],
                "left_inr": 0.0, "summary": "No budget this time: only keep-alive subscriptions.",
                "at": now.isoformat(timespec="seconds")}
        with db.connect() as conn:
            db.kv_set(conn, "monza.plan", json.dumps(plan))
            db.kv_set(conn, "monza.plan_due", "")
        return "Monza: budget 0 — no purchases planned"
    if not asked:
        with db.connect() as conn:
            db.kv_set(conn, "monza.asked_at", now.isoformat(timespec="seconds"))
            db.kv_set(conn, "monza.reply.valkyrie", "")
            db.kv_set(conn, "monza.reply.enzo", "")
        bus.post("monza", "valkyrie", "budget/usage", "GitHub minutes, Gemini calls/429s, ReplyKaro DMs this month")
        bus.post("monza", "enzo", "paid tools worth it", "Paid tools/credits that would grow followers or revenue?",
                 {"budget_inr": budget_inr(b)})
        return "Monza: asked Valkyrie and Enzo before planning the budget"
    with db.connect() as conn:
        both = all(db.kv_get(conn, f"monza.reply.{a}") for a in ("valkyrie", "enzo"))
    waited = now - (senna._parse(asked) or now)
    if not both and waited < timedelta(minutes=int(opts()["reply_wait_min"])):
        return None
    plan = make_plan(b)
    n = len(plan["credits"]) + len(plan["tools"])
    return f"Monza: spend plan ready, {n} purchase(s) queued for approval, {senna.inr(plan['left_inr'])} left"


# ---------------------------------------------------------------- owner commands
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
_NUM = re.compile(r"^[₹$]?\d+(?:[.,]\d+)?[kK]?$")


def _amount(tok: str) -> float:
    t = tok.lstrip("₹$").replace(",", "")
    return float(t[:-1]) * 1000 if t[-1:] in "kK" else float(t)


def _parse_fields(tokens: list[str]) -> tuple[dict, list[str]]:
    """Pick amount / currency / period / date / paid_from / essential out of free words; rest = purpose."""
    f: dict = {}
    rest = []
    for tok in tokens:
        low = tok.lower()
        if "amount" not in f and _NUM.match(tok):
            f["amount"] = _amount(tok)
            if tok.startswith("$"):
                f["currency"] = "USD"
            elif tok.startswith("₹"):
                f["currency"] = "INR"
        elif low in ("inr", "usd", "eur", "gbp"):
            f["currency"] = low.upper()
        elif low in PERIODS:
            f["period"] = low
        elif _DATE.match(tok):
            date.fromisoformat(tok)
            f["renews_on"] = tok
        elif low in ("personal", "business"):
            f["paid_from"] = low
        elif low in ("essential", "optional"):
            f["essential"] = int(low == "essential")
        else:
            rest.append(tok)
    return f, rest


def _list_text() -> str:
    fx = senna.rates()
    rows = _subs(("active", "planned", "paused"))
    if not rows:
        return "No subscriptions saved. Add one: /sub add Higgsfield 9 USD monthly 2026-12-15 video ai"
    lines = []
    for s in rows:
        m = monthly_inr(s, fx)
        amt = "amount ?" if s["amount"] is None else f"{s['amount']:g} {s['currency']} {s['period']}"
        lines.append(f"• {s['name']} — {amt}" + (f" (≈{senna.inr(m)}/mo)" if m is not None and s["currency"] != "INR" else "")
                     + (f", renews {s['renews_on']}" if s["renews_on"] else "")
                     + ("" if s["status"] == "active" else f" [{s['status']}]")
                     + (" ★" if s["essential"] else ""))
    fc = fixed_costs()
    lines.append(f"Fixed: {senna.inr(fc['total_inr'])}/month" + (f" + unknown: {', '.join(fc['unknown'])}" if fc["unknown"] else ""))
    lines.append("/sub add|set|cancel|pause|active <name> …")
    return "\n".join(lines)


def _sub_command(arg: str) -> str:
    parts = (arg or "").split()
    if not parts or parts[0].lower() in ("list", "ls"):
        return _list_text()
    verb = parts[0].lower()
    if verb not in ("add", "set", "cancel", "pause", "active", "paid") or len(parts) < 2:
        return "Use /sub, /sub add Name 9 USD monthly 2026-12-15 purpose, /sub set Name 2000 INR, /sub cancel Name"
    known = {s["name"].lower() for s in _subs()}
    n = next((k for k in range(len(parts), 1, -1) if " ".join(parts[1:k]).lower() in known), 2)  # "Higgsfield Pro"
    name = " ".join(parts[1:n])
    try:
        fields, rest = _parse_fields(parts[n:])
    except ValueError:
        return "Dates look like 2026-12-15."
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT * FROM subscriptions WHERE name=?", (name,)).fetchone()
        if verb in ("cancel", "pause", "active", "paid"):
            if not row:
                return f"No subscription called {name}. See /sub"
            st = {"cancel": "cancelled", "pause": "paused"}.get(verb, "active")
            conn.execute("UPDATE subscriptions SET status=?, updated_at=? WHERE id=?", (st, db.now(), row["id"]))
            return f"{row['name']}: {st}."
        if verb == "add":
            if rest:
                fields["purpose"] = " ".join(rest)
            fields["status"] = "active"  # the owner bought it
        elif not row:
            return f"No subscription called {name}. Add it: /sub add {name} 9 USD monthly"
        if row and "amount" in fields and "currency" in fields and row["name"].lower() == "claude":
            fields["notes"] = f"Confirmed by owner: {fields['amount']:g} {fields['currency']}"
        fields["updated_at"] = db.now()
        if row:
            conn.execute(f"UPDATE subscriptions SET {', '.join(f'{k}=?' for k in fields)} WHERE id=?",
                         (*fields.values(), row["id"]))
        else:
            cols = ["name", *fields]
            conn.execute(f"INSERT INTO subscriptions ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                         (name, *fields.values()))
        s = dict(conn.execute("SELECT * FROM subscriptions WHERE name=?", (name,)).fetchone())
    amt = "amount ?" if s["amount"] is None else f"{s['amount']:g} {s['currency']} {s['period']}"
    return f"Saved {s['name']}: {amt}" + (f", renews {s['renews_on']}" if s["renews_on"] else "") + f" [{s['status']}]."


def _budget_command(arg: str) -> str:
    parts = (arg or "").split()
    if not parts:
        b = current_budget()
        if not b:
            return "No budget set. Send /budget 5000 INR month (or /budget 0)."
        return f"Budget: {b['amount']:g} {b['currency']} per {b['period']} (set {b['set_at'][:10]})."
    try:
        amount = _amount(parts[0])
    except ValueError:
        return "Use /budget 5000 INR month, /budget 1500 INR week or /budget 0"
    cur = next((p.upper() for p in parts[1:] if p.lower() in ("inr", "usd", "eur", "gbp")), "USD" if parts[0].startswith("$") else "INR")
    period = next((p.lower() for p in parts[1:] if p.lower() in ("week", "month")), "month")
    set_budget(amount, cur, period)
    if amount <= 0:
        return "OK, no budget this time. Monza will only track the keep-alive subscriptions."
    return (f"Budget saved: {amount:g} {cur} per {period}. Monza asks Valkyrie + Enzo and sends a spend plan "
            "with purchases to approve (it never buys anything).")


def command(cmd: str, arg: str) -> str:
    """Owner Telegram commands: /sub … and /budget …"""
    c = cmd.lstrip("/").lower()
    if c == "sub":
        return _sub_command(arg)
    if c == "budget":
        return _budget_command(arg)
    return ""


# ---------------------------------------------------------------- reports
def _spent_planned() -> tuple[float, float]:
    """spent = active subscriptions this month (monthly INR); planned = planned subs + plan items not yet bought."""
    fx = senna.rates()
    spent = fixed_costs()["total_inr"]
    planned = sum(monthly_inr(s, fx) or 0.0 for s in _subs(("planned",)))
    return round(spent, 2), round(planned, 2)


def weekly_section() -> str:
    """Phone-friendly Telegram HTML block for the weekly report."""
    e = html.escape
    fc, rev = fixed_costs(), senna.summary("month")
    lines = ["<b>Monza — money</b>", f"In this month: {senna.inr(rev['total_inr'])} (Senna)", "", "<b>Fixed costs / month</b>"]
    for s in fc["rows"]:
        if s["monthly_inr"] is None:
            cost = "amount ? (/sub set)"
        else:
            cost = senna.inr(s["monthly_inr"]) + ("" if s["currency"] == "INR" else f" ({s['amount']:g} {s['currency']})")
        flag = " — confirm ₹ or $?" if s["notes"] == CLAUDE_NOTE else ""
        lines.append(f"• {e(s['name'])}: {cost}{flag}")
    lines.append(f"Total: {senna.inr(fc['total_inr'])}" + (f" + {len(fc['unknown'])} unknown" if fc["unknown"] else ""))
    soon = renewals(7)
    if soon:
        lines += ["", "<b>Renewals coming</b>", "<blockquote expandable>"
                  + "\n".join(f"{e(s['name'])} {_in_days(d)} ({s['renews_on']})" for s, d in soon) + "</blockquote>"]
    # API Credits
    creds = _credits(("active", "exhausted", "expired"))
    if creds:
        lines += ["", "<b>API Credits</b>"]
        for c in creds:
            total = c["amount_usd"]
            used = c["used_usd"]
            remaining = total - used
            pct = (used / total * 100) if total > 0 else 0
            status_emoji = {"active": "✅", "exhausted": "🔴", "expired": "⚫"}.get(c["status"], "•")
            exp = f", expires {c['expires_on']}" if c["expires_on"] else ""
            cap = f", daily cap ${c['daily_cap_usd']:.2f}" if c["daily_cap_usd"] else ""
            lines.append(f"{status_emoji} {e(c['provider'])} ({e(c.get('account_id') or 'default')}): "
                         f"${used:.2f}/${total:.2f} ({pct:.0f}%){exp}{cap} [{c['status']}]")
    b = current_budget()
    spent, planned = _spent_planned()
    lines.append("")
    if b:
        lines.append(f"<b>Budget</b> {senna.inr(budget_inr(b))}/{b['period']} · planned {senna.inr(planned)} · spent {senna.inr(spent)}")
    else:
        lines.append("<b>Budget</b> not set — /budget 5000 INR month")
    profit = rev["total_inr"] - fc["total_inr"]
    lines.append(f"<b>Profit</b> {senna.inr(rev['total_inr'])} in − {senna.inr(fc['total_inr'])} subscriptions = "
                 f"{'−' if profit < 0 else ''}{senna.inr(abs(profit))}")
    plan = last_plan()
    if b and plan.get("budget_id") == b["id"]:
        recs = [f"Credits: {e(c['name'])} {senna.inr(_num(c['amount_inr']))} — {e(str(c['why']))}" for c in plan["credits"]]
        recs += [f"Try: {e(t['name'])} {senna.inr(_num(t['price_inr']))} — {e(str(t.get('roi') or t['why']))}; "
                 f"stop: {e(str(t['stop_loss']))}" for t in plan["tools"]]
        lines += ["", "<b>Recommended</b>"]
        lines += [f"• {r}" for r in recs] or ["• nothing to buy — keep-alive only"]
        lines.append(f"Left: {senna.inr(plan['left_inr'])}")
    return "\n".join(lines)


def morning() -> str:
    fc = fixed_costs()
    parts = [f"Monza: {senna.inr(fc['total_inr'])}/month fixed" + (f" (+{len(fc['unknown'])} unknown)" if fc["unknown"] else "")]
    parts += [f"{s['name']} renews {_in_days(d)}" for s, d in renewals(int(opts()["renew_warn_days"]))]
    b = current_budget()
    parts.append(f"budget {senna.inr(budget_inr(b))}/{b['period']}" if b else "no budget set")
    return " · ".join(parts)


def tick() -> list[str]:
    """Cheap: once a day roll renewal dates; Mondays queue the budget question; plan when a new budget is in.
    Also polls API credits at the configured hour (default 9 AM IST)."""
    now = _now()
    lines = []
    with db.connect() as conn:
        ensure_tables(conn)
        first_today = db.kv_get(conn, "monza.last_day") != now.date().isoformat()
        db.kv_set(conn, "monza.last_day", now.date().isoformat())
    if first_today:
        _roll_renewals(now.date())
        if _queue_budget_ask(now):
            lines.append("Monza: asked the owner for this week's budget")
    line = _run_plan_if_due(now)
    if line:
        lines.append(line)
    # Poll API credits once a day at the configured hour
    check_hour = int(opts().get("credit_check_hour", 9))
    if now.hour == check_hour:
        credit_lines = poll_api_credits()
        lines.extend(credit_lines)
    return lines


def sheet_tabs() -> list[tuple[str, list[str], list[list]]]:
    fx = senna.rates()
    subs = [[*[s[c] if s[c] is not None else "" for c in SUB_COLS],
             "" if monthly_inr(s, fx) is None else round(monthly_inr(s, fx), 2)] for s in _subs()]
    with db.connect() as conn:
        ensure_tables(conn)
        budgets = [dict(r) for r in conn.execute("SELECT * FROM budgets ORDER BY id DESC")]
    plan = last_plan()
    brows = []
    for b in budgets:
        p = plan if plan.get("budget_id") == b["id"] else {}
        brows.append([b["set_at"][:10], b["period"], b["amount"], b["currency"], round(budget_inr(b), 2),
                      round(p["budget_inr"] - p["left_inr"], 2) if p else "", p.get("left_inr", "") if p else ""])
    # API Credits
    creds = _credits(("active", "exhausted", "expired", "cancelled"))
    crow = []
    for c in creds:
        total = c["amount_usd"]
        used = c["used_usd"]
        remaining = total - used
        pct = (used / total * 100) if total > 0 else 0
        crow.append([c["provider"], c.get("account_id") or "", c["credit_type"], total, used, remaining,
                     round(pct, 1), c["expires_on"] or "", c["daily_cap_usd"] or "", c["status"],
                     c["last_checked"] or "", c["notes"] or ""])
    return [("Subscriptions", [*SUB_COLS, "monthly_inr"], subs),
            ("Budget", ["set_at", "period", "amount", "currency", "inr", "planned_inr", "left_inr"], brows),
            ("API Credits", ["provider", "account_id", "credit_type", "total_usd", "used_usd", "remaining_usd",
                            "pct_used", "expires_on", "daily_cap_usd", "status", "last_checked", "notes"], crow)]


def health() -> list[dict]:
    out = []
    claude = next((s for s in _subs(("active",)) if s["name"].lower() == "claude"), None)
    if claude and claude["notes"] == CLAUDE_NOTE:
        out.append({"check": "monza.claude_currency", "status": "amber",
                    "detail": "Claude cost saved as ₹2,000/month from 'Claude 2k per month' — ₹ or $?",
                    "fix": "Send /sub set Claude 2000 INR (or 2000 USD) to confirm"})
    fc = fixed_costs()
    if fc["unknown"]:
        out.append({"check": "monza.amounts", "status": "amber",
                    "detail": f"Unknown subscription amounts: {', '.join(fc['unknown'])}",
                    "fix": "Send /sub set <name> <amount> <INR|USD> for each"})
    # API credits health
    creds = _credits(("active",))
    for c in creds:
        total = c["amount_usd"]
        used = c["used_usd"]
        if total > 0:
            pct = used / total * 100
            if pct >= 90:
                out.append({"check": f"monza.credit.{c['provider']}", "status": "red",
                            "detail": f"{c['provider']} credits {pct:.0f}% used (${used:.2f}/${total:.2f})",
                            "fix": "Add more credits or reduce usage"})
            elif pct >= 70:
                out.append({"check": f"monza.credit.{c['provider']}", "status": "amber",
                            "detail": f"{c['provider']} credits {pct:.0f}% used (${used:.2f}/${total:.2f})",
                            "fix": "Monitor usage, consider topping up"})
        if c["expires_on"]:
            try:
                days_left = (date.fromisoformat(c["expires_on"]) - _now().date()).days
                if days_left <= 0:
                    out.append({"check": f"monza.credit.{c['provider']}.expiry", "status": "red",
                                "detail": f"{c['provider']} credits expired on {c['expires_on']}",
                                "fix": "Renew or add new credits"})
                elif days_left <= int(opts()["credit_warn_days"]):
                    out.append({"check": f"monza.credit.{c['provider']}.expiry", "status": "amber",
                                "detail": f"{c['provider']} credits expire in {days_left} days ({c['expires_on']})",
                                "fix": "Renew or add new credits before expiry"})
            except ValueError:
                pass
    return out or [{"check": "monza", "status": "green", "detail": "subscriptions known", "fix": ""}]


def can_afford(amount: float, currency: str = "INR") -> tuple[bool, str]:
    """Against the budget left (if a budget is set) or this month's profit (revenue − fixed costs)."""
    need = senna.to_inr(float(amount), currency)
    if need is None:
        return False, f"no FX rate for {currency}"
    b = current_budget()
    if b:
        plan = last_plan()
        left = plan["left_inr"] if plan.get("budget_id") == b["id"] else budget_inr(b) - fixed_costs()["total_inr"]
        src = f"budget left {senna.inr(left)}"
    else:
        left = senna.summary("month")["total_inr"] - fixed_costs()["total_inr"]
        src = f"no budget set; this month's profit {senna.inr(left)}"
    ok = need <= left
    return ok, f"{'yes' if ok else 'no'}: {senna.inr(need)} vs {src}"


# ---------------------------------------------------------------- API Credits tracking (developer credit runway)
CREDIT_STATUSES = ("active", "exhausted", "expired", "cancelled")

def _credits(statuses: tuple[str, ...] = CREDIT_STATUSES) -> list[dict]:
    """Get API credits from the database."""
    with db.connect() as conn:
        ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            f"SELECT * FROM api_credits WHERE status IN ({','.join('?' * len(statuses))})"
            " ORDER BY expires_on IS NULL, expires_on, provider", statuses)]
    return rows


def _api_key(provider: str) -> str | None:
    """Get API key for a provider from environment or settings."""
    # First check settings
    try:
        cfg = settings()
        key = cfg.get("api_keys", {}).get(provider)
        if key:
            return key
    except Exception:  # noqa: BLE001
        pass
    # Fallback to environment
    env_map = {"anthropic": "ANTHROPIC_API_KEY", "openai": "OPENAI_API_KEY"}
    return os.environ.get(env_map.get(provider, ""))


def _poll_anthropic_usage(api_key: str) -> dict | None:
    """Poll Anthropic's usage/billing API for credit information.

    Returns dict with: total_credits_usd, used_credits_usd, expires_on, daily_cap_usd
    """
    import requests
    try:
        # Anthropic billing API endpoint (may vary - check their docs)
        headers = {
            "x-api-key": api_key,
            "anthropic-version": "2023-06-01",
            "content-type": "application/json"
        }
        # Try the billing/usage endpoint
        r = requests.get("https://api.anthropic.com/v1/organizations/me/billing/usage",
                         headers=headers, timeout=30)
        if r.status_code == 200:
            data = r.json()
            # Parse the response - structure depends on Anthropic's API
            # This is a best-effort parsing; adjust based on actual API response
            return {
                "total_credits_usd": data.get("total_credits", data.get("credits_granted", 0)),
                "used_credits_usd": data.get("total_usage", data.get("credits_used", 0)),
                "expires_on": data.get("credits_expire_at", data.get("expires_at")),
                "daily_cap_usd": data.get("daily_spending_limit"),
            }
        elif r.status_code == 404:
            # Try alternative endpoint
            r2 = requests.get("https://api.anthropic.com/v1/usage",
                            headers=headers, timeout=30)
            if r2.status_code == 200:
                data = r2.json()
                return {
                    "total_credits_usd": data.get("credits_total", 0),
                    "used_credits_usd": data.get("credits_used", 0),
                    "expires_on": data.get("expires_at"),
                    "daily_cap_usd": data.get("daily_limit"),
                }
    except Exception as e:  # noqa: BLE001
        log.warning("Anthropic usage poll failed: %s", e)
    return None


def _poll_openai_usage(api_key: str) -> dict | None:
    """Poll OpenAI's usage API for credit information."""
    import requests
    try:
        headers = {"Authorization": f"Bearer {api_key}"}
        # OpenAI usage endpoint
        r = requests.get("https://api.openai.com/v1/dashboard/billing/usage",
                         headers=headers, timeout=30)
        if r.status_code == 200:
            data = r.json()
            return {
                "total_credits_usd": data.get("total_granted", 0),
                "used_credits_usd": data.get("total_usage", 0),
                "expires_on": data.get("expires_at"),
                "daily_cap_usd": data.get("daily_limit"),
            }
    except Exception as e:  # noqa: BLE001
        log.warning("OpenAI usage poll failed: %s", e)
    return None


POLLERS = {"anthropic": _poll_anthropic_usage, "openai": _poll_openai_usage}


def poll_api_credits() -> list[str]:
    """Poll all configured API credit providers and update the database.

    Returns list of status lines for the morning report.
    """
    lines = []
    today = _now().date().isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        for cred in _credits(("active",)):
            provider = cred["provider"]
            poller = POLLERS.get(provider)
            if not poller:
                lines.append(f"Monza: no poller for {provider} credits")
                continue
            api_key = _api_key(provider)
            if not api_key:
                lines.append(f"Monza: no API key for {provider} ({cred.get('account_id') or 'default'})")
                continue
            try:
                usage = poller(api_key)
                if not usage:
                    lines.append(f"Monza: {provider} credits poll returned no data")
                    continue
                total = float(usage.get("total_credits_usd") or 0)
                used = float(usage.get("used_credits_usd") or 0)
                expires = usage.get("expires_on")
                daily_cap = usage.get("daily_cap_usd")
                # Update the record
                status = "active"
                if total > 0 and used >= total:
                    status = "exhausted"
                elif expires and date.fromisoformat(expires) < _now().date():
                    status = "expired"
                conn.execute("""
                    UPDATE api_credits SET used_usd=?, expires_on=?, daily_cap_usd=?,
                        status=?, last_checked=?, updated_at=? WHERE id=?
                """, (used, expires, daily_cap, status, today, db.now(), cred["id"]))
                remaining = total - used
                pct = (used / total * 100) if total > 0 else 0
                exp_str = f", expires {expires}" if expires else ""
                cap_str = f", daily cap ${daily_cap:.2f}" if daily_cap else ""
                lines.append(f"Monza: {provider} credits ${used:.2f}/${total:.2f} used ({pct:.0f}%){exp_str}{cap_str}")
                # Alert if running low or expiring soon
                if pct >= 80 or (expires and (date.fromisoformat(expires) - _now().date()).days <= int(opts()["credit_warn_days"])):
                    _alert_credit_low(cred, usage, pct)
            except Exception as e:  # noqa: BLE001
                log.warning("Credit poll failed for %s: %s", provider, e)
                lines.append(f"Monza: {provider} credits poll error: {str(e)[:80]}")
    return lines


def _alert_credit_low(cred: dict, usage: dict, pct: float) -> None:
    """Send a Telegram alert for low/expire credits (once per day per credit)."""
    alert_key = f"monza.credit_alert:{cred['id']}:{_now().date().isoformat()}"
    with db.connect() as conn:
        if db.kv_get(conn, alert_key):
            return
        db.kv_set(conn, alert_key, "1")
    try:
        from .. import telegram
        e = html.escape
        total = float(usage.get("total_credits_usd") or 0)
        used = float(usage.get("used_credits_usd") or 0)
        remaining = total - used
        expires = usage.get("expires_on")
        daily_cap = usage.get("daily_cap_usd")
        msg = (f"⚠️ <b>API Credits Running Low</b>\n"
               f"Provider: {e(cred['provider'])}\n"
               f"Account: {e(cred.get('account_id') or 'default')}\n"
               f"Used: ${used:.2f} / ${total:.2f} ({pct:.0f}%)\n"
               f"Remaining: ${remaining:.2f}\n")
        if expires:
            days_left = (date.fromisoformat(expires) - _now().date()).days
            msg += f"Expires: {expires} ({days_left} days left)\n"
        if daily_cap:
            msg += f"Daily cap: ${daily_cap:.2f}\n"
        msg += f"\nCheck dashboard or add more credits."
        telegram.send(msg)
    except Exception as e:  # noqa: BLE001
        log.warning("Credit alert send failed: %s", e)


def add_api_credit(provider: str, amount_usd: float, credit_type: str = "promotional",
                   expires_on: str | None = None, daily_cap_usd: float | None = None,
                   account_id: str | None = None, notes: str = "") -> int:
    """Add or update an API credit record. Returns the record ID."""
    with db.connect() as conn:
        ensure_tables(conn)
        # Check if exists for this provider+account
        row = conn.execute("SELECT id FROM api_credits WHERE provider=? AND account_id=? AND status='active'",
                           (provider, account_id or "")).fetchone()
        if row:
            # Add to existing
            cur = conn.execute("SELECT amount_usd, used_usd FROM api_credits WHERE id=?", (row["id"],)).fetchone()
            new_total = (cur["amount_usd"] or 0) + amount_usd
            conn.execute("UPDATE api_credits SET amount_usd=?, credit_type=?, expires_on=?, daily_cap_usd=?, "
                         "notes=?, updated_at=? WHERE id=?",
                         (new_total, credit_type, expires_on, daily_cap_usd, notes, db.now(), row["id"]))
            return row["id"]
        else:
            cur = conn.execute("""
                INSERT INTO api_credits (provider, account_id, credit_type, amount_usd, used_usd,
                                         expires_on, daily_cap_usd, status, notes, updated_at)
                VALUES (?,?,?,?,0,?,?,?,?,?)
            """, (provider, account_id, credit_type, amount_usd, expires_on, daily_cap_usd,
                  "active", notes, db.now()))
            return cur.lastrowid


def _credit_command(arg: str) -> str:
    """Handle /credit command for managing API credits."""
    parts = (arg or "").split()
    if not parts or parts[0].lower() in ("list", "ls"):
        creds = _credits(("active", "exhausted", "expired", "cancelled"))
        if not creds:
            return "No API credits tracked. Add one: /credit add anthropic 500 promotional 2027-01-08"
        lines = ["<b>API Credits</b>"]
        for c in creds:
            total = c["amount_usd"]
            used = c["used_usd"]
            remaining = total - used
            pct = (used / total * 100) if total > 0 else 0
            status_emoji = {"active": "✅", "exhausted": "🔴", "expired": "⚫", "cancelled": "❌"}.get(c["status"], "•")
            exp = f", expires {c['expires_on']}" if c["expires_on"] else ""
            cap = f", daily cap ${c['daily_cap_usd']:.2f}" if c["daily_cap_usd"] else ""
            lines.append(f"{status_emoji} {c['provider']} ({c.get('account_id') or 'default'}): "
                         f"${used:.2f}/${total:.2f} ({pct:.0f}%){exp}{cap} [{c['status']}]")
        lines.append("\n/credit add <provider> <amount_usd> <type> [expires] [daily_cap] [account]")
        return "\n".join(lines)
    verb = parts[0].lower()
    if verb == "add" and len(parts) >= 4:
        provider = parts[1]
        try:
            amount = float(parts[2])
        except ValueError:
            return "Amount must be a number (USD)"
        credit_type = parts[3]  # promotional, purchased, trial
        expires = parts[4] if len(parts) > 4 and parts[4].count("-") == 2 else None
        daily_cap = None
        account = None
        # Parse remaining
        for p in parts[5 if expires else 4:]:
            if p.replace(".", "").isdigit():
                daily_cap = float(p)
            else:
                account = p
        rid = add_api_credit(provider, amount, credit_type, expires, daily_cap, account)
        return f"Added {provider} credit ${amount:.2f} (id {rid})"
    if verb == "poll":
        lines = poll_api_credits()
        return "\n".join(lines) or "No active credits to poll."
    if verb in ("cancel", "remove") and len(parts) >= 2:
        # Find by provider and optional account
        provider = parts[1]
        account = parts[2] if len(parts) > 2 else ""
        with db.connect() as conn:
            ensure_tables(conn)
            conn.execute("UPDATE api_credits SET status='cancelled', updated_at=? "
                         "WHERE provider=? AND (account_id=? OR account_id='')",
                         (db.now(), provider, account))
        return f"Cancelled {provider} credits."
    return "Use /credit list, /credit add <provider> <amount> <type> [expires] [daily_cap] [account], /credit poll, /credit cancel <provider> [account]"


def command(cmd: str, arg: str) -> str:
    """Owner Telegram commands: /sub …, /budget …, /credit …"""
    c = cmd.lstrip("/").lower()
    if c == "sub":
        return _sub_command(arg)
    if c == "budget":
        return _budget_command(arg)
    if c == "credit":
        return _credit_command(arg)
    return ""


def on_message(msg: dict) -> dict | None:
    """Answer 'can we afford X?' {amount,currency} and 'costs'; note Valkyrie/Enzo replies for the plan."""
    sender, subject = (msg.get("sender") or "").lower(), (msg.get("subject") or "").lower()
    payload = msg.get("payload") or {}
    if msg.get("kind") == "reply":
        if sender in ("valkyrie", "enzo"):
            with db.connect() as conn:
                db.kv_set(conn, f"monza.reply.{sender}", json.dumps({"text": msg.get("body") or "", **payload}, default=str)[:4000])
        return None
    if "afford" in subject:
        try:
            ok, why = can_afford(float(payload.get("amount")), str(payload.get("currency") or "INR"))
        except (TypeError, ValueError):
            return {"text": "Send payload {amount, currency}.", "ok": False}
        return {"text": why, "ok": ok}
    if "cost" in subject:
        fc = fixed_costs()
        return {"text": f"Fixed costs {senna.inr(fc['total_inr'])}/month"
                        + (f" (+ unknown: {', '.join(fc['unknown'])})" if fc["unknown"] else ""),
                "monthly_inr": fc["total_inr"], "unknown": fc["unknown"],
                "subscriptions": [{"name": s["name"], "monthly_inr": s["monthly_inr"]} for s in fc["rows"]]}
    if "budget" in subject:
        b = current_budget()
        return {"text": f"Budget {senna.inr(budget_inr(b))}/{b['period']}" if b else "No budget set",
                "budget_inr": budget_inr(b), "plan": last_plan()}
    return None
