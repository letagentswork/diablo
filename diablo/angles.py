"""The words of his follow-ups (owner's list, 29 Dec: a different one each time). Every text is short, true, names no
price and no fault, and is easy to say no to. The day-3 and day-7 lists share no angle, so a lead never reads the same one
twice; the turn moves on with every follow-up, so two leads in a row never get the same one."""
from __future__ import annotations

from . import db

GAIN = {"stay": "getting *more guests to pick your place*",
        "socialhouse": "getting *more people nearby to discover you on Instagram*",
        "snout": "helping *more pet parents find you*"}

OFFDEFAULT = {
    1: ["Hi {name} team, just following up on my message about getting *more direct enquiries* with a simple website and a "
        "*WhatsApp button*. Happy to make a *free sample* for {name}, no obligation.",
        "Hi {name} team, one more idea after my last message: when a customer writes after closing time, an *automatic "
        "WhatsApp reply* can take their details so you call back in the morning. Shall I show you how it would look for "
        "{name}? It's free to look.",
        "Hi {name} team, a small free tip from me: put a *WhatsApp link* on your Google profile and Instagram bio, so "
        "customers reach you in one tap. If you'd like, I'll make the ready link for you.",
        "Hi {name} team, which would help you more right now: *1* more new enquiries, or *2* less time on calls and "
        "bookings? Reply 1 or 2 and I'll send you one idea for {name}. If neither, no problem."],
    2: ["Hi {name} team, last note from me: if more enquiries on WhatsApp and Google would help, I can show you a *free "
        "demo*. If not, no worries at all.",
        "Hi {name} team, last note from me: I can make *one free sample page* for {name}, you look at it on your phone and "
        "decide. If it's not for you, no worries at all.",
        "Hi {name} team, last note from me: if this is a busy time, just reply *later* and I'll write another time. If "
        "you'd rather not, reply *no* and I won't message again.",
        "Hi {name} team, last note from me: is there one thing about *bookings or enquiries* that takes too much of your "
        "day? Tell me in a line and I'll reply with a free idea. If not, all good."],
}
OTHERS = {
    1: ["Hi {name} team, just following up on my message from *{who}*. Shall I send you the short details of what you would "
        "get?",
        "Hi {name} team, *{who}* here again. Is this a good week to share the short details, or is another time better? "
        "Either answer is fine."],
    2: ["Hi {name} team, last note from me at *{who}*. If you'd like the details later, just reply here any time. All the "
        "best!",
        "Hi {name} team, last note from *{who}* for now. If the timing is wrong, reply *later* and I'll write another time. "
        "If you'd rather not, reply *no* and I won't message again."],
}
WITH_GAIN = {
    1: ["Hi {name} team, *{who}* here again. My message was about {gain}. Shall I send you one free idea for {name}, so you "
        "can see if it's useful?"],
    2: ["Hi {name} team, last note from *{who}*: tell me in one line what would help {name} most right now and I'll reply "
        "with a free idea. If nothing, all the best!"],
}


BACK = {  # 60+ days later, once ever: a fresh start, not another reminder
    "offdefault": [
        "Hi {name} team, Sanjay from Offdefault here. I wrote to you a while ago. A new idea for {name}: a *WhatsApp helper* "
        "that answers customers when you are busy and *notes every enquiry*. Shall I show you how it would look? Free, and "
        "just reply *no* if it's not for you.",
        "Hi {name} team, Sanjay from Offdefault again after a while. What would help {name} most now: *more enquiries*, "
        "*easier bookings*, or *less paperwork*? Tell me one and I'll send a free idea. If none, no problem at all.",
        "Hi {name} team, it's Sanjay from Offdefault. I have time to make *one free sample page* for {name}, so you can see "
        "it on your own phone before deciding anything. Shall I? If not, all the best to you."],
    "": ["Hi {name} team, Sanjay from *{who}* here. I wrote to you a while ago. Is now a better time to share the short "
         "details? Just reply *no* if it's not for you, no problem at all.",
         "Hi {name} team, it's Sanjay from *{who}* again after a while. What would help {name} most right now? Tell me in "
         "one line and I'll reply with a free idea. If nothing, all the best to you."],
}


def texts(n: int, co: str) -> list[str]:
    """The follow-ups to choose from: n = 1 (day 3) or 2 (day 7)."""
    if co == "offdefault":
        return OFFDEFAULT[n]
    return OTHERS[n] + (WITH_GAIN[n] if co in GAIN else [])


def turn(key: str) -> int:
    """0, 1, 2, ... one step on each call."""
    with db.connect() as c:
        t = int(db.kv_get(c, f"fu_turn:{key}") or 0)
        db.kv_set(c, f"fu_turn:{key}", str(t + 1))
    return t
