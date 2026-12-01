"""Senna, the CFO: reads the shared ledger + reels and says where the money comes from.

Senna never moves money. It only reads `revenue` / `leads` (written by the other agents, payouts included
as kind=payout) and the `reels` table, converts everything to INR and USD, and writes money lessons.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

import requests

from .. import db
from ..config import settings
from . import ledger

NAME = "Senna"
ROLE = "CFO: revenue dashboard, pipeline value, money-per-reel lessons and where to spend approvals."

log = logging.getLogger(__name__)
FX_URL = "https://open.er-api.com/v6/latest/USD"
OPEN_STAGES = ("new", "contacted", "call", "proposal")
STAGES = (*OPEN_STAGES, "won", "lost")
LEDGER_HEADER = ["date", "agent", "source", "kind", "amount", "currency", "reel", "note"]
REEL_HEADER = ["reel_id", "title", "keyword", "views", "revenue_inr", "leads", "inr_per_1k_views"]
LEAD_HEADER = ["id", "agent", "kind", "name", "company", "stage", "score", "value", "currency", "reel", "updated"]


# ---------------------------------------------------------------- helpers
def _opts() -> dict:
    try:
        return settings().get("senna") or {}
    except Exception:  # missing/broken settings must not stop the money report
        return {}


def _tz() -> ZoneInfo:
    try:
        return ZoneInfo(settings().get("timezone", "Asia/Kolkata"))
    except Exception:
        return ZoneInfo("Asia/Kolkata")


def _now() -> datetime:
    return datetime.now(_tz())


def _parse(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        d = datetime.fromisoformat(ts.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def _start(period: str, now: datetime | None = None) -> datetime | None:
    """Start of a period in IST: week = last 7 days, month = this calendar month, all = None."""
    now = now or _now()
    if period == "week":
        return (now - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
    if period == "month":
        return now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    if period in ("30d",):
        return now - timedelta(days=30)
    return None


def _loads(s) -> dict:
    try:
        v = json.loads(s) if s else {}
        return v if isinstance(v, dict) else {}
    except (TypeError, ValueError):
        return {}


def _table_exists(conn, name: str) -> bool:
    return conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (name,)).fetchone() is not None


def inr(x: float) -> str:
    """₹ with Indian-style rounding, e.g. ₹3,400."""
    return f"₹{round(x):,}"


# ---------------------------------------------------------------- FX
def _fallback_rates() -> dict:
    return {"USD": 1.0, "INR": float(_opts().get("usd_inr", 84))}


def refresh_fx() -> bool:
    """Fetch today's USD-based rates (free, no key) into kv. Returns True on success; failures are tracked."""
    today = _now().date().isoformat()
    try:
        r = requests.get(FX_URL, timeout=20)
        r.raise_for_status()
        data = r.json()
        rates = data.get("rates") or {}
        if data.get("result") != "success" or "INR" not in rates:
            raise ValueError(f"unexpected FX reply: {data.get('result')}")
    except Exception as e:  # noqa: BLE001 - fall back to the cached or fixed rate
        log.warning("FX refresh failed: %s", e)
        with db.connect() as conn:
            if not db.kv_get(conn, "senna.fx_fail_since"):
                db.kv_set(conn, "senna.fx_fail_since", today)
        return False
    with db.connect() as conn:
        db.kv_set(conn, "senna.fx", json.dumps({"date": today, "rates": {k: float(v) for k, v in rates.items()}}))
        db.kv_set(conn, "senna.fx_fail_since", "")
    return True


def rates() -> dict:
    """Cached rates (units per 1 USD); fixed settings rate senna.usd_inr (default 84) when nothing cached."""
    with db.connect() as conn:
        cached = _loads(db.kv_get(conn, "senna.fx"))
    out = _fallback_rates()
    out.update(cached.get("rates") or {})
    return out


def to_usd(amount: float, currency: str | None, fx: dict | None = None) -> float | None:
    fx = fx or rates()
    rate = fx.get((currency or "USD").upper())
    return None if not rate else float(amount) / rate


def to_inr(amount: float, currency: str | None, fx: dict | None = None) -> float | None:
    fx = fx or rates()
    usd = to_usd(amount, currency, fx)
    return None if usd is None else usd * fx["INR"]


# ---------------------------------------------------------------- reads
def _revenue(conn, since: datetime | None, include_payouts: bool = False) -> list[dict]:
    rows = [dict(r) for r in conn.execute("SELECT * FROM revenue ORDER BY at DESC, id DESC")]
    if not include_payouts:
        rows = [r for r in rows if r["kind"] != "payout"]
    if since:
        rows = [r for r in rows if (_parse(r["at"]) or since) >= since]
    return rows


