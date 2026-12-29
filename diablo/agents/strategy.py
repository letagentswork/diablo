"""Strategy agent: pick today's topic, one that already worked for a competitor and
that Let Agents Work hasn't made yet, steered by past lessons."""
from __future__ import annotations

import logging

from .. import llm
from ..config import settings
from ..db import connect, now, to_json
from . import weak_topics

log = logging.getLogger("diablo.strategy")

PICK_PROMPT = """You are the content strategist for {brand}, a faceless Instagram/YouTube Shorts account.
Niche: {niche}
Audience: {audience}

Pick ONE topic for today's reel from the candidate ideas below. Each idea already went viral
for a competitor (score = how many times above that account's normal views).

Rules:
- Do not pick anything that overlaps with a topic we already made (list below).
- Prefer high scores, but prefer a topic our audience can actually copy and use.
- Follow the lessons we learned from our own reels.
- Give it OUR angle: concrete tools, a real workflow, what it costs. Do not copy the competitor.
- {keyword_rule}

Candidate ideas (id | score | topic | summary | source):
{ideas}

Topics we already made:
{made}

Lessons from our own reels:
{lessons}

Return JSON: {{"idea_id": int, "topic": str, "angle": str, "keyword": str,
"preferred_hook_type": str, "why": str}}"""


def keyword_pool() -> list[str]:
    c = settings()["content"]
    pool = c.get("keyword_pool") or ([c["fixed_keyword"]] if c.get("fixed_keyword") else [])
    return [str(k).upper() for k in pool if str(k).strip()]


def keyword_rule() -> str:
    pool = keyword_pool()
    if pool:
        return ("Choose the comment keyword viewers type to get the free guide FROM THIS LIST ONLY (the DM tool listens "
                f"for exactly these): {', '.join(pool)}. Pick the one that fits this topic best.")
    return (f"Choose a one-word comment keyword (uppercase, max {settings()['content']['comment_keyword_max_len']} "
            "letters) that viewers comment to get the free guide.")


def pick_keyword(db, suggested: str) -> str:
    """With a keyword pool (partner DM tool rule), every reel's keyword must come from it.
    Use the model's pick if it's in the pool and wasn't used on the last reel; else the least recently used."""
    pool = keyword_pool()
    if not pool:
        return suggested or "AGENT"
    recent = [r[0] for r in db.execute("SELECT keyword FROM reels WHERE parent_id IS NULL ORDER BY id DESC LIMIT 20")]
    if suggested in pool and (not recent or recent[0] != suggested):
        return suggested
    last_used = {k: (recent.index(k) if k in recent else 999) for k in pool}
    return max(pool, key=lambda k: (last_used[k], -pool.index(k)))


def run(manual_topic: str | None = None) -> int:
    """Create a planned reel and return its id."""
    s = settings()
    with connect() as db:
        made = [r["topic"] for r in db.execute(
            "SELECT topic FROM content_map WHERE status IN ('planned','made','posted') ORDER BY id DESC LIMIT 60"
        )]
        lessons = [r["lesson"] for r in db.execute("SELECT lesson FROM lessons ORDER BY id DESC LIMIT 15")]

        if manual_topic:
            cur = db.execute(
                "INSERT INTO content_map (topic, source, score, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
                (manual_topic, "manual", 0, "idea", now(), now()),
            )
            ideas = [db.execute("SELECT * FROM content_map WHERE id=?", (cur.lastrowid,)).fetchone()]
        else:
            ideas = db.execute(
                "SELECT * FROM content_map WHERE status='idea' ORDER BY score DESC, id DESC LIMIT 25"
            ).fetchall()
            weak = weak_topics.dropped(db)  # kinds nobody watched; a topic he types himself is always made
            ideas = [i for i in ideas if not weak_topics.blocked(i["topic"], weak)]
        if not ideas:
            raise RuntimeError("No ideas in the content map yet. Run research and hooks first, or give a topic.")

        plan = llm.ask_json(
            PICK_PROMPT.format(
                brand=s["brand"]["name"], niche=s["brand"]["niche"], audience=s["brand"]["audience"].strip(),
                keyword_rule=keyword_rule(),
                ideas="\n".join(f"{i['id']} | {i['score']:.1f}x | {i['topic']} | {i['summary'] or ''} | {i['source']}" for i in ideas),
                made="\n".join(f"- {m}" for m in made) or "- (none yet)",
                lessons="\n".join(f"- {l}" for l in lessons) or "- (none yet)",
            ),
            tier="smart",
            max_tokens=1200,
        )
        valid_ids = {i["id"] for i in ideas}
        idea_id = plan.get("idea_id") if plan.get("idea_id") in valid_ids else ideas[0]["id"]
        plan["keyword"] = "".join(ch for ch in str(plan.get("keyword", "AGENT")).upper() if ch.isalnum())[
            : s["content"]["comment_keyword_max_len"]
        ]
        plan["keyword"] = pick_keyword(db, plan["keyword"])

        db.execute("UPDATE content_map SET status='planned', updated_at=? WHERE id=?", (now(), idea_id))
        cur = db.execute(
            "INSERT INTO reels (topic_id, keyword, status, plan_json, created_at, updated_at) VALUES (?,?,?,?,?,?)",
            (idea_id, plan["keyword"], "planned", to_json(plan), now(), now()),
        )
        log.info("Planned reel %d: %s (keyword %s)", cur.lastrowid, plan.get("topic"), plan["keyword"])
        return cur.lastrowid
