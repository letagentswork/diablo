"""Tempest's shared knowledge: the skills (playbooks) and tools every company's agents can use.

Skills live in .claude/skills/<name>/SKILL.md (Claude Code loads them for the engineer; Diablo's officers and
specialists get a short excerpt of their role's playbooks in every prompt). Tools are the programs on the runners.
Installed on 2 Dec 2026 at the owner's request; each skill folder keeps its own LICENSE. New finds come from Enzo
and need the owner's tap before they are installed (house rule).
"""
from __future__ import annotations

import re

from .config import ROOT

SKILLS_DIR = ROOT / ".claude" / "skills"

# officer role -> its playbooks (most useful first); the engineer gets every sp-* (superpowers) skill via Claude Code
ROLE_SKILLS: dict[str, list[str]] = {
    "cro": ["client-room", "founder-offer", "founder-pricing", "li-dm", "li-comment", "humanizer"],
    "cmo": ["founder-marketing", "li-post", "li-plan", "li-repurpose", "viral-hooks", "humanizer"],
    "cco": ["taste-skill", "design-motion-principles", "ui-ux-pro-max", "hf-hyperframes", "li-carousel", "brand-guidelines"],
    "cfo": ["founder-cfo", "founder-pricing"],
    "cpo": ["founder-offer", "founder-consumer", "founder-launch"],
    "coo": ["founder-ops", "founder-plan"],
    "cso": ["founder-competitors", "founder-board"],
    "cto": ["taste-skill", "ui-ux-pro-max", "design-md-library", "design-motion-principles", "sp-test-driven-development"],
    "customer": ["li-reply", "li-inbox", "humanizer"],
    "partnerships": ["li-dm", "li-comment", "founder-launch"],
    "fundraising": ["founder-board", "founder-plan", "founder-cfo"],
    "chro": ["founder-ops"],
    "clo": ["founder-ops"],
    "cdo": ["founder-cfo"],
    "ciso": [],
    "risk": ["founder-board"],
}

TOOLS = {
    "yt-dlp": "downloads videos from links (reel lab, research)",
    "claude-video (watch)": "key frames + speech of any video, so an agent can see and hear it (diablo/watch.py)",
    "google-maps-scraper": "local business leads from Google Maps: name, phone, website, rating (diablo/maps.py)",
    "check-if-email-exists": "is this email real before outreach (diablo/emailcheck.py)",
    "client room": "weekly per company: 4 hunting methods + a 12-vote panel -> top 3 clients with proof (diablo/client_room.py)",
    "hyperframes": "HTML/CSS animations rendered to MP4 (npx hyperframes; content agents)",
    "OpenMontage": "full AI video studio for agents (AGPL-3.0; cloned at run time, never mixed into Diablo's code)",
    "Blender": "3D models and animations (owner's PC; hq-world/blender)",
    "free web research": "search + read pages (diablo/webtools.py)",
}


def _front(text: str) -> tuple[str, str]:
    """(description, body) of a SKILL.md."""
    if text.startswith("---"):
        _, fm, body = text.split("---", 2)
        m = re.search(r"description:\s*>?-?\s*(.+?)(?:\n\S|\Z)", fm, re.S)
        return (" ".join(m.group(1).split()) if m else ""), body
    return "", text


def installed() -> list[str]:
    return sorted(p.parent.name for p in SKILLS_DIR.glob("*/SKILL.md"))


def excerpt(name: str, chars: int = 700) -> str:
    """The skill's purpose and the start of its method, short enough for a free model's prompt."""
    p = SKILLS_DIR / name / "SKILL.md"
    try:
        desc, body = _front(p.read_text(encoding="utf-8"))
    except OSError:
        return ""
    body = re.sub(r"```.*?```", "", body, flags=re.S)  # code samples don't help a prompt
    body = " ".join(line.strip() for line in body.splitlines() if line.strip() and not line.startswith("#"))
    return f"{name}: {desc[:260]} | {body[:max(0, chars - 260)]}"


def for_role(role: str, budget: int = 2000) -> str:
    """The playbooks block for an officer's prompt."""
    out, used = [], 0
    for name in ROLE_SKILLS.get(role, []):
        e = excerpt(name, 650)
        if e and used + len(e) <= budget:
            out.append("- " + e)
            used += len(e)
    return "\n".join(out) or "(none yet)"


def catalog() -> str:
    """/skills: what Tempest's agents know and can use."""
    groups = {"Founder (the courthouse)": "founder-", "LinkedIn": "li-", "Engineering (superpowers)": "sp-",
              "Trading research": "trader-", "Video (hyperframes)": "hf-"}
    have = installed()
    lines = ["\U0001f4da Tempest's shared knowledge"]
    for label, pre in groups.items():
        names = [n[len(pre):] for n in have if n.startswith(pre)]
        if names:
            lines.append(f"<b>{label}</b> ({len(names)}): {', '.join(names)}")
    design = [n for n in have if n in ("taste-skill", "ui-ux-pro-max", "design-motion-principles", "design-md-library")]
    if design:
        lines.append(f"<b>Website design</b>: {', '.join(design)}")
    lines.append(f"<b>Tools</b>: {', '.join(TOOLS)}")
    lines.append(f"{len(have)} skills in all. Enzo looks for more like these; you tap before anything new is installed.")
    return "\n".join(lines)
