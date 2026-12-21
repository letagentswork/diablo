"""📍 Where I left off (owner, 19 Dec: "very difficult to search where I left off"): one screen with every queue he
works through by hand, the card that is open in each, the last one he did, and a button that brings it back."""
from __future__ import annotations

import json
from datetime import datetime, timezone

from . import db, fmt, telegram


def _leads() -> tuple[list[str], list]:
    from . import outreach

    e = fmt.esc
    from .money import ledger

    with db.connect() as c:
        ledger.ensure_tables(c)
        rows = [dict(r) for r in c.execute("SELECT * FROM leads WHERE agent=? ORDER BY updated_at DESC", (outreach.AGENT,))]
    open_ = next((x for x in rows if x["stage"] == "new" and x.get("company") != "LinkedIn"), None)
    sent = [x for x in rows if x["stage"] in outreach.MESSAGED and json.loads(x.get("detail") or "{}").get("sent_at")]
    last = max(sent, key=lambda x: json.loads(x["detail"])["sent_at"], default=None)
    hot, due = outreach.waiting(), outreach._due(datetime.now(timezone.utc))
    lines = ["<b>📋 WhatsApp leads</b>",
             f"• Open card: <b>{e(open_['name'] or '')}</b> ({e(outreach._co_name(json.loads(open_['detail'] or '{}').get('co') or 'offdefault'))}), not tapped yet"
             if open_ else "• No open card",
             f"• Last you sent: {e(last['name'] or '')} ({json.loads(last['detail'])['sent_at'][:10]})" if last else "• Nothing sent yet",
             f"• {len(hot)} replied · {len(due)} follow-ups due"]
    co = json.loads(open_["detail"] or "{}").get("scope") or json.loads(open_["detail"] or "{}").get("co") if open_ else ""
    rows_ = ([[("🎯 Open lead card", f"lead:next:{co or 'offdefault'}")]] if open_ else [])
    rows_ += [[("💬 Who replied", "lead:board")]] if hot else []
    rows_ += [[("🔁 Next follow-up", "lead:fudue")]] if due else []
    return lines, rows_


def _asks() -> tuple[list[str], list]:
    from . import asks
    from . import coldmail as cm

    e, x, last = fmt.esc, asks.current(), asks.last_done()
    lines = ["<b>🔥 LinkedIn asks</b>",
             f"• Open: <b>{e(x['name'])}</b> ({e(cm.LABEL[x['co']])}), waiting for your points" if x else "• No open post",
             f"• {len(asks.queue())} more waiting",
             f"• Last you did: {e(last['name'])} ({last['drafted_at'][:10]})" if last else "• None done yet"]
    rows = [[("🔥 Show the open post" if x else "🔥 Next post", "cm:asknow:x")]] if x or asks.queue() else []
    return lines, rows


def _mail() -> tuple[list[str], list]:
    from . import coldmail as cm

    today = datetime.now(cm.IST).date().isoformat()
    lines, rows = ["<b>📧 Cold emails</b>"], []
    for co in cm.COMPANIES:
        w = cm.waiting(co)
        lines.append(f"• {cm.LABEL[co]}: {len(w)} waiting for your OK · {cm._sent_today(co, today)} sent today")
        if w:
            rows.append([(f"📧 Review {cm.LABEL[co]}", f"cm:next:{co}")])
    return lines, rows


def _linkedin() -> tuple[list[str], list]:
    from . import linkedin

    now = datetime.now(linkedin.IST)
    u = linkedin._invites(now)
    today = u["days"].get(now.date().isoformat(), 0)
    q = linkedin._queue(now)
    lines = ["<b>🤝 LinkedIn invites</b>", f"• {today}/{linkedin.DAILY_INVITES} today · "
             f"{u['client'] + u['growth']}/{linkedin.WEEKLY_INVITES} this week (LinkedIn's safe limits)",
             f"• {len(q)} people waiting, {sum(bool(p.get('emailed')) for p in q)} of them already emailed"]
    return lines, ([[("🤝 Next invite", "li:connect")]] if today < linkedin.DAILY_INVITES else [])


@telegram.via("sales")
def screen() -> str:
    lines, rows = ["<b>📍 Where you left off</b>"], []
    for part in (_asks, _leads, _mail, _linkedin):
        try:
            got, buttons = part()
        except Exception:  # noqa: BLE001 - one broken queue never hides the others
            continue
        lines += [""] + got
        rows += buttons
    telegram.send(fmt.Html("\n".join(lines)), buttons=rows or None)
    return ""
