"""Diablo the strategist: every day he thinks about how to make Tempest bigger and richer, and asks the owner.

propose() (daily from the 2-hour check after pa.proposal_hour IST, or /propose any time) makes up to
pa.proposals_per_day concrete moves from the live facts and sends each with ✅ Approve / ❌ Skip buttons
(ledger approvals, so the existing ap:/rj: taps work). Nothing happens until he taps Approve. Then:
- reel:  our own reel on that topic is queued and started at once (it still needs his Approve to post);
- agent: the request goes to that agent on the bus (agents keep their own owner-approval rules);
- owner: Diablo sends him the steps (things only he can do: accounts, calls, payments);
- build: noted in the Claude Code backlog (`python -m diablo backlog`), because it needs real coding.
His approvals and skips are remembered, so the next ideas fit his taste better.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db, fmt, llm, telegram
from .config import settings
from .money import ledger

log = logging.getLogger("diablo.strategist")
ACTION = "diablo.proposal"
AGENTS = ("senna", "testarossa", "ultima", "carrera", "chiron", "miura", "zonda", "huayra", "veyron", "enzo", "monza")

PROMPT = """You are Diablo, strategist of Tempest, the owner's group of AI-run companies. Budget: $0 (free tiers only).
Goal: make Tempest bigger and earn more money, starting with what can move THIS WEEK.

LIVE FACTS:
{facts}

