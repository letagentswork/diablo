"""What kind of reel each one is, so reels can be compared in groups: its weekly series, its kind of opening line and
the words its topic is about. Used to choose the next reel (pick.py), to learn from the best ones and to stop weak topics."""
from __future__ import annotations

import json
import re
import statistics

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


# ---------------------------------------------------------------- what our best reels have in common

MIN_JUDGED, TOP = 10, 5  # posted reels with numbers before anything is copied; how many count as "the best"


def shape(hook) -> set[str]:
    """What kind of sentence an opening line is, in words a writer can follow."""
    hook = str(hook or "").strip()
    if not hook:
        return set()
    out = {"asks a question" if hook.endswith("?") else "is a statement"}
    if re.search(r"\d", hook):
        out.add("has a number in it")
    if re.search(r"\b(you|your|you're|you’re)\b", hook, re.I):
        out.add("speaks to the viewer (you, your)")
    n = len(hook.split())
    out.add("is 8 words or fewer" if n <= 8 else "is 9 to 12 words" if n <= 12 else "is over 12 words")
    return out


def _traits(p: dict) -> set[str]:
    out = {f"the opening line {s}" for s in shape(p.get("hook"))}
    if p.get("hook_type"):
        out.add(f"hook type {p['hook_type']}")
    out |= {f"shows {v}" for v in set(p.get("visuals") or [])}
    out |= {f"is about {w}" for w in topic_words(p.get("topic"))}
    if p.get("seconds"):
        out.add("runs under 30 seconds" if p["seconds"] < 30 else "runs 30 to 45 seconds" if p["seconds"] <= 45 else "runs over 45 seconds")
    if p.get("hour_ist") is not None:
        h = p["hour_ist"]
        out.add("posted in the " + ("morning" if h < 12 else "afternoon" if h < 17 else "evening"))
    return out


def best(perf: list[dict], side: int) -> dict | None:
    """The pattern of our top reels on one platform (0 Instagram, 1 YouTube), or None while there is too little to go by:
    {"top": [rows, best first], "middle": median views, "shared": [traits most of the best have and the rest mostly don't]}."""
    rows = [p for p in perf if views(p)[side] is not None]
    if len(rows) < MIN_JUDGED:
        return None
    rows.sort(key=lambda p: (-views(p)[side], p["id"]))
    middle = statistics.median(views(p)[side] for p in rows)
    if views(rows[0])[side] < max(2 * middle, 1):
        return None  # nothing stands out: copying it would copy chance
    top, rest = [_traits(p) for p in rows[:TOP]], [_traits(p) for p in rows[TOP:]]
    share = lambda t, group: sum(t in x for x in group) / len(group)  # noqa: E731
    common = [t for t in sorted(set().union(*top)) if share(t, top) >= 0.6 and share(t, rest) <= share(t, top) - 0.3]
    return {"top": rows[:TOP], "middle": middle, "shared": sorted(common, key=lambda t: share(t, rest) - share(t, top))[:4]}


def guidance(perf: list[dict]) -> str:
    """For the script prompt: what our best reel did, per platform. '' until there is enough data."""
    lines = []
    for side, name in enumerate(("Instagram", "YouTube")):
        b = best(perf, side)
        if not b:
            continue
        p = b["top"][0]
        about = [f"opened with \"{p['hook']}\"" if p.get("hook") else "", f"it {'; '.join(sorted(shape(p.get('hook'))))}" if p.get("hook") else "",
                 f"ran {p['seconds']:.0f} seconds" if p.get("seconds") else "", f"showed {', '.join(list(dict.fromkeys(p['visuals']))[:4])}" if p.get("visuals") else "",
                 f"went out at {p['hour_ist']}:00" if p.get("hour_ist") is not None else ""]
        lines.append(f"- {name}: our best reel (#{p['id']}, {views(p)[side]} views; our middle reel gets {b['middle']:g}) "
                     + ", ".join(x for x in about if x) + "."
                     + (f" Most of our top {TOP} there share this: {'; '.join(b['shared'])}." if b["shared"] else ""))
    return ("What worked best for us so far. Use the same KIND of opening, length and pace where it fits this topic; never reuse the "
            "line, its numbers or its topic:\n" + "\n".join(lines)) if lines else ""
