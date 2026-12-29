"""Kinds of topics nobody watches are no longer planned (owner, 29 Dec): a weekly series or a topic word with 3 or more posted
reels, ALL under 20 views on Instagram AND on YouTube. Never on one or two reels, never when a number is missing. He is told
which, and one tap brings a kind back for good.

kv topic_drop:<group> = {state: dropped|allowed, reels, at}; groups as in patterns.groups() ("series:built", "topic:invoice")."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from .. import digest
from ..db import connect, kv_get, kv_set, now
from . import analytics, patterns

MIN_REELS, MIN_VIEWS = 3, 20
MAX_SHARE = 1 / 3  # a word in more of our reels than this is what the channel is about, not a topic


def weak(perf: list[dict]) -> dict[str, list[int]]:
    """{group: reel ids} for every kind that failed each time. Pure."""
    seen: dict[str, list[tuple[int, bool]]] = {}
    for p in perf:
        ig, yt = patterns.views(p)
        known = ig is not None and yt is not None
        for g in patterns.groups(p):
            if not g.startswith("hook:"):  # an opening line is not a topic; planner.corrections judges those
                seen.setdefault(g, []).append((p["id"], known and max(ig, yt) < MIN_VIEWS))
    return {g: sorted(i for i, _ in rows) for g, rows in seen.items()
            if len(rows) >= MIN_REELS and all(low for _, low in rows)
            and (g.startswith("series:") or len(rows) <= max(MIN_REELS, len(perf) * MAX_SHARE))}


def dropped(db) -> set[str]:
    return {k[len("topic_drop:"):] for k, v in db.execute("SELECT key, value FROM kv WHERE key LIKE 'topic_drop:%'")
            if json.loads(v)["state"] == "dropped"}


def blocked(topic, groups: set[str]) -> bool:
    return bool(patterns.groups({"topic": topic}) & groups)


def label(group: str) -> str:
    kind, _, name = group.partition(":")
    if kind == "series":
        from .. import series

        return f"the weekly “{series.SERIES[name]['name']}”" if name in series.SERIES else f"series {name}"
    return f"“{name}”"


def review(at: datetime | None = None) -> str | None:
    """Once a day. New weak kinds: leave the plan, one evening line, and a button to undo."""
    from . import planner

    day = f"{at or datetime.now(timezone.utc):%Y-%m-%d}"
    with connect() as db:
        if kv_get(db, "topic_review_day") == day:
            return None
        kv_set(db, "topic_review_day", day)
    found = weak(analytics.performance(min_hours=48))
    with connect() as db:
        new = {g: ids for g, ids in found.items() if not kv_get(db, f"topic_drop:{g}")}
        for g, ids in new.items():
            kv_set(db, f"topic_drop:{g}", json.dumps({"state": "dropped", "reels": ids, "at": now()}))
        if new:  # days already planned: the topic is picked again on the day
            planner.ensure_tables(db)
            for r in db.execute("SELECT id, topic, series FROM calendar WHERE format='reel' AND status='planned'").fetchall():
                if f"series:{r['series']}" in new:
                    db.execute("UPDATE calendar SET series=NULL, updated_at=? WHERE id=?", (now(), r["id"]))
                if r["topic"] and blocked(r["topic"], set(new)):
                    db.execute("UPDATE calendar SET topic=NULL, angle=NULL, idea_id=NULL, updated_at=? WHERE id=?", (now(), r["id"]))
    if not new:
        return None
    same: dict[tuple, list[str]] = {}
    for g, ids in new.items():  # two words from the same reels are one finding
        same.setdefault(tuple(ids), []).append(g)
    lines = [f"{' and '.join(label(g) for g in gs)} ({len(ids)} reels)" for ids, gs in same.items()]
    digest.note("evening", f"✂️ No more reels about {'; '.join(lines)}: every one got under {MIN_VIEWS} views on Instagram and "
                "YouTube.", key="weak_topics")
    digest.task("weak_topics", f"I stopped planning {len(same)} kind{'s' if len(same) > 1 else ''} of reel nobody watched: "
                f"{'; '.join(lines)}. Want one back?", 25,
                [(f"Bring back {label(gs[0])}"[:60], f"rl:topicback:{ids[0]}.{len(ids)}") for ids, gs in list(same.items())[:4]])
    return f"{len(same)} weak topics dropped"


def bring_back(value: str) -> str:
    """value = "<first reel>.<how many>" of the finding: all its words come back, and are never dropped again."""
    first, _, n = value.partition(".")
    back = []
    with connect() as db:
        for k, v in db.execute("SELECT key, value FROM kv WHERE key LIKE 'topic_drop:%'").fetchall():
            row = json.loads(v)
            if row["state"] == "dropped" and str(row["reels"][0]) == first and str(len(row["reels"])) == n:
                kv_set(db, k, json.dumps({**row, "state": "allowed", "at": now()}))
                back.append(label(k[len("topic_drop:"):]))
    return f"👍 {' and '.join(back)} can be planned again." if back else "That one is already back."
