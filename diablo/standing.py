"""Standing work: no agent sits idle. When an agent's own schedule gave it nothing to do today, Diablo hands it
one useful job from its standing list (settings team.standing_work, rotating), done on the free brain pool.

The result is a DRAFT kept in kv "standing_work" (shown on Tempest HQ and fed to Diablo's daily proposals).
Nothing is posted, sent or bought: anything public, money or a first contact still needs the owner's tap,
which happens when Diablo turns a draft into a proposal.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from . import db, llm
from .config import settings

log = logging.getLogger("diablo.standing")
KV = "standing_work"

DEFAULT_WORK: dict[str, list[str]] = {
    "senna": ["Find one way to earn money from what Tempest already has (reels, guides, leads, audience). "
              "Give the expected rupees and the first step.",
              "Spot one cost or time leak in how Tempest runs and how to remove it for free."],
    "monza": ["Check our tools and subscriptions for one free replacement or one free tier we are not using."],
    "testarossa": ["Pick one of the 50 industries and write 3 short cold-DM openers for Offdefault's AI-agent "
                   "service, plus exactly who to target and where to find them (drafts only, never sent).",
                   "Write one 'scenario reel' idea showing an AI agent saving a specific business 10 hours a week."],
    "ultima": ["Outline one Gumroad digital product: title, what's inside, price in rupees, who buys it and why now."],
    "carrera": ["Pick one brand or affiliate program that fits our audience and draft a short pitch (draft only)."],
    "chiron": ["From our cross-post numbers, suggest one change to where or when we post for more reach."],
    "miura": ["Draft a 150-word newsletter section from our best recent reel, with a subject line.",
              "Write one short community post that starts a conversation with our followers (draft only)."],
    "zonda": ["Find the fastest free path to our next monetisation threshold, with a daily target."],
    "huayra": ["List 5 questions people search about AI agents that our guides should answer, each with an SEO "
               "title under 60 characters."],
    "veyron": ["Draft 3 long-video ideas: title, first-10-seconds hook, and the promise to the viewer."],
    "enzo": ["Name one free tool, API or trick that would let Tempest make more content for $0, and how to use it."],
}

PROMPT = """You are {agent}, {role}, an AI agent in Tempest, the owner's group of AI-run companies. Budget: $0.
LIVE FACTS:
{facts}

YOUR STANDING JOB TODAY: {task}

Do the job now, concretely, using the facts (don't invent numbers; say what's unknown).
Return JSON only: {{"title": "what you produced, max 80 chars", "output": "the work itself, max 1200 chars",
"next_step": "the one action that would turn this into results", "needs_owner": true or false}}"""


def _cfg() -> dict:
    return settings().get("team", {}) or {}


def tasks(agent: str) -> list[str]:
    return list((_cfg().get("standing_work") or {}).get(agent) or DEFAULT_WORK.get(agent) or [])


def _today() -> str:
    return datetime.now(ZoneInfo(settings().get("timezone", "Asia/Kolkata"))).date().isoformat()


def due(agent: str) -> bool:
    with db.connect() as conn:
        return bool(tasks(agent)) and db.kv_get(conn, f"standing_day:{agent}") != _today()


def recent(n: int = 20) -> list[dict]:
    with db.connect() as conn:
        return json.loads(db.kv_get(conn, KV) or "[]")[-n:]


def work(agent: str) -> str | None:
    """Do one standing job for this agent. Returns the HQ line, or None when nothing was due."""
    if not due(agent):
        return None
    todo = tasks(agent)
    with db.connect() as conn:
        n = int(db.kv_get(conn, f"standing_idx:{agent}", "0") or 0)
        db.kv_set(conn, f"standing_day:{agent}", _today())  # once a day, even if it fails (free quota is small)
        db.kv_set(conn, f"standing_idx:{agent}", str(n + 1))
    task = todo[n % len(todo)]
    from . import pa, team

    mod = team.load(agent)
    role = getattr(mod, "ROLE", "") if mod else ""
    res = llm.ask_json(PROMPT.format(agent=agent.title(), role=role or "a Tempest agent", facts=pa._facts()[:3000],
                                     task=task), max_tokens=1500)
    if not isinstance(res, dict) or not res.get("output"):
        raise ValueError("no usable work came back")
    item = {"agent": agent, "task": task[:200], "title": str(res.get("title") or task)[:100],
            "output": str(res["output"])[:1500], "next_step": str(res.get("next_step") or "")[:300],
            "needs_owner": bool(res.get("needs_owner")), "at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    with db.connect() as conn:
        items = json.loads(db.kv_get(conn, KV) or "[]")
        db.kv_set(conn, KV, json.dumps((items + [item])[-60:]))
    return f"{agent.title()}: standing work done: {item['title']}"


def run(idle: list[str], seconds_left: float) -> list[str]:
    """Give idle agents their standing job while time is left (about 40 s each on the free pool)."""
    import time

    lines, start = [], time.monotonic()
    for agent in idle:
        if time.monotonic() - start > seconds_left - 40:
            break
        if not due(agent):
            continue
        try:
            line = work(agent)
        except Exception as e:  # noqa: BLE001
            log.warning("Standing work for %s failed: %s", agent, e)
            continue
        if line:
            lines.append(line)
    return lines
