"""/find <name>: "what did I send DLR Grand?" One place that looks through leads, cold emails, LinkedIn people, asks and
posts (owner's list, 29 Dec). Reads the memory only; nothing found is ever logged."""
from __future__ import annotations

import json
import re

from . import db, fmt, telegram

STAGE = {"new": "shown, not messaged yet", "contacted": "messaged, no answer yet", "replied": "they replied", "won": "client",
         "lost": "not interested", "no_wa": "no WhatsApp", "skipped": "skipped", "no_reply": "no answer, closed"}
NOISE = {"what", "did", "i", "send", "sent", "to", "the", "find", "search", "show", "me", "for", "about", "when", "my", "message",
         "who", "is", "a", "of", "and", "we", "have", "has", "was"}


def _score(words: list[str], text: str) -> int:
    low = text.lower()
    return sum(w in low for w in words)


def _all() -> list[dict]:
    from . import coldmail as cm, linkedin, outreach
    from .money import ledger

    out = []
    with db.connect() as c:
        ledger.ensure_tables(c)
        leads = [dict(r) for r in c.execute("SELECT * FROM leads WHERE agent=?", (outreach.AGENT,))]
    for x in leads:
        d = json.loads(x.get("detail") or "{}")
        open_ = {"new": "hello" if d.get("li") else "", "contacted": "replied", "replied": "details"}.get(x["stage"], "")
        out.append({"name": x.get("name") or "", "extra": x.get("contact") or "", "at": d.get("sent_at") or x["updated_at"],
                    "head": f"🎯 {outreach._co_name(d.get('co') or 'offdefault')} · {STAGE.get(x['stage'], x['stage'])}",
                    "sent": d.get("msg") or "", "said": d.get("said") or "", "answer": d.get("answer") or "",
                    "button": ("They replied" if open_ == "replied" else "Open", f"lead:{open_}:{x['id']}") if open_ else None})
    for p in cm.prospects():
        when = (p.get("sent") or [{}])[-1].get("at") or p.get("found") or ""
        out.append({"name": f"{p['business']} {p.get('name') or ''}".strip(), "extra": p["email"], "at": when,
                    "head": f"📧 {cm.LABEL[p['co']]} email · {p['status']}, {len(p.get('sent') or [])} sent",
                    "sent": f"{p['subject']}\n{p['body']}", "said": p.get("said") or "", "answer": p.get("draft") or "", "button": None})
    for p in linkedin.prospects():
        out.append({"name": p.get("name") or "", "extra": p.get("company") or "", "at": p.get("sent_at") or p.get("found") or "",
                    "head": f"🔗 LinkedIn · {p.get('status') or 'waiting'}", "sent": p.get("note") or "", "said": "", "answer": "",
                    "button": ("Open profile", p["profile"]) if p.get("profile") else None})
    for x in cm._rows("cm:ask:"):
        out.append({"name": x.get("name") or "", "extra": x.get("who") or "", "at": x.get("drafted_at") or x.get("found") or "",
                    "head": f"🔥 LinkedIn post · {x.get('status')}", "sent": x.get("points") or "", "said": x.get("need") or "",
                    "answer": "", "button": ("Open the post", x["post"])})
    return out


def search(q: str) -> str:
    """Sends the best 3 matches. '' when a message went out."""
    words = [w for w in re.findall(r"[\w@.+-]{2,}", q.lower()) if w not in NOISE]
    if not words:
        return "🔎 Tell me a name, e.g. /find DLR Grand"
    hits = []
    for x in _all():
        s = 3 * _score(words, x["name"]) + 2 * _score(words, x["extra"]) + _score(words, x["sent"] + x["said"])
        if _score(words, f"{x['name']} {x['extra']}") or _score(words, x["sent"] + x["said"]) == len(words):
            hits.append((s, x["at"], x))
    hits.sort(key=lambda h: (h[0], h[1]), reverse=True)
    if not hits:
        return f"🔎 Nothing found for \"{' '.join(words)}\". I looked at leads, emails, LinkedIn people and posts."
    e, best = fmt.esc, [h for h in hits if h[0] >= hits[0][0] - 2][:3]
    lines, rows = [f"<b>🔎 {e(' '.join(words))}</b>" + (f" · {len(hits)} found, best {len(best)}" if len(hits) > len(best) else "")], []
    for _, _, x in best:
        lines += ["", f"<b>{e(x['name'])}</b> · {e(str(x['at'])[:10])}", e(x["head"])]
        for label, text in (("You sent", x["sent"]), ("They said", x["said"]), ("Your answer", x["answer"])):
            if text:
                lines.append(f"<b>{label}:</b> {e(text[:350])}{'…' if len(text) > 350 else ''}")
        if x["button"]:
            rows.append([(f"{x['button'][0]}: {x['name']}"[:40], x["button"][1])])
    telegram.send(fmt.Html("\n".join(lines)), buttons=rows or None)
    return ""
