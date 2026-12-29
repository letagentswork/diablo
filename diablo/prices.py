"""The prices the owner approved, per company (owner's list, 29 Dec). Only he sets one: /price <company> <item>: <price in
his words>. Nothing here is guessed or read from the company notes; until he sets one there is no price anywhere. They go
out word for word, and only when a lead asked (or in a proposal he reviews), never in a first message."""
from __future__ import annotations

import json
import re

from . import db

ASKED = re.compile(r"\bpric(?:e|es|ing)\b|\bcosts?\b|\bcharges?\b|\bfees?\b|\bhow much\b|\brates?\b|\bbudget\b|\bquot(?:e|ation)\b|"
                   r"\bpackages?\b|\bkitn[aei]\b|\bentha\b|\bevvalavu\b", re.I)
SAID = re.compile(r"\b(?:costs?|charges?|rupees|only|just|starts? (?:at|from))\b[^.!?\n]{0,25}\d", re.I)
USE = ("Set one: /price offdefault website: <the price in your words>\n"
       "Take one away: /price offdefault website off")


def _key(co: str, item: str) -> str:
    return f"price:{co}:" + (re.sub(r"[^\w]+", "-", item.lower()).strip("-")[:60] or "item")


def approved(co: str) -> list[dict]:
    """[{"item", "price"}] in the order he set them; [] until he does."""
    with db.connect() as c:
        rows = [json.loads(v) for (v,) in c.execute("SELECT value FROM kv WHERE substr(key, 1, ?) = ?",
                                                    (len(f"price:{co}:"), f"price:{co}:"))]
    return sorted(rows, key=lambda r: r.get("at", ""))


def lines(co: str) -> str:
    """His price list, word for word, one bullet a line ('' when he set none)."""
    return "\n".join(f"• {r['item']}: {r['price']}" for r in approved(co))


def invented(line: str, known: str) -> bool:
    """A line of ours that states a price, or a big number the lead never mentioned (`known` = their words)."""
    from .client_room import PRICE

    plain = re.sub(r"(?<=\d),(?=\d)", "", known)
    return bool(PRICE.search(line) or SAID.search(line)
                or any(n not in plain for n in re.findall(r"\d{4,}", re.sub(r"(?<=\d),(?=\d)", "", line))))


def company_in(arg: str) -> tuple[dict | None, str]:
    """(the company his words start with, the rest). Longest name first, so "Social House website" isn't "Social"."""
    from . import companies

    names = [(n.lower(), c) for c in companies.all() for n in {c["name"], c["id"]}]
    low = arg.strip().lower()
    for n, c in sorted(names, key=lambda t: -len(t[0])):
        if low == n or low.startswith((n + " ", n + ":")):
            return c, arg.strip()[len(n):].strip(" :")
    word, _, rest = arg.strip().partition(" ")
    return (companies.find(word) if word else None), rest.strip()


def command(arg: str) -> str:
    """/price -> every price he approved. /price <company> -> that company's. /price <company> <item>: <price> sets one."""
    from . import companies

    if not arg.strip():
        on = [f"{c['name']}\n{lines(c['id'])}" for c in companies.all() if approved(c["id"])]
        return ("💵 Prices you approved:\n\n" + "\n\n".join(on) if on else
                "💵 No prices set yet, so I never give a lead a price.") + "\n\n" + USE
    c, rest = company_in(arg)
    if not c:
        return "💵 Which company is that price for?\n" + USE
    item, sep, price = (p.strip() for p in rest.partition(":"))
    off = re.match(r"(.+?)\s+(?:off|remove|delete)$", item, re.I) if not sep else None
    if off or price.lower() in ("off", "remove", "delete"):
        item = off.group(1) if off else item
        with db.connect() as conn:
            gone = conn.execute("DELETE FROM kv WHERE key=?", (_key(c["id"], item),)).rowcount
        return (f"💵 {c['name']}: the price for {item} is removed." if gone else
                f"💵 {c['name']} has no price for \"{item}\".\n{lines(c['id']) or USE}")
    if not rest:
        return f"💵 {c['name']}:\n{lines(c['id']) or 'no prices set yet'}\n\n{USE}"
    if not item or not price:
        return "💵 I need the item and the price with a colon between them.\n" + USE
    with db.connect() as conn:
        old = db.kv_get(conn, _key(c["id"], item))
        db.kv_set(conn, _key(c["id"], item), json.dumps(
            {"item": item[:60], "price": " ".join(price.split())[:160],
             "at": json.loads(old)["at"] if old else db.now()}, ensure_ascii=False))
    return (f"💵 Saved. {c['name']}, only when a lead asks, word for word:\n{lines(c['id'])}")
