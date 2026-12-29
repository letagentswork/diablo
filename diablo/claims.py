"""CEOs and officers must not state unproven things as fact (owner's list, 29 Dec: two approvals said letters of intent
were signed; nothing Diablo knows says so). Rule check, no model: a claim of something done with an outside party has to
be in what the owner told us, else it is marked and never goes through Approve all."""
from __future__ import annotations

import re

CLAIM = re.compile(r"\b(signed|LOIs?|letters? of intent|MoUs?|partnered with|partnership with|onboarded|"
                   r"closed (?:a|the|our|\d+) (?:deals?|rounds?|clients?)|won (?:a|the|our|\d+) (?:clients?|contracts?|deals?)|"
                   r"paying (?:clients?|customers?|users?|clinics?)|raised|secured|funded|pilot (?:live|running|started))\b", re.I)
PLAN = re.compile(r"\b(?:draft|get|to|template|until|no|not|never|without|if|once|target|aim|goal|need|seek|request|"
                  r"write|prepare|propose|pending|awaiting|create|first)\s+(?:[\w'-]+\s+){0,2}$", re.I)
NOT_NAMES = {"Use", "Send", "The", "Our", "We", "For", "And", "With", "This", "From", "After", "Draft", "Launch", "LOI",
             "LOIs", "MoU", "Signed", "CEO", "CRO", "CMO", "COO", "CFO", "CTO", "CCO", "Week", "Get", "Build", "Share"}


def unproven(text: str, known: str) -> str:
    """The first claim in `text` that `known` (what the owner told us) doesn't back up, '' when all is fine."""
    lines = [ln.lower() for ln in re.split(r"[\n.;]", known or "")]
    for sent in re.split(r"(?<=[.!?;])\s+|\n", text or ""):
        for m in CLAIM.finditer(sent):
            if PLAN.search(sent[:m.start()]):
                continue
            word = m.group(0).lower().split()[0].rstrip("s")
            names = {n for n in re.findall(r"\b[A-Z][A-Za-z]{2,}\b", re.sub(r"^\[[^\]]*\]", "", sent))} - NOT_NAMES
            if not any(word in ln and (not names or any(n.lower() in ln for n in names)) for ln in lines):
                return sent.strip()[:120]
    return ""


def known() -> str:
    from . import companies, pa

    return "\n".join([str(c.get("kb") or "") for c in companies.all()] + [pa.notes_text() or ""])


def flag(item: dict, facts: str | None = None) -> str:
    """An approval that rests on an unproven claim -> the claim."""
    if item.get("agent") != "diablo":
        return ""
    return unproven(f"{item.get('title') or ''}\n{item.get('detail') or ''}", known() if facts is None else facts)
