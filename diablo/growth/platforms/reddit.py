"""Reddit: drafts only. Diablo NEVER posts to Reddit; the owner posts the draft by hand.

Most AI subreddits ban self-promotion and many remove posts with links in the body, so drafts are
value-first (the whole workflow written out), with no link unless the subreddit allows it.
"""
from __future__ import annotations

from pathlib import Path

from ... import llm

NAME = "reddit"
LIMIT = 40000
SECRETS: list[str] = []
DRAFT_ONLY = True

# Rules summarised from each sub's sidebar; re-check before posting (they change).
SUBREDDITS = {
    "AI_Agents": "Value-first posts welcome; no direct self-promo; links only in comments if asked.",
    "automation": "Share how-tos and builds; no spam or affiliate links; flair the post.",
    "nocode": "Tutorials and showcases OK; disclose your own tools; avoid link-only posts.",
    "ChatGPTPro": "Detailed, useful workflows; no low-effort promo; links rarely allowed.",
}


def missing() -> list[str]:
    return []


def post(video: Path | None, text: str, ctx: dict) -> dict:
    raise RuntimeError("Reddit is draft-only: the owner posts by hand")


def metrics(remote_id: str) -> dict:
    return {}


def drafts(script: dict, subs: list[str], link: str = "") -> list[dict]:
    """[{subreddit, title, body, link_allowed}] written in one LLM call."""
    rules = "\n".join(f"- r/{s}: {SUBREDDITS.get(s, 'Read the sidebar rules first; no self-promo.')}" for s in subs)
    prompt = (
        "Write one Reddit post per subreddit below, based on this reel script. Value first: explain the whole "
        "workflow so the post is useful on its own, plain text, no hashtags, no emojis, no hype, no call to "
        "follow. Never put a link in the body unless the rule says links are fine; never mention Instagram.\n"
        f"Subreddit rules:\n{rules}\n\nReel title: {script.get('title')}\nHook: {script.get('hook')}\n"
        f"Narration: {' '.join(s.get('narration', '') for s in script.get('scenes', []))}\n"
        f"Optional link (only if allowed): {link}\n\n"
        'JSON: {"posts": [{"subreddit": "...", "title": "...", "body": "...", "link_allowed": false}]}')
    try:
        posts = llm.ask_json(prompt, tier="smart", max_tokens=3000).get("posts", [])
    except Exception:  # noqa: BLE001 - a plain fallback draft is still useful
        posts = []
    by_sub = {p.get("subreddit", "").removeprefix("r/"): p for p in posts if isinstance(p, dict)}
    out = []
    for s in subs:
        p = by_sub.get(s) or {"title": script.get("title") or "A workflow I use",
                              "body": "\n\n".join(x.get("narration", "") for x in script.get("scenes", []))}
        out.append({"subreddit": s, "title": p.get("title", "")[:300], "body": p.get("body", ""),
                    "link_allowed": bool(p.get("link_allowed"))})
    return out
