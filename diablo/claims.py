"""CEOs and officers must not state unproven things as fact (owner's list, 29 Dec: two approvals said letters of intent
were signed; nothing Diablo knows says so). Rule check, no model: a claim of something done with an outside party has to
be in what the owner told us, else it is marked and never goes through Approve all."""
from __future__ import annotations

import re

WHO = r"(?:clients?|customers?|users?|clinics?|hosts?|partners?|investors?|hotels?|members?)"
MONEY = r"(?:[₹$€£]\s?\d[\d,.]*|rs\b|inr\b|seed|pre-seed|funding|funds|money|capital|round|investment|\d[\d,.]*\s*(?:k|lakhs?|l|cr|crores?|m|million)\b)"
CLAIM = re.compile(
    r"\b(?<!-)(?:signed(?![- ](?:in|out|off|urls?|cookies?|tokens?|commits?|requests?|certificates?)\b)"
    r"|LOIs?|letters? of intent|MoUs?|partnered with|partnership with|onboarded"
    r"|closed (?:a|the|our|first|one|two|three|four|five|\d+) (?:\w+ )?(?:deals?|rounds?|clients?|sales?)"
    rf"|won (?:a|the|our|first|one|two|three|four|five|\d+) (?:\w+ )?(?:contracts?|deals?|{WHO})"
    rf"|paying {WHO}|(?:is|are|became|become) (?:now )?(?:a|our)(?: \w+)? (?:client|customer|partner)s?"
    rf"|(?:we|already) have \d+ (?:\w+ )?{WHO}|our \d+ (?:\w+ )?{WHO}"
    r"|agreed to (?:a |the |our )?(?:\w+ )?(?:pilot|trial|deal|terms|partner\w*)"
    rf"|raised (?:(?:a|our|the|first) )?{MONEY}"
    r"|secured(?! (?:(?:the|our|a|all) )?(?:\w+ )?(?:endpoints?|login|servers?|sites?|websites?|apis?|tokens?|keys?|connections?|databases?|pages?|forms?|routes?|repos?)\b)"
    r"|funded|pilot (?:is )?(?:live|running|started))(?!\w)", re.I)
PLAN = re.compile(r"\b(?:draft|get|template|until|no|0|zero|into|not|never|none|without|if|once|target|aim|goal|need|seek|request|want|plan|"
                  r"write|prepare|propose|pending|awaiting|create|find|win|land|reach|attract|send|review|offer|sign|isn't|"
                  r"aren't|hasn't|haven't|wasn't|didn't|to (?:have|be|see|collect|secure|become|convert))[\s:]+(?:[\w'-]+\s+){0,2}$", re.I)
WHEN = re.compile(r"\b(?:after|when|once|until|if|before)\b[^,;]*\b(?:is|are|gets?|be|has|have)\s+$", re.I)
LATER = re.compile(r"^\s*(?:(?:is|are|was|has|have)\s+)?(?:not\b|n't|never\b|pending\b|templates?\b|drafts?\b|wording\b|format\b|"
                   r"by (?:\w+day|jan\w*|feb\w*|mar\w*|apr\w*|may|june?|july?|aug\w*|sep\w*|oct\w*|nov\w*|dec\w*|the end|end|next|tomorrow)\b)", re.I)
NOT_NAMES = {"Use", "Send", "The", "Our", "We", "For", "And", "With", "This", "From", "After", "Draft", "Launch", "LOI",
             "LOIs", "MoU", "Signed", "CEO", "CRO", "CMO", "COO", "CFO", "CTO", "CCO", "Week", "Get", "Build", "Share"}


