"""Free web lookups for the fact-checker.

DuckDuckGo (ddgs) first; it often returns nothing from cloud servers such as GitHub Actions,
so Gemini's built-in Google Search grounding (free tier) is the fallback.
"""
from __future__ import annotations

import logging

log = logging.getLogger("diablo.search")


GROUNDED_PROMPT = """Search the web and report, for each claim below, what current sources say about it
(true, false, outdated or unclear), with the source URL for each. Today is {today}. Be brief.

{claims}"""


def _grounded(claims: list[str]) -> str:
    from datetime import date

    from . import llm

    try:
        return llm.grounded(GROUNDED_PROMPT.format(today=date.today().isoformat(),
                                                   claims="\n".join(f"- {c}" for c in claims[:8])))
    except Exception as e:
        log.info("Grounded search failed: %s", e)
        return "(no web results; judge from what you know and flag anything uncertain)"


def snippets_for(claims: list[str], per_claim: int = 3) -> str:
    if not claims:
        return "(no claims)"
    try:
        from ddgs import DDGS
    except ImportError:
        return _grounded(claims)
    out, found = [], 0
    with DDGS() as ddg:
        for claim in claims[:8]:
            try:
                results = list(ddg.text(claim, max_results=per_claim))
            except Exception as e:  # rate limits or network: judge without it
                log.info("Search failed for %r: %s", claim, e)
                results = []
            found += len(results)
            out.append(f"Claim: {claim}")
            out.extend(f"  - {r.get('title')}: {r.get('body')} ({r.get('href')})" for r in results)
    if found == 0:
        return _grounded(claims)
    return "\n".join(out)