def _followers_gained(conn, since: datetime | None) -> dict | None:
    if not _table_exists(conn, "follower_history"):
        return None
    rows = [dict(r) for r in conn.execute("SELECT date, instagram, youtube FROM follower_history ORDER BY date")]
    if not rows:
        return None
    if since:
        cut = since.date().isoformat()
        before = [r for r in rows if r["date"] < cut]
        inside = [r for r in rows if r["date"] >= cut]
        if not inside:
            return {"instagram": 0, "youtube": 0}
        first = before[-1] if before else inside[0]
    else:
        first = rows[0]
    last = rows[-1]
    return {k: (last[k] or 0) - (first[k] or 0) for k in ("instagram", "youtube")}


def summary(period: str = "week") -> dict:
    """Totals for week | month | all: by agent/source/kind/currency, INR + USD, payouts, pipeline, followers."""
    since = _start(period)
    fx = rates()
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        rev = _revenue(conn, since, include_payouts=True)
        leads = [dict(r) for r in conn.execute("SELECT * FROM leads")]
        followers = _followers_gained(conn, since)
    by: dict[str, dict] = {k: defaultdict(float) for k in ("agent", "source", "kind")}
    by_currency: dict[str, float] = defaultdict(float)
    total_inr = total_usd = paid_out_inr = 0.0
    unconverted: set[str] = set()
    for r in rev:
        v_inr, v_usd = to_inr(r["amount"], r["currency"], fx), to_usd(r["amount"], r["currency"], fx)
        if v_inr is None:
            unconverted.add(r["currency"])
            continue
        if r["kind"] == "payout":
            paid_out_inr += -v_inr
            continue
        by_currency[r["currency"]] += r["amount"]
        for k in by:
            by[k][r[k]] += v_inr
        total_inr += v_inr
        total_usd += v_usd
    stages = {s: 0 for s in STAGES}
    pipeline_inr = won_inr = 0.0
    for lead in leads:
        stages[lead["stage"]] = stages.get(lead["stage"], 0) + 1
        v = to_inr(lead["value"] or 0, lead["currency"], fx) or 0.0
        if lead["stage"] in OPEN_STAGES:
            pipeline_inr += v
        elif lead["stage"] == "won":
            won_inr += v
    period_leads = [lead for lead in leads if not since or (_parse(lead["created_at"]) or since) >= since]
    rnd = lambda d: {k: round(v, 2) for k, v in sorted(d.items(), key=lambda kv: -kv[1])}  # noqa: E731
    return {
        "period": period, "since": since.isoformat() if since else None,
        "count": sum(1 for r in rev if r["kind"] != "payout"),
        "total_inr": round(total_inr, 2), "total_usd": round(total_usd, 2),
        "by_agent": rnd(by["agent"]), "by_source": rnd(by["source"]), "by_kind": rnd(by["kind"]),
        "by_currency": rnd(by_currency), "paid_out_inr": round(paid_out_inr, 2),
        "unconverted_currencies": sorted(unconverted),
        "leads_new": len(period_leads), "lead_stages": stages,
        "pipeline_inr": round(pipeline_inr, 2), "won_inr": round(won_inr, 2),
        "followers_gained": followers, "usd_inr": fx["INR"],
    }


def _views(ins: dict) -> int:
    yt = ins.get("youtube") if isinstance(ins.get("youtube"), dict) else {}
    return int(ins.get("views") or 0) + int(yt.get("views") or 0)


def per_reel() -> list[dict]:
    """Every posted reel with views, attributed revenue/leads and ₹ per 1k views (best earners first)."""
    fx = rates()
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        reels = [dict(r) for r in conn.execute(
            "SELECT id, keyword, script_json, insights_json, posted_at FROM reels WHERE status='posted' ORDER BY id")]
        money: dict[int, float] = defaultdict(float)
        for r in _revenue(conn, None):
            if r["reel_id"] is not None:
                money[r["reel_id"]] += to_inr(r["amount"], r["currency"], fx) or 0.0
        leads: dict[int, int] = defaultdict(int)
        for r in conn.execute("SELECT reel_id FROM leads WHERE reel_id IS NOT NULL"):
            leads[r["reel_id"]] += 1
    out = []
    for r in reels:
        views = _views(_loads(r["insights_json"]))
        rev = round(money.get(r["id"], 0.0), 2)
        out.append({"reel_id": r["id"], "title": _loads(r["script_json"]).get("title") or "",
                    "keyword": r["keyword"] or "", "views": views, "revenue_inr": rev,
                    "leads": leads.get(r["id"], 0), "posted_at": r["posted_at"],
                    "inr_per_1k_views": round(rev / views * 1000, 2) if views else None})
    out.sort(key=lambda x: (-x["revenue_inr"], -x["leads"], x["reel_id"]))
    return out


