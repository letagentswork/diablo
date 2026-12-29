"""What kind of reel each one is, so reels can be compared in groups: its weekly series, its kind of opening line and
the words its topic is about. Used to choose the next reel (pick.py), to learn from the best ones and to stop weak topics."""
from __future__ import annotations

import json
import re

STOP = set("""a about after agent agents ai all an and any app are at automate automated automation automations be best
better build builds building built business businesses by can do does done each every fast for free from get gets give
how if in into is it its just let lets like made make makes more most need needs new no not now of off on one only or
our out over own reel run runs running set show shows simple small so stop system than that the their them then they
this three time to tool tools two up use uses using via want way we what when which while who why will with without
work works workflow workflows you your""".split())


def _json(text) -> dict:
    try:
        out = json.loads(text or "{}")
    except (TypeError, ValueError):
        return {}
    return out if isinstance(out, dict) else {}


def topic_words(text) -> set[str]:
    """The words a topic is about ("whatsapp", "invoice"), without the words every topic of ours has."""
    text = str(text or "").split(". Angle:")[0].lower()
    words = re.findall(r"[a-z][a-z0-9]{2,}", text)
    return {w[:-1] if w.endswith("s") and not w.endswith("ss") and len(w) > 4 else w for w in words if w not in STOP}


def facts(row) -> dict:
    """The comparable facts of a row of the reels table."""
    r = dict(row)
    plan, script = _json(r.get("plan_json")), _json(r.get("script_json"))
    return {"id": r.get("id"), "topic": plan.get("topic") or script.get("title") or "", "series": plan.get("series"),
            "hook_type": plan.get("preferred_hook_type"), "hook": str(script.get("hook") or ""),
            "created_at": r.get("created_at"), "posted_at": r.get("posted_at")}


def groups(f: dict) -> set[str]:
    """"series:built", "hook:question", "topic:whatsapp" ... for facts() or a row of analytics.performance()."""
    out = {f"topic:{w}" for w in topic_words(f.get("topic"))}
    if f.get("series"):
        out.add(f"series:{f['series']}")
    if f.get("hook_type"):
        out.add(f"hook:{f['hook_type']}")
    return out


def views(perf: dict) -> tuple[int | None, int | None]:
    """(Instagram, YouTube) views of an analytics.performance() row; None = that number isn't known."""
    m = perf.get("metrics") or {}
    yt = (m.get("youtube") or {}).get("views")
    return m.get("views"), yt
