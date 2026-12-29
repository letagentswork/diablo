"""One door for the reel desk's buttons and its periodic work.

Buttons are "rl:<what>:<value>" (ceo._handle_action passes the part after "rl:" to tap()); tick() runs with the regular
check. Each part guards itself to once per day or week, and one failing part never stops the others."""
from __future__ import annotations

import importlib
import logging

log = logging.getLogger("diablo.reel_desk")

DRAFTS, CAMERA, TELUGU = "diablo.engage.drafts", "diablo.production.camera", "diablo.production.telugu"
# button -> (module, function taking the value and returning the reply text, or None when it answered itself)
TAPS = {"retire": ("retire", "retire"), "restore": ("retire", "restore"), "oldlist": ("retire", "show"),
        "keep": ("retire", "keep"), "hook": ("hookpick", "choose"),
        "replies": (DRAFTS, "show"), "reply": (DRAFTS, "send_one"), "replyall": (DRAFTS, "send_all"), "noreply": (DRAFTS, "skip"),
        "say": (CAMERA, "say"), "topicback": ("weak_topics", "bring_back"),
        "telugu": (TELUGU, "want")}
TICKS = [("retire", "propose"), ("diablo.publish.uploads", "weekly"), (DRAFTS, "tick"), (CAMERA, "weekly"),
         ("weak_topics", "review"), (TELUGU, "offer")]


def _call(name: str, func: str, *args):
    return getattr(importlib.import_module(name if name.startswith("diablo") else f"diablo.agents.{name}"), func)(*args)


def tap(arg: str) -> str | None:
    what, _, value = str(arg or "").partition(":")
    if what not in TAPS:
        return "That button is from an older version. Send /status to see where things stand."
    return _call(*TAPS[what], value)


def make_next() -> bool:
    """For the make run (it can render): a reel he asked to have remade, else a Telugu one. True when there was one."""
    from ..production import telugu
    from . import hookpick

    return hookpick.remake_next() or telugu.make_next()


def tick() -> list[str]:
    done = []
    for name, func in TICKS:
        try:
            line = _call(name, func)
            if line:
                done.append(line)
        except Exception as e:  # noqa: BLE001
            log.warning("Reel desk: %s failed: %s", func, type(e).__name__)
    return done
