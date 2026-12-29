"""Script agent + fact-check loop + guide writer.

1. Writes a 40-50 second script on a hook that already won.
2. A second check flags any fact it can't back up and sends it back for a rewrite.
3. Writes the free step-by-step guide that gets DM'd to people who comment the keyword.
"""
from __future__ import annotations

import json
import logging
import re

from .. import craft, llm, search
from ..config import GUIDES_DIR, settings
from ..db import connect, now, to_json

log = logging.getLogger("diablo.script")

STYLES = {
    "anime": (
        "Original shonen-anime style illustration: bold dynamic action poses, sharp cel shading, "
        "speed lines and a glowing energy aura on key moments, dramatic low and high camera angles, vertical 9:16. "
        "Palette: near-black {background} backgrounds, mint {primary} glows, pink {accent} only for small highlights. "
        "When the mascot appears, draw {mascot}. Original characters only: never existing anime characters "
        "or their outfits, headbands, hats, symbols or signature looks; no logos or brands."
    ),
    "blocky3d": "Blocky 3D low-poly toy style, bright colours, vertical 9:16 frame.",
    "linocut": "Linocut print style, bold black lines, two accent colours, vertical 9:16 frame.",
    "stickfigure": "Simple hand-drawn stick figures on off-white paper, one accent colour, vertical 9:16 frame.",
}

SCRIPT_PROMPT = """Write a faceless short-form video script for {brand} ({handle}).
Voice: {voice}
Audience: {audience}

Topic: {topic}
Angle: {angle}
Comment keyword for the free guide: {keyword}

Hooks that already won in this niche (use one of these patterns for the opening line,
adapted to our topic, preferring type "{hook_type}"):
{hooks}

Lessons from our own past reels:
{lessons}

Rules:
- {seconds} seconds spoken: {min_words} to {max_words} words of narration in total. Count them.
- Line 1 is the hook. It must work in under 3 seconds and be about THIS topic (not a related one).
  No greetings or filler openers ("Hey guys", "So", "In this video", "Did you know").
{checklist}
- Concrete: name real tools, real steps, real costs. No hype, no income claims.
- Only state facts you are confident are true today. List every factual claim separately.
- End with: Comment "{keyword}" and I'll send you the full guide.
{scene_rules}
- The visual changes on every spoken line; nothing on screen is static.
- The viewer is the main character, the tool is the vehicle.
{humanizer}

{retention}
{feedback}
Return JSON:
{{"title": str (YouTube Shorts title, max 70 chars),
  "hook": str,
  "scenes": [{scene_schema}],
  "caption": str (Instagram caption, 2-4 short lines + the comment CTA),
  "hashtags": [str, max 5],
  "claims": [str]}}"""

FACTCHECK_PROMPT = """You are a strict fact-checker for a short video about AI tools and agents.
Today's date: {today}. Check each claim below against the search results and what you know.

A claim FAILS if it is false, outdated, exaggerated, or you cannot back it up
(prices, free tiers, feature names, model names, limits, statistics are the usual problems).

Script narration:
{narration}

Claims:
{claims}

Web search results:
{evidence}

Return JSON: {{"passed": bool, "issues": [{{"claim": str, "problem": str, "fix": str}}], "sources": [str]}}"""

GUIDE_PROMPT = """Write the free step-by-step guide that viewers get by commenting "{keyword}".
Brand: {brand}. Voice: {voice}
Reel topic: {topic}
Reel script: {narration}

Write it in Markdown:
- A title and one-line promise
- What you need (tools, accounts, cost: say clearly what's free)
- Numbered steps a non-coder can follow, with exact settings/prompts to copy
- Common mistakes and fixes
- A short "next step" line inviting them to follow {handle}
Only include facts that are true and current; if unsure, say how to check.
Return only the Markdown."""


HUMANIZE_PROMPT = """Edit this short-video script so it sounds like a person talking, not an AI.
{rules}
Change wording only. Keep every scene, every visual, the hook's meaning, the comment keyword
and every factual claim exactly as true as it is now. Do not add facts.

Script JSON:
{script}

Return the same JSON structure with only narration, hook, on_screen_text and caption edited."""


def humanize(script: dict) -> dict:
    """Final pass from the humanizer skill. Falls back to the original if the edit breaks the shape."""
    try:
        edited = llm.ask_json(
            HUMANIZE_PROMPT.format(rules=craft.HUMANIZER_RULES, script=json.dumps(script, ensure_ascii=False)),
            tier="smart",
            max_tokens=3000,
        )
    except Exception as e:  # never lose a fact-checked script to a style pass
        log.info("Humanize pass skipped: %s", e)
        return script
    if not isinstance(edited, dict) or len(edited.get("scenes", [])) != len(script.get("scenes", [])):
        return script
    for i, scene in enumerate(edited["scenes"]):
        for k in ("visual", "section", "counter", "accent"):
            if k in script["scenes"][i]:
                scene[k] = script["scenes"][i][k]
    edited["claims"] = script.get("claims", [])
    edited["hashtags"] = script.get("hashtags", edited.get("hashtags", []))
    return edited