# ---------------------------------------------------------------- lessons + advice
def money_lessons() -> list[str]:
    """Write 1-3 lessons about which topics earn, from real ledger data only. Empty when there is no money."""
    reels = per_reel()
    earners = [r for r in reels if r["revenue_inr"] > 0 or r["leads"] > 0]
    if not earners:
        return []
    by_kw: dict[str, dict] = defaultdict(lambda: {"rev": 0.0, "views": 0, "leads": 0, "best": None})
    for r in reels:
        k = by_kw[r["keyword"] or r["title"] or f"reel {r['reel_id']}"]
        k["rev"] += r["revenue_inr"]
        k["views"] += r["views"]
        k["leads"] += r["leads"]
        if k["best"] is None or r["revenue_inr"] > k["best"]["revenue_inr"]:
            k["best"] = r
    lessons: list[tuple[str, int]] = []
    total_rev, total_views = sum(r["revenue_inr"] for r in reels), sum(r["views"] for r in reels)
    with_views = {kw: k for kw, k in by_kw.items() if k["views"] and k["rev"] > 0}
    if with_views and total_views and len(by_kw) > 1:
        kw, k = max(with_views.items(), key=lambda kv: kv[1]["rev"] / kv[1]["views"])
        ratio = (k["rev"] / k["views"]) / (total_rev / total_views)
        if ratio >= 1.5:
            lessons.append((f"Money: '{kw}' topics earn {ratio:.1f}x per view vs average — make more", k["best"]["reel_id"]))
    top = earners[0]
    if top["revenue_inr"] > 0:
        lessons.append((f"Money: best earner is '{top['title'] or top['keyword']}' ({inr(top['revenue_inr'])}"
                        f"{f', {top['leads']} leads' if top['leads'] else ''}) — remake its angle", top["reel_id"]))
    lead_kw = max(by_kw.items(), key=lambda kv: kv[1]["leads"])
    if lead_kw[1]["leads"] >= 2:
        lessons.append((f"Money: '{lead_kw[0]}' reels bring Offdefault leads ({lead_kw[1]['leads']}) — keep a service CTA on them",
                        lead_kw[1]["best"]["reel_id"]))
    lessons = lessons[:3]
    with db.connect() as conn:
        have = {r["lesson"] for r in conn.execute("SELECT lesson FROM lessons WHERE lesson LIKE 'Money:%'")}
        for text, reel_id in lessons:
            if text not in have:
                conn.execute("INSERT INTO lessons (lesson, reel_id, created_at) VALUES (?,?,?)", (text, reel_id, db.now()))
    return [t for t, _ in lessons]


def agent_value(days: int = 30) -> dict[str, dict]:
    """Per agent: revenue (₹, last `days`) + open pipeline (₹, leads touched in last `days`)."""
    since, fx = _now() - timedelta(days=days), rates()
    out: dict[str, dict] = defaultdict(lambda: {"revenue": 0.0, "pipeline": 0.0})
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        for r in _revenue(conn, since):
            out[r["agent"]]["revenue"] += to_inr(r["amount"], r["currency"], fx) or 0.0
        for lead in conn.execute("SELECT * FROM leads"):
            touched = _parse(lead["updated_at"] or lead["created_at"])
            if lead["stage"] in OPEN_STAGES and touched and touched >= since:
                out[lead["agent"]]["pipeline"] += to_inr(lead["value"] or 0, lead["currency"], fx) or 0.0
    return dict(out)


def effort_advice() -> str:
    """Which agent deserves more of the owner's daily approvals (revenue + pipeline, last 30 days)."""
    vals = {a: v for a, v in agent_value().items() if v["revenue"] + v["pipeline"] > 0}
    if not vals:
        return "No revenue or pipeline in the last 30 days yet, so no agent stands out — approve items as they come."
    ranked = sorted(vals.items(), key=lambda kv: -(kv[1]["revenue"] + kv[1]["pipeline"]))
    a, v = ranked[0]
    text = (f"Give {a.title()} first look in the approvals: {inr(v['revenue'])} earned + "
            f"{inr(v['pipeline'])} pipeline in 30 days")
    if len(ranked) > 1:
        b, w = ranked[1]
        text += f" (next: {b.title()} {inr(w['revenue'] + w['pipeline'])})"
    return text + "."


