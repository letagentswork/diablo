"""What works in finding clients: reply rates by company, message, business type and city (owner's list, 29 Dec).

Counted: people he messaged from the lead cards. Not counted: cold-email and LinkedIn people, and numbers that wrote first,
because those rows mostly exist BECAUSE they answered (they'd show nearly 100%). A reply = they talked to him; a plain
"no" is shown on its own. A rate never stands alone: the counts are always next to it, and below the minimum sample
nothing is concluded."""
from __future__ import annotations

import json

from . import db, fmt
from .money import ledger

SHOW_MIN = 10  # fewer messaged than this: counts only, no percentage


def sent_rows() -> list[dict]:
    """Every lead he messaged from a card: {"co", "city", "type", "ab", "msg", "replied", "no"}."""
    from . import leadlist, outreach

    found = None
    with db.connect() as c:
        ledger.ensure_tables(c)
        rows = [dict(r) for r in c.execute(
            f"SELECT * FROM leads WHERE agent=? AND stage IN ({','.join('?' * len(outreach.MESSAGED))})",
            (outreach.AGENT, *outreach.MESSAGED))]
    out = []
    for x in rows:
        d = json.loads(x.get("detail") or "{}")
        if d.get("li") or d.get("email") or str(x["ref"]).startswith(("mailto:", "wa:")):
            continue
        kind = d.get("type")
        if not kind:  # messaged before the type was kept on the lead: read it from where the lead was found
            found = {str(y.get("ref") or outreach._ref(y)): y for y in outreach._gather().values()} if found is None else found
            kind = leadlist.btype(found.get(x["ref"]) or {})
        out.append({"co": d.get("co") or x.get("kind") or "offdefault", "city": x.get("company") or "", "type": kind,
                    "ab": d.get("ab") or "", "sample": bool(d.get("demo")),
                    "replied": x["stage"] in ("replied", "won") or x["stage"] == "lost" and bool(d.get("talked")),
                    "no": x["stage"] == "lost" and not d.get("talked")})
    return out


def rate(rows: list[dict]) -> str:
    """'3 of 40 replied (8%)', or the bare counts while there are too few."""
    n, k = len(rows), sum(r["replied"] for r in rows)
    return f"{k} of {n}" + (f" ({100 * k / n:.0f}%)" if n >= SHOW_MIN else "")


def _by(rows: list[dict], key, top: int) -> list[tuple[str, list[dict]]]:
    """Groups with enough messages first (best rate first), then the small ones by size."""
    groups: dict[str, list[dict]] = {}
    for r in rows:
        groups.setdefault(key(r) or "not known", []).append(r)
    share = lambda g: sum(r["replied"] for r in g) / len(g)  # noqa: E731
    return sorted(groups.items(), key=lambda t: (len(t[1]) < SHOW_MIN, -share(t[1]) if len(t[1]) >= SHOW_MIN else 0,
                                                 -len(t[1])))[:top]


def report() -> tuple[str, list]:
    """/lead stats: the funnel, then reply rates with the counts next to every one. (text, buttons)"""
    from . import abtest, outreach

    e, rows = fmt.esc, sent_rows()
    lines = [e(outreach.funnel()), "", "<b>📊 Who replies</b> (everyone you messaged from a lead card)"]
    if not rows:
        return fmt.Html("\n".join(lines + ["Nothing messaged yet. Send /lead for the first one."])), []
    lines.append(f"All: <b>{rate(rows)} replied</b>, {sum(r['no'] for r in rows)} said no")
    sample = lambda r: "with a free sample site" if r["sample"] else "words only"  # noqa: E731
    for title, key, top in (("By company", lambda r: outreach._co_name(r["co"]), 6), ("By message", sample, 2),
                            ("By business type", lambda r: r["type"], 8), ("By city", lambda r: r["city"], 6)):
        lines += ["", f"<b>{title}</b>"] + [f"• {e(name)}: {rate(g)}" for name, g in _by(rows, key, top)]
    test, buttons = abtest.lines(rows)
    if test:
        lines += ["", f"<b>First message test</b> (A = {abtest.NAMES['A']}, B = {abtest.NAMES['B']})"] + [e(t) for t in test]
    lines += ["", f"<i>No % until {SHOW_MIN} were messaged. Email and LinkedIn replies are not in here.</i>"]
    return fmt.Html("\n".join(lines)), buttons