WHAT HE APPROVED BEFORE: {liked}
WHAT HE SKIPPED BEFORE: {skipped}
STILL WAITING FOR HIM (don't repeat): {pending}
{focus}
Propose {n} concrete, different moves. Each must be ONE of these kinds:
- "reel": a reel for Let Agents Work (payload: {{"topic": "..."}})
- "agent": a task for one agent: {agents} (payload: {{"agent": "...", "request": "what exactly to do"}})
- "owner": something only the owner can do in under 30 minutes (payload: {{"steps": ["...", "..."]}})
- "build": a code change to Diablo itself: a fix, a free loophole, an upgrade (payload: {{"what": "..."}});
  Diablo's own engineer builds it, so prefer these for $0 ways to make more, faster
Never propose spending money, spam, fake reviews, or contacting people without his tap.
JSON only: {{"moves": [{{"title": "short, punchy, max 90 chars", "why": "the expected win in numbers if you can",
"kind": "reel|agent|owner|build", "payload": {{...}}}}]}}"""


def _cfg() -> dict:
    return settings().get("pa", {}) or {}


def _local_now() -> datetime:
    return datetime.now(ZoneInfo(settings().get("timezone", "Asia/Kolkata")))


def _history() -> tuple[list[str], list[str], list[str]]:
    with db.connect() as conn:
        ledger.ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT title, status FROM approvals WHERE action=? ORDER BY id DESC LIMIT 40", (ACTION,))]
    liked = [r["title"] for r in rows if r["status"] in ("approved", "done")][:10]
    skipped = [r["title"] for r in rows if r["status"] == "rejected"][:10]
    pending = [r["title"] for r in rows if r["status"] == "pending"]
    return liked, skipped, pending


def due(now: datetime | None = None) -> bool:
    now = now or _local_now()
    with db.connect() as conn:
        last = db.kv_get(conn, "strategist_day")
    return last != now.date().isoformat() and now.hour >= int(_cfg().get("proposal_hour", 10))


def propose(focus: str = "", force: bool = False) -> int:
    """Think up moves and send them for approval. Returns how many were sent."""
    if not force and not due():
        return 0
    with db.connect() as conn:
        db.kv_set(conn, "strategist_day", _local_now().date().isoformat())
    liked, skipped, pending = _history()
    n = max(0, int(_cfg().get("proposals_per_day", 3)) - (len(pending) if not force else 0))
    if n == 0:
        return 0
    from . import pa

    try:
        plan = llm.ask_json(PROMPT.format(facts=pa._facts(), liked="; ".join(liked) or "nothing yet",
                                          skipped="; ".join(skipped) or "nothing yet", pending="; ".join(pending) or "none",
                                          focus=f"HE WANTS YOU TO FOCUS ON: {focus}\n" if focus else "",
                                          n=n, agents=", ".join(AGENTS)), max_tokens=2500)
    except Exception as e:  # noqa: BLE001
        log.warning("Strategist failed: %s", e)
        return 0
    sent = 0
    for m in (plan.get("moves") or [])[:n]:
        kind = m.get("kind")
        if kind not in ("reel", "agent", "owner", "build") or not m.get("title"):
            continue
        if kind == "agent" and (m.get("payload") or {}).get("agent") not in AGENTS:
            continue
        offer(m)
        sent += 1
    return sent


ICONS = {"reel": "🎬", "agent": "🤖", "owner": "👤", "build": "🛠", "code": "💻", "draft": "✍️"}


def offer(m: dict, company: str | None = None) -> int:
    """Send one move with Approve/Skip buttons (ledger approval). Returns the approval id."""
    kind = m["kind"]
    title = str(m["title"])[:120]
    detail = str(m.get("why") or "")
    payload = {"kind": kind, "title": title, **(m.get("payload") or {}), **({"company": company} if company else {})}
    if kind == "code":
        detail += f"\nRepo: {payload.get('repo')} · I open a pull request; nothing goes live until you tap Ship."
    aid = ledger.queue_approval("diablo", ACTION, title, detail, payload)
    telegram.send(fmt.Html(f"{ICONS[kind]} <b>{fmt.esc(title)}</b>\n{fmt.gist(detail)}"),
                  buttons=[[("✅ Approve", f"ap:{aid}"), ("❌ Skip", f"rj:{aid}")]])
    return aid


ENG_ACK = ["with my engineer now. Safe changes ship alone; risky ones come back to you.",
           "my engineer has it. You'll only hear back if it needs your tap.",
           "building. Tests must pass first; anything risky waits for your OK.",
           "on the bench. It ships itself if it's safe, or comes to you if not."]


@ledger.register_action(ACTION)
def execute(payload: dict) -> None:
    kind = payload.get("kind")
    if kind == "reel":
        topic = str(payload.get("topic") or payload.get("title"))[:280]
        with db.connect() as conn:
            q = json.loads(db.kv_get(conn, "queue", "[]"))
            db.kv_set(conn, "queue", json.dumps(q + [topic]))
        from .ceo import start_make_now

        started = start_make_now()
        telegram.send(f"🎬 {topic}\n" + ("Started; it reaches you for approval in ~10 min." if started
                                          else "Queued; it reaches you for approval soon."))
    elif kind == "agent":
        from .agents import orchestrator

        mid = orchestrator.send("diablo", payload["agent"], payload.get("title", "Owner-approved task")[:120],
                                str(payload.get("request") or ""), payload={"owner_approved": True})
        telegram.send(f"🤖 Sent to {payload['agent'].title()}. You'll see it on the HQ page"
                      + ("." if mid else " once today's message cap resets."))
    elif kind == "owner":
        from .pa import title

        if not any(str(s).strip() for s in payload.get("steps") or []):  # 15 Dec: he got an empty "Your part"
            telegram.send(f"👤 {payload.get('title') or 'That one'}: no steps came with it, so there is nothing for you to do.")
            return
        steps = "\n".join(f"{i}. {fmt.esc(s)}" for i, s in enumerate(payload.get("steps") or [], 1))
        telegram.send(fmt.Html(f"👤 <b>Your part, {fmt.esc(title())}</b>\n{steps}"))
    elif kind == "build":
        from . import engineer

        job = engineer.queue(str(payload.get("what") or payload.get("title")), "proposal")
        if job["status"] == "exists":  # the engineer just told him what already does it
            return
        telegram.send("🛠 Job #" + str(job["id"]) + ": " + telegram.vary("eng_ack", ENG_ACK))
    elif kind == "draft":  # a company CEO writes it now and hands it to him (nothing is sent anywhere)
        from . import companies

        text = companies.draft(str(payload.get("company") or ""), str(payload.get("title") or ""),
                               str(payload.get("request") or payload.get("title") or ""))
        telegram.send(fmt.Html(f"\u270d\ufe0f <b>{fmt.esc(payload.get('title', 'Draft'))}</b>\n\n{fmt.esc(text)}\n\n"
                               "<i>Ready to use. Tell the company's CEO what to change: /ceo &lt;company&gt;: ...</i>"))
    elif kind == "code":  # a company's own repo: always a pull request that waits for his Ship tap
        from . import engineer

        job = engineer.queue(str(payload.get("what") or payload.get("title")), "company",
                             detail=str(payload.get("title") or ""), repo=str(payload.get("repo") or ""))
        telegram.send("💻 Job #" + str(job["id"]) + f" in {payload.get('repo')}: I'll open a pull request "
                      "and send it to you to Ship or Drop.")
    else:
        raise ValueError(f"unknown move kind {kind}")


def add_backlog(what: str) -> None:
    """Something needs new code: Diablo's engineer takes it (kept in cc_backlog too, for the record)."""
    try:
        from . import engineer

        engineer.queue(what, "backlog")
    except Exception as e:  # noqa: BLE001
        log.warning("Engineer queue failed: %s", e)
    with db.connect() as conn:
        items = json.loads(db.kv_get(conn, "cc_backlog") or "[]")
        items.append({"what": what[:500], "at": datetime.now(timezone.utc).isoformat()})
        db.kv_set(conn, "cc_backlog", json.dumps(items[-50:]))


def backlog() -> list[dict]:
    with db.connect() as conn:
        return json.loads(db.kv_get(conn, "cc_backlog") or "[]")