# ---------------------------------------------------------------- reports
def _pretty_source(s: str) -> str:
    return s.split(":", 1)[0] if s.startswith(("affiliate:", "sponsor:")) else s


def weekly_report() -> str:
    """Plain-English Sunday Telegram text. Uses only ledger numbers; says so plainly when there are none."""
    s = summary("week")
    lines = []
    if s["count"] == 0:
        lines.append("Senna weekly: No sales yet this week — first money usually comes from affiliate links.")
    else:
        groups: dict[str, float] = defaultdict(float)
        for src, v in s["by_source"].items():
            groups[_pretty_source(src)] += v
        parts = ", ".join(f"{k} {inr(v)}" for k, v in sorted(groups.items(), key=lambda kv: -kv[1]))
        lines.append(f"Senna weekly: This week {inr(s['total_inr'])} (${s['total_usd']:,.0f}): {parts}.")
    if s["paid_out_inr"]:
        lines.append(f"Paid out to your account: {inr(s['paid_out_inr'])}.")
    open_leads = sum(s["lead_stages"].get(k, 0) for k in OPEN_STAGES)
    lines.append(f"Offdefault: {s['leads_new']} new lead{'s' if s['leads_new'] != 1 else ''} this week, "
                 f"{open_leads} open (pipeline {inr(s['pipeline_inr'])}).")
    if s["followers_gained"]:
        f = s["followers_gained"]
        lines.append(f"Followers: +{f['instagram']} Instagram" + (f", +{f['youtube']} YouTube" if f.get("youtube") else "") + ".")
    best = next((r for r in per_reel() if r["revenue_inr"] > 0), None)
    if best:
        lines.append(f"Best earner (all time): '{best['title'] or best['keyword']}' {inr(best['revenue_inr'])}"
                     + (f", {inr(best['inr_per_1k_views'])}/1k views" if best["inr_per_1k_views"] else "") + ".")
    lines.append(f"Advice: {effort_advice()}")
    return "\n".join(lines)


def summary_text(period: str = "month") -> str:
    """Short Telegram text for one period (used by /money)."""
    s = summary(period)
    label = {"week": "Last 7 days", "month": "This month", "all": "All time"}.get(period, period)
    if s["count"] == 0:
        head = f"{label}: no sales yet — first money usually comes from affiliate links."
    else:
        head = f"{label}: {inr(s['total_inr'])} (${s['total_usd']:,.2f}) from {s['count']} event(s)."
    lines = [head]
    if s["by_source"]:
        lines.append("By source: " + ", ".join(f"{k} {inr(v)}" for k, v in s["by_source"].items()))
    if s["by_agent"]:
        lines.append("By agent: " + ", ".join(f"{k} {inr(v)}" for k, v in s["by_agent"].items()))
    if s["paid_out_inr"]:
        lines.append(f"Paid out: {inr(s['paid_out_inr'])}")
    stages = ", ".join(f"{k} {v}" for k, v in s["lead_stages"].items() if v)
    lines.append(f"Pipeline {inr(s['pipeline_inr'])}" + (f" ({stages})" if stages else " (no leads yet)"))
    if s["unconverted_currencies"]:
        lines.append("Not converted (no FX rate): " + ", ".join(s["unconverted_currencies"]))
    return "\n".join(lines)


def command(cmd: str, arg: str) -> str:
    """Owner Telegram commands: /money [week|month|all]."""
    if cmd.lstrip("/").lower() != "money":
        return ""
    period = (arg or "month").strip().lower() or "month"
    if period not in ("week", "month", "all"):
        return "Use /money, /money week or /money all"
    return summary_text(period)


def morning() -> str:
    s = summary("month")
    return f"Senna: {inr(s['total_inr'])} so far this month · pipeline {inr(s['pipeline_inr'])}"


def tick() -> list[str]:
    """Once a day: refresh FX. On Sundays (IST) also write money lessons. Cheap, no LLM."""
    now = _now()
    today = now.date().isoformat()
    with db.connect() as conn:
        if db.kv_get(conn, "senna.last_day") == today:
            return []
        db.kv_set(conn, "senna.last_day", today)
    lines = [] if refresh_fx() else ["Senna: FX fetch failed, using cached/fixed rate"]
    if now.weekday() == 6:
        new = money_lessons()
        lines.append(f"Senna: {len(new)} money lesson(s) written" if new else "Senna: no money lessons yet (no attributed sales)")
    return lines