def _planner_notes() -> str:
    """Self-correction notes from the Planner (prefer/avoid), if any."""
    try:
        from .planner import prompt_notes

        notes = prompt_notes()
    except Exception:
        notes = ""
    try:  # what our best reel on each platform did, concretely
        from . import analytics, patterns

        notes = "\n".join(x for x in (notes, patterns.guidance(analytics.performance(min_hours=48))) if x)
    except Exception:  # noqa: BLE001 - no numbers yet: the script is written without them
        pass
    return f"\n{notes}" if notes else ""


def scene_rules() -> str:
    if settings()["content"].get("style") == "motion":
        from ..production.motion import CATALOG

        return ("- 8 to 12 scenes, ONE spoken sentence each (short lines, 6-14 words).\n"
                "- section: a 2-3 word lowercase label for the part of the story (e.g. \"the problem\", \"step 1\", \"the result\"); "
                "consecutive scenes in the same part share it. 3-5 parts in total.\n"
                "- counter: a short uppercase tag for the top-right corner that changes as the story moves "
                "(e.g. \"AGENTS 3\", \"STEP 2/4\", \"COST $0\").\n"
                "- accent: 1 word (rarely 2) copied exactly from that scene's narration to highlight.\n"
                "- delivery: how the voice actor says this line, 3-8 words (e.g. \"shocked, then a slow reveal\", "
                "\"excited and fast\", \"quiet, almost a secret\", \"proud, big finish\"). Vary it: real emotion.\n" + CATALOG)
    return ("- 6 to 10 scenes. Each scene has narration and a visual description for one illustrated frame.\n"
            f"  Visual style for every frame: {style_prompt()}")


def scene_schema() -> str:
    if settings()["content"].get("style") == "motion":
        return '{{"narration": str, "section": str, "counter": str, "accent": [str], "delivery": str, "visual": {{"type": str, ...}}, "on_screen_text": str (max 6 words)}}'.replace("{{", "{").replace("}}", "}")
    return '{"narration": str, "visual": str, "on_screen_text": str (max 6 words)}'


def style_prompt() -> str:
    """The visual style for every frame, filled with the brand palette and mascot anchor."""
    s = settings()
    pal = s["brand"].get("palette", {})
    return STYLES.get(s["content"]["style"], STYLES["anime"]).format(
        background=pal.get("background", "#0A0A0A"), primary=pal.get("primary", "#3DFFB3"),
        accent=pal.get("accent", "#FF3D7F"),
        mascot=" ".join(s["brand"].get("mascot", {}).get("anchor", "the brand mascot").split()),
    )


def _narration(script: dict) -> str:
    return " ".join(s.get("narration", "") for s in script.get("scenes", []))


def _top_hooks(db, preferred: str, n: int = 8) -> list[dict]:
    rows = db.execute(
        """SELECT * FROM hooks ORDER BY (hook_type = ?) DESC, multiplier DESC, used_count ASC LIMIT ?""",
        (preferred, n),
    ).fetchall()
    return [dict(r) for r in rows]


def _as_check(raw) -> dict:
    """The fact-check answer as {"passed": bool, "issues": [...]}, whatever shape the model returned (a list of
    issues, a list holding the object, or nothing). Not passed unless it plainly says so."""
    if isinstance(raw, list):
        obj = next((x for x in raw if isinstance(x, dict) and "passed" in x), None)
        raw = obj if obj is not None else {"passed": False, "issues": [x for x in raw if isinstance(x, dict)]}
    if not isinstance(raw, dict):
        return {"passed": False, "issues": []}
    issues = raw.get("issues")
    return {**raw, "passed": raw.get("passed") is True, "issues": issues if isinstance(issues, list) else []}


