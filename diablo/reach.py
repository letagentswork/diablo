"""Agent Reach (MIT, github.com/Panniantong/Agent-Reach): one CLI for agents to search and read the web,
YouTube, GitHub, Reddit and more. Every Diablo agent can use it through this module.

Only the channels that need no login are installed on GitHub's machines (web, YouTube, GitHub, RSS). Channels
that need a login (X, Reddit, Instagram, LinkedIn) copy a browser session, which can get the account flagged,
so they stay off unless the owner turns them on with a separate account (settings reach.login_channels).

Everything here is read-only. If the tool isn't installed, calls return [] and the agent carries on.
"""
from __future__ import annotations

import json
import logging
import shutil
import subprocess

log = logging.getLogger("diablo.reach")


def available() -> bool:
    return shutil.which("agent-reach") is not None


def _items(data) -> list[dict]:
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    if isinstance(data, dict):
        if data.get("ok") is False:
            return []
        for k in ("items", "results", "data"):
            if k in data:
                return _items(data[k])
        return [data]
    return []


def call(channel: str, action: str, *args: str, limit: int | None = None, timeout: int = 60) -> list[dict]:
    """agent-reach <channel> <action> [args] -> list of records ({title, url, text, ...}). [] on any failure."""
    if not available():
        return []
    cmd = ["agent-reach", channel, action, *map(str, args)]
    if limit:
        cmd += ["--limit", str(int(limit))]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        out = (p.stdout or "").strip()
        return _items(json.loads(out)) if out else []
    except (subprocess.TimeoutExpired, OSError, ValueError) as e:
        log.info("agent-reach %s %s failed: %s", channel, action, e)
        return []


def read(url: str, timeout: int = 60) -> str:
    """Clean text of any page/video/post link (Agent Reach picks the channel from the link)."""
    items = call("read", url, timeout=timeout) if available() else []
    return "\n".join(str(i.get("text") or i.get("content") or "") for i in items).strip()


def search(query: str, channel: str = "web", limit: int = 5) -> list[dict]:
    return call(channel, "search", query, limit=limit)


def title_url(item: dict) -> tuple[str, str]:
    t = item.get("title") or item.get("name") or (str(item.get("text") or "")[:120])
    u = item.get("url") or item.get("link") or item.get("permalink") or ""
    return " ".join(str(t).split()), str(u)
