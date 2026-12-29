"""Ask happy clients (owner's list, 29 Dec): 14 days after a lead is won, one ready message asking for a short testimonial
and one introduction. He sends it himself, once per client. What the client says is saved only as he pastes it
(/testimonial <client>: <their words>), word for word, and is private until he taps that the client agreed to its use.

kv: ref_ask:<lead id> {won, who, times, last, done} · testimonial:<lead id>-<n> {client, co, words, at, ok}"""
from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timedelta, timezone

from . import db, digest, fmt, outreach, telegram
from .money import ledger

log = logging.getLogger("diablo.referrals")
WAIT_DAYS = 14
AGAIN_DAYS, MAX_TIMES = 7, 3  # he didn't tap: the task comes back a week later, three times at most


def _rows(prefix: str) -> dict[str, dict]:
    with db.connect() as c:
        return {k[len(prefix):]: json.loads(v) for k, v in
                c.execute("SELECT key, value FROM kv WHERE key LIKE ? ORDER BY key", (prefix + "%",))}


def _put(key: str, value: dict) -> None:
    with db.connect() as c:
        db.kv_set(c, key, json.dumps(value, ensure_ascii=False))


def won() -> list[dict]:
    with db.connect() as c:
        ledger.ensure_tables(c)
        return [dict(r) for r in c.execute("SELECT * FROM leads WHERE agent=? AND stage='won' ORDER BY id", (outreach.AGENT,))]


def _who(x: dict) -> str:
    """The client behind a lead row (one business can be there twice)."""
    return outreach._digits(x.get("contact") or "") or " ".join(str(x.get("name") or x["ref"]).lower().split())


def message(name: str, co: str) -> str:
    """Short enough for a copy button (256), nothing claimed about the result."""
    return (f"Hi {name[:40]}, hope all is going well with {outreach._co_name(co)}'s work! Could you send me a line or two "
            "on how it was for you? And if you know one business that needs the same, I'd love an introduction. Thank you!")


def _buttons(x: dict) -> list[tuple[str, str]]:
    d = json.loads(x.get("detail") or "{}")
    msg = message(x.get("name") or "there", d.get("co") or x.get("kind") or "offdefault")
    wa = telegram.wa_link(x.get("contact") or "", msg)
    if wa:
        how = [("💬 Open WhatsApp", wa)]
    else:
        how = [("📋 Copy the message", "copy:" + msg)] + ([("🔗 Open LinkedIn", d["li"])] if d.get("li") else [])
    return how + [("✅ Sent", f"ref:sent:{x['id']}"), ("⏭ Don't ask", f"ref:no:{x['id']}")]


def tick(now: datetime | None = None) -> str:
    """Once a day after 10:00 IST: the longest-waiting client who is due becomes one task (one a day)."""
    now = now or datetime.now(timezone.utc)
    local = now + timedelta(hours=5, minutes=30)
    with db.connect() as c:
        if local.hour < 10 or db.kv_get(c, "ref_day") == local.date().isoformat():
            return ""
        db.kv_set(c, "ref_day", local.date().isoformat())
    rows, due = _rows("ref_ask:"), []
    for x in won():
        r = rows.get(str(x["id"]))
        if not r:
            r = rows[str(x["id"])] = {"won": x["updated_at"], "who": _who(x), "times": 0, "last": "", "done": ""}
            _put(f"ref_ask:{x['id']}", r)
        twin = any(k != str(x["id"]) and o["who"] == r["who"] and (o["times"] or o["done"]) for k, o in rows.items())
        if r["done"] or twin or r["times"] >= MAX_TIMES or now - datetime.fromisoformat(r["won"]) < timedelta(days=WAIT_DAYS) \
                or r["last"] and now - datetime.fromisoformat(r["last"]) < timedelta(days=AGAIN_DAYS):
            continue
        due.append((r["won"], x, r))
    if not due:
        return ""
    _, x, r = min(due, key=lambda t: t[0])
    digest.task(f"ref:{x['id']}", f"⭐ Ask {x['name']} for a short testimonial and one introduction (message ready).", 65, _buttons(x))
    _put(f"ref_ask:{x['id']}", {**r, "times": r["times"] + 1, "last": now.isoformat()})
    return "Referrals: 1 ask ready"


def _save(arg: str) -> str | fmt.Html:
    client, _, words = arg.partition(":")
    client, words = " ".join(client.split()), words.strip()
    if not client or not words:
        return "⭐ Send it like this: /testimonial <client>: <their exact words>"
    rows = won()
    hits = [x for x in rows if str(x["name"]).lower() == client.lower()] or \
           [x for x in rows if client.lower() in str(x["name"]).lower()]
    if len({_who(x) for x in hits}) != 1:
        names = ", ".join(dict.fromkeys(str(x["name"]) for x in (hits or rows)[:8]))
        return (f"⭐ {'More than one client matches' if hits else 'No won client is called'} \"{client}\", so I saved nothing. "
                + (f"Use the full name: {names}." if names else "Tap 🤝 Won on their lead first."))
    x, had = hits[0], _rows("testimonial:")
    tid = next((k for k, t in had.items() if t["client"] == x["name"] and t["words"] == words), "")
    if not tid:
        tid = f"{x['id']}-{sum(k.split('-')[0] == str(x['id']) for k in had) + 1}"
        _put(f"testimonial:{tid}", {"client": x["name"], "co": json.loads(x.get("detail") or "{}").get("co") or x["kind"],
                                    "words": words, "at": db.now(), "ok": False})
    telegram.send(fmt.Html(f"⭐ <b>Saved, word for word</b> ({fmt.esc(x['name'])}):\n<i>{fmt.esc(words)}</i>\n\nDid they say we may "
                           "show it publicly, with their name? Until you tap yes it stays private."),
                  buttons=[[("✅ Yes, they agreed", f"ref:yes:{tid}"), ("🔒 Not yet", f"ref:private:{tid}")]])
    return ""


def command(arg: str = "") -> str | fmt.Html:
    """/testimonial <client>: <words> · /testimonial (the list) · buttons ref:sent|no:<lead>, ref:yes|private:<testimonial>"""
    arg = arg.strip()
    m = re.fullmatch(r"(sent|no|yes|private):(\d+(?:-\d+)?)", arg)
    if m and m.group(1) in ("sent", "no"):
        r = _rows("ref_ask:").get(m.group(2))
        if not r:
            return "⭐ I can't find that client any more."
        _put(f"ref_ask:{m.group(2)}", {**r, "done": m.group(1)})
        return ("⭐ Logged. When they answer, send me their exact words: /testimonial <client>: <words>. A name they "
                "recommend? Tell me and I'll make it a lead." if m.group(1) == "sent" else "⏭ OK, I won't ask them.")
    if m:
        t = _rows("testimonial:").get(m.group(2))
        if not t:
            return "⭐ I can't find that testimonial."
        ok = m.group(1) == "yes"
        _put(f"testimonial:{m.group(2)}", {**t, "ok": ok})
        return f"⭐ {t['client']}'s words " + ("may be shown publicly." if ok else "stay private.")
    if arg:
        return _save(arg)
    rows = _rows("testimonial:").values()
    if not rows:
        return "⭐ No testimonials yet. When a client writes one: /testimonial <client>: <their exact words>"
    return "⭐ Testimonials\n" + "\n".join(f"• {t['client']} ({'may be shown' if t['ok'] else 'private'}): {t['words'][:200]}"
                                          for t in rows)