def _claims(sent: str):
    """(match) for everything in one sentence that is stated as done; plans, conditions and denials are skipped."""
    if sent.rstrip().endswith("?"):
        return
    for m in CLAIM.finditer(sent):
        before, after = sent[:m.start()], sent[m.end():]
        noun = re.match(r"LOI|letter|MoU", m.group(0), re.I)
        given = re.search(r"\b(?:the|our|their|both|all)\s+$", before, re.I) and not noun  # "the signed clinic" = it exists
        if LATER.search(after) or WHEN.search(before) or (PLAN.search(before) and not given):
            continue
        if noun and re.search(r"\b(?:after|when|before)\s+(?:\w+\s+)?$", before, re.I):
            continue
        yield m


def _word(claim: str) -> str:
    """What a line of the owner's has to say to back this claim up."""
    c = claim.lower()
    if re.match(r"loi|letter", c):
        return r"\b(?:lois?|letters? of intent)\b"
    who = re.search(r"(client|customer|partner|user|clinic|host|investor|hotel|member)s?$", c)
    if who and re.match(r"is|are|bec|we|already|our", c):
        return rf"\b{who.group(1)}"
    return rf"\b{re.escape(c.split()[0].rstrip('s'))}"


def _name(sent: str, m: re.Match) -> list[str]:
    """The words of the name closest to the claim ("Happy Tails"), [] when the sentence names nobody."""
    best: tuple[int, list[str]] | None = None
    for n in re.finditer(r"\b[A-Z][A-Za-z]{2,}(?:\s+[A-Z][A-Za-z]{2,})*\b", sent):
        words = [w for w in n.group(0).split() if w not in NOT_NAMES]
        if not words or (n.start() < m.end() and m.start() < n.end() and len(words) < 2):
            continue
        gap = max(n.start() - m.end(), m.start() - n.end(), 0)
        if best is None or gap < best[0]:
            best = (gap, [w for w in words if w.lower() not in m.group(0).lower().split()])
    return best[1] if best else []


def unproven(text: str, known: str) -> str:
    """The first claim in `text` that `known` (what the owner told us) doesn't back up, '' when all is fine."""
    facts = []  # his lines, only the parts that say it happened ("no LOI signed yet" proves nothing)
    for ln in re.split(r"[\n.;]", known or ""):
        done = list(_claims(ln))
        if done or not CLAIM.search(ln):
            facts.append(ln.lower())
    for sent in re.split(r"(?<=[.!?;])\s+|\n", text or ""):
        sent = re.sub(r"^\s*\[[^\]]*\]\s*(?:[A-Z]{3,8}:\s*)?", "", sent)
        for m in _claims(sent):
            word, name = _word(m.group(0)), _name(sent, m)
            nums = re.findall(r"\d+", m.group(0)) + re.findall(r"(\d+)\s+(?:[\w'-]+\s+){0,2}$", sent[:m.start()])
            if not any(re.search(word, ln) and all(n.lower() in ln for n in name)
                       and all(re.search(rf"\b{n}\b", ln) for n in nums) for ln in facts):
                return sent.strip()[:120]
    return ""


def known() -> str:
    """Everything he told us. Each company's lines carry its name (§StayEdge§): one company's client proves nothing
    for another one."""
    from . import companies, pa

    return "\n".join([f"§{c.get('name', '')}§{ln}" for c in companies.all()
                      for ln in re.split(r"[\n.;]", str(c.get("kb") or "")) if ln.strip()] + [pa.notes_text() or ""])


def flag(item: dict, facts: str | None = None) -> str:
    """An approval that rests on an unproven claim -> the claim."""
    if item.get("agent") != "diablo" or str(item.get("action") or "").startswith("engineer."):  # a code fix is no claim
        return ""
    title = str(item.get("title") or "")
    co = re.match(r"\[([^\]]+)\]", title)
    lines = []
    for ln in (known() if facts is None else facts).split("\n"):
        tag = re.match(r"§([^§]*)§", ln)
        if not (tag and co and tag.group(1).lower() != co.group(1).lower()):
            lines.append(ln[tag.end():] if tag else ln)
    return unproven(f"{title}\n{item.get('detail') or ''}", "\n".join(lines))
