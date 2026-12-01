"""Monthly board report: on the 1st, each company's CEO and CFO write a one-page report (PDF on Telegram).

Only facts Diablo has: the CEO's daily reports, the officers' status lines and work, what the owner approved
or skipped, open projects. No invented numbers: unknown figures are said to be unknown.
"""
from __future__ import annotations

import html
import json
import logging
import tempfile
from datetime import datetime
from pathlib import Path

from . import db, llm, telegram

log = logging.getLogger("diablo.board")

PROMPT = """You are {ceo}, AI CEO of {name}, writing the monthly board report for {month} with your CFO, for the
owner. Use ONLY the facts below; where a number is unknown, say "not tracked yet". Plain, short sentences.

WHAT THE COMPANY KNOWS: {kb}
GOAL: {goal} (now {current} of {target} {unit})
YOUR DAILY REPORTS THIS MONTH: {log}
OFFICERS' LATEST STATUS: {officers}
WORK PRODUCED (titles): {work}
OWNER'S DECISIONS: approved: {approved}; skipped: {skipped}
OPEN PROJECTS: {projects}

Return JSON only: {{"headline": "one sentence: the month in a line",
"numbers": [{{"label": "...", "value": "...", "note": "vs target / not tracked yet"}}],
"wins": ["max 4"], "misses": ["max 4"], "risks": ["max 3"],
"next_month": ["3-5 priorities with an owner officer"], "asks": ["decisions or help needed from the owner, max 3"]}}"""


def _facts(c: dict, month: str) -> dict:
    from . import companies, officers
    from .money import ledger
    from .strategist import ACTION

    with db.connect() as conn:
        ledger.ensure_tables(conn)
        rows = [dict(r) for r in conn.execute(
            "SELECT title, status FROM approvals WHERE action=? AND title LIKE ? AND created_at LIKE ?",
            (ACTION, f"[{c['name']}]%", f"{month}%"))]
    team = {r: officers.get(c["id"], r) for r in officers.active(c["id"])}
    return dict(
        ceo=c.get("ceo", "the CEO"), name=c["name"], month=month, kb=companies._kb(c)[:2000],
        goal=c.get("goal", "?"), current=c.get("current", "?"), target=c.get("target", "?"), unit=c.get("unit", ""),
        log="; ".join(f"{x['at']}: {x['text']}" for x in c.get("log") or [] if str(x.get("at", "")).startswith(month))
        or "none",
        officers="; ".join(f"{officers.CATALOG[r]['title']}: {o.get('status') or '-'}" for r, o in team.items()) or "none",
        work="; ".join(f"{w['role'].upper()}: {w['title']}" for w in officers.work_log(c["id"], 20)) or "none",
        approved="; ".join(r["title"] for r in rows if r["status"] in ("approved", "done")) or "none",
        skipped="; ".join(r["title"] for r in rows if r["status"] == "rejected") or "none",
        projects="; ".join(p["what"][:80] for p in c.get("projects") or [] if p.get("status") == "open") or "none")


def html_report(c: dict, month: str, r: dict) -> str:
    e = html.escape

    def items(key):
        vals = [str(x) for x in r.get(key) or [] if str(x).strip()]
        return "<ul>" + "".join(f"<li>{e(v)}</li>" for v in vals) + "</ul>" if vals else "<p class='q'>None</p>"

    nums = "".join(f"<tr><td>{e(str(n.get('label', '')))}</td><td><b>{e(str(n.get('value', '')))}</b></td>"
                   f"<td class='q'>{e(str(n.get('note', '')))}</td></tr>" for n in r.get("numbers") or [] if isinstance(n, dict))
    return f"""<!doctype html><html><head><meta charset="utf-8"><style>
@page {{ size: A4; margin: 16mm 16mm; }}
body {{ font-family: Inter, Segoe UI, Helvetica, Arial, sans-serif; color: #111; font-size: 11pt; line-height: 1.4; }}
h1 {{ font-size: 20pt; margin: 0; }} h2 {{ font-size: 12pt; margin: 14px 0 4px; border-bottom: 1px solid #ddd; }}
.sub {{ color: #666; margin: 2px 0 10px; }} .head {{ font-size: 12.5pt; margin: 8px 0 4px; }}
table {{ border-collapse: collapse; width: 100%; }} td {{ padding: 4px 6px; border-bottom: 1px solid #eee; }}
.q {{ color: #777; }} ul {{ margin: 2px 0; padding-left: 18px; }} .cols {{ display: flex; gap: 18px; }}
.cols > div {{ flex: 1; }}
</style></head><body>
<h1>{e(c['name'])} · Board report</h1><p class="sub">{e(month)} · CEO {e(c.get('ceo', ''))} with the CFO · Tempest</p>
<p class="head">{e(str(r.get('headline', '')))}</p>
<h2>Numbers</h2>{'<table>' + nums + '</table>' if nums else "<p class='q'>Not tracked yet</p>"}
<div class="cols"><div><h2>Wins</h2>{items('wins')}</div><div><h2>Misses</h2>{items('misses')}</div></div>
<h2>Risks</h2>{items('risks')}<h2>Next month</h2>{items('next_month')}<h2>Decisions needed from you</h2>{items('asks')}
</body></html>"""


def report(c: dict, month: str | None = None) -> str:
    """Write and send one company's board report. Returns a one-line result."""
    month = month or datetime.now().strftime("%Y-%m")
    r = llm.ask_json(PROMPT.format(**_facts(c, month)), max_tokens=2000)
    if not r.get("headline"):
        return f"{c['name']}: no board report (brain busy)"
    page = html_report(c, month, r)
    try:
        from .publish import guide_pdf

        with tempfile.TemporaryDirectory() as tmp:
            src, out = Path(tmp) / "board.html", Path(tmp) / f"{c['id']}-board-{month}.pdf"
            src.write_text(page, encoding="utf-8")
            guide_pdf._print(src, out)
            telegram.send_document(str(out), f"\U0001f4ca {c['name']} board report, {month}: {r['headline'][:200]}")
    except Exception as e:  # noqa: BLE001 - no Chrome here: send the words instead
        log.warning("Board PDF failed (%s); sending text", e)
        text = [f"\U0001f4ca {c['name']} board report, {month}", r["headline"], ""]
        for k, label in (("wins", "Wins"), ("misses", "Misses"), ("risks", "Risks"), ("next_month", "Next month"),
                         ("asks", "Decisions for you")):
            if r.get(k):
                text += [label + ":", *(f"- {x}" for x in r[k]), ""]
        telegram.send("\n".join(text).strip())
    with db.connect() as conn:
        db.kv_set(conn, f"board_report:{c['id']}:{month}", json.dumps(r, ensure_ascii=False))
    return f"{c['name']}: board report {month}"


def due(c: dict, today) -> bool:
    """The 1st of the month (reporting on the month that just ended), once per company."""
    if today.day != 1:
        return False
    with db.connect() as conn:
        return not db.kv_get(conn, f"board_sent:{c['id']}:{today.strftime('%Y-%m')}")


def mark_sent(c: dict, today) -> None:
    with db.connect() as conn:
        db.kv_set(conn, f"board_sent:{c['id']}:{today.strftime('%Y-%m')}", "1")