def sheet_tab() -> tuple[str, list[str], list[list]]:
    """'Money' tab: per-month, per-source table (newest month first)."""
    fx = rates()
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        rows = _revenue(conn, None)
    table: dict[tuple[str, str], list] = defaultdict(lambda: [0, 0.0, 0.0])
    for r in rows:
        at = _parse(r["at"])
        month = at.astimezone(_tz()).strftime("%Y-%m") if at else "?"
        cell = table[(month, r["source"])]
        cell[0] += 1
        cell[1] += to_inr(r["amount"], r["currency"], fx) or 0.0
        cell[2] += to_usd(r["amount"], r["currency"], fx) or 0.0
    out = [[m, src, n, round(i, 2), round(u, 2)] for (m, src), (n, i, u) in table.items()]
    out.sort(key=lambda x: (x[0], x[3]), reverse=True)
    return "Money", ["month", "source", "events", "inr", "usd"], out


def sheet_tabs() -> list[tuple[str, list[str], list[list]]]:
    """Three tabs: Money (ledger rows, newest first), Money by reel, Pipeline (leads)."""
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        rev = _revenue(conn, None, include_payouts=True)
        leads = [dict(r) for r in conn.execute("SELECT * FROM leads ORDER BY COALESCE(updated_at, created_at) DESC")]
    money = [[(r["at"] or "")[:10], r["agent"], r["source"], r["kind"], r["amount"], r["currency"],
              r["reel_id"] or "", r["note"] or ""] for r in rev]
    reels = [[r["reel_id"], r["title"], r["keyword"], r["views"], r["revenue_inr"], r["leads"],
              r["inr_per_1k_views"] if r["inr_per_1k_views"] is not None else ""] for r in per_reel()]
    pipe = [[lead["id"], lead["agent"], lead["kind"], lead["name"] or "", lead["company"] or "", lead["stage"],
             lead["score"] or "", lead["value"] or "", lead["currency"] or "", lead["reel_id"] or "",
             (lead["updated_at"] or lead["created_at"] or "")[:10]] for lead in leads]
    return [("Money", LEDGER_HEADER, money), ("Money by reel", REEL_HEADER, reels), ("Pipeline", LEAD_HEADER, pipe)]


def health() -> list[dict]:
    with db.connect() as conn:
        since = db.kv_get(conn, "senna.fx_fail_since") or ""
    days = (_now().date() - date.fromisoformat(since)).days if since else 0
    if days >= 3:
        return [{"check": "senna.fx", "status": "amber",
                 "detail": f"FX rate fetch failing for {days} days; using cached or fixed senna.usd_inr rate",
                 "fix": "Check https://open.er-api.com is reachable from Actions; set senna.usd_inr in settings.yaml"}]
    return [{"check": "senna.fx", "status": "green", "detail": "FX rates fresh", "fix": ""}]


# ---------------------------------------------------------------- team bus
def on_message(msg: dict) -> dict | None:
    """Team asks: 'money per reel' -> top 5 earners; 'revenue' / 'summary' {period} -> totals. Cheap, no LLM."""
    if msg.get("kind") not in ("request", "handoff"):
        return None
    subj, p = (msg.get("subject") or "").lower(), msg.get("payload") or {}
    if "per reel" in subj or "per_reel" in subj or "top earn" in subj:
        top = per_reel()[:5]
        text = "; ".join(f"#{r['reel_id']} {r['keyword'] or r['title']}: {inr(r['revenue_inr'])}, {r['leads']} leads"
                         for r in top) or "no posted reels yet"
        return {"text": f"Top earners: {text}", "reels": top}
    if any(w in subj for w in ("revenue", "summary", "money", "pipeline", "income")):
        period = p.get("period") if p.get("period") in ("week", "month", "all") else "week"
        s = summary(period)
        return {"text": f"This {period}: {inr(s['total_inr'])} (${s['total_usd']:,.0f}) from {s['count']} payment(s) · "
                        f"pipeline {inr(s['pipeline_inr'])} · {s['leads_new']} new lead(s)",
                "summary": {k: s[k] for k in ("period", "total_inr", "total_usd", "count", "pipeline_inr", "won_inr",
                                              "leads_new", "by_agent", "by_source")}}
    return {"text": "Senna can answer: 'revenue' / 'summary' {period: week|month|all}, 'money per reel'."}