def write(reel_id: int) -> dict:
    s = settings()
    c = s["content"]
    with connect() as db:
        reel = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        if not reel:
            raise ValueError(f"Reel {reel_id} not found")
        plan = json.loads(reel["plan_json"])
        hooks = _top_hooks(db, plan.get("preferred_hook_type", ""))
        lessons = [r["lesson"] for r in db.execute("SELECT lesson FROM lessons ORDER BY id DESC LIMIT 10")]

        hooks_text = "\n".join(
            f'- [{h["hook_type"]}] "{h["hook_text"]}" (pattern: {h["template"]}; {h["multiplier"]}x)' for h in hooks
        ) or "- (hook bank empty: write a strong hook from scratch)"
        feedback, script, check = "", None, {"passed": False}
        best = None  # (score, script, check): keep the best draft, not just the last one
        min_scenes = 8 if c.get("style") == "motion" else 1

        for attempt in range(1, c["max_rewrites"] + 2):
            script = llm.ask_json(
                SCRIPT_PROMPT.format(
                    brand=s["brand"]["name"], handle="@" + s["brand"]["instagram"], voice=s["brand"]["voice"].strip(),
                    audience=s["brand"]["audience"].strip(), topic=plan.get("topic"), angle=plan.get("angle"),
                    keyword=reel["keyword"], hook_type=plan.get("preferred_hook_type", "any"), hooks=hooks_text,
                    lessons=("\n".join(f"- {l}" for l in lessons) or "- (none yet)") + _planner_notes(),
                    seconds=c["target_seconds"], max_words=c["max_words"], min_words=c.get("min_words", 90),
                    scene_rules=scene_rules(), scene_schema=scene_schema(),
                    feedback=feedback, checklist=craft.HOOK_CHECKLIST, humanizer=craft.HUMANIZER_RULES, retention=craft.RETENTION_RULES,
                ),
                tier="smart",
                max_tokens=3000,
            )
            words = len(_narration(script).split())
            check = llm.ask_json(
                FACTCHECK_PROMPT.format(
                    today=now()[:10], narration=_narration(script),
                    claims="\n".join(f"- {cl}" for cl in script.get("claims", [])) or "- (none listed)",
                evidence=search.snippets_for(script.get("claims", []))
                if s["models"].get("factcheck_web_search") else "(search off)",
                ),
                tier="smart",
                max_tokens=2500,
            )
            check = _as_check(check)
            too_long = words > c["max_words"] * 1.15
            too_short = words < c.get("min_words", 0) * 0.85
            few_scenes = len(script.get("scenes", [])) < min_scenes
            hook = (script.get("scenes") or [{}])[0].get("narration", "").lower()
            weak_hook = hook.startswith(("hey", "hi ", "hello", "so ", "in this video", "did you know", "what's up"))
            score = (2 if check.get("passed") else 0) + (1 if not (too_long or too_short or few_scenes or weak_hook) else 0) \
                - abs(words - (c.get("min_words", 0) + c["max_words"]) / 2) / 1000
            if best is None or score > best[0]:
                best = (score, script, check)
            log.info("Reel %d attempt %d: %d words, fact-check passed=%s", reel_id, attempt, words, check.get("passed"))
            if check.get("passed") and not too_long and not too_short and not few_scenes and not weak_hook:
                break
            problems = [f"- {i.get('claim', '')}: {i.get('problem', '')} -> {i.get('fix', '')}" for i in check.get("issues", [])
                        if isinstance(i, dict)]
            if too_long:
                problems.append(f"- The narration is {words} words; cut it to {c['max_words']} or fewer.")
            if too_short:
                problems.append(f"- The narration is only {words} words; write {c.get('min_words')} to {c['max_words']} "
                                "(add a concrete step, example or result, not filler).")
            if weak_hook:
                problems.append("- The first line opens with a greeting or filler. Start straight on the result or surprise.")
            if few_scenes:
                problems.append(f"- Only {len(script.get('scenes', []))} scenes; use {min_scenes} to 12, one sentence each.")
            feedback = "\nThe previous draft was rejected. Fix these problems:\n" + "\n".join(problems) + "\n"

        _, script, check = best
        status = "scripted" if check.get("passed") else "needs_review"
        script = humanize(script)
        from .. import qc

        script, check["qc"] = qc.check_script(script)  # Huracan: counts, repeats, typos, CTA; one redo; rest -> card
        guide_md = llm.ask(
            GUIDE_PROMPT.format(
                keyword=reel["keyword"], brand=s["brand"]["name"], voice=s["brand"]["voice"].strip(),
                topic=plan.get("topic"), narration=_narration(script), handle="@" + s["brand"]["instagram"],
            ),
            tier="smart",
            max_tokens=3000,
        )
        GUIDES_DIR.mkdir(exist_ok=True)
        slug = re.sub(r"[^a-z0-9]+", "-", reel["keyword"].lower()).strip("-")
        guide_path = GUIDES_DIR / f"{reel_id:04d}-{slug}.md"
        guide_path.write_text(guide_md, encoding="utf-8")

        if hooks:
            db.execute("UPDATE hooks SET used_count = used_count + 1 WHERE id=?", (hooks[0]["id"],))
        db.execute(
            """UPDATE reels SET script_json=?, factcheck_json=?, guide_path=?, status=?, hook_id=?, updated_at=? WHERE id=?""",
            (to_json(script), to_json(check), str(guide_path), status, hooks[0]["id"] if hooks else None, now(), reel_id),
        )
        db.execute("UPDATE content_map SET status='made', updated_at=? WHERE id=?", (now(), reel["topic_id"]))
    return {"reel_id": reel_id, "status": status, "script": script, "factcheck": check, "guide": str(guide_path)}
