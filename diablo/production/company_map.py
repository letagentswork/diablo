"""Company Map (Tuesday series): one made-up small business drawn as a map of departments, then a dive into ONE
department and the AI agents that run it. Every business here is a fictional sample (never a real company, never a
client), the numbers are a typical setup, not results. pick() rotates through the list with kv "map_turn"."""
from __future__ import annotations

from ..db import connect, kv_get, kv_set

# Agents per department kind: (name, job, metric). Jobs are generic on purpose: a typical setup, not a case study.
AGENTS = {
    "Sales": [("Lead Catcher", "grabs every enquiry from the site, DMs and email", "0 leads missed"),
              ("Qualifier", "asks budget and timing, scores the lead", "scores in 1 min"),
              ("Quote Writer", "drafts the quote from your price list", "quote in 5 min"),
              ("Follow-up", "nudges quiet leads on day 2 and day 5", "2 nudges per lead")],
    "Support": [("Inbox Sorter", "tags every message by topic and urgency", "sorted in 10s"),
                ("Answer Bot", "replies to common questions from your FAQ", "replies in 40s"),
                ("Escalator", "hands tricky cases to a human with a summary", "1-line handover"),
                ("Review Asker", "asks happy customers for a review", "after every 5-star chat")],
    "Bookings": [("Slot Finder", "offers open times from the calendar", "booked in 2 min"),
                 ("Reminder", "texts the day before and 2 hours before", "fewer no-shows"),
                 ("Rescheduler", "moves bookings when someone cancels", "gap refilled same day"),
                 ("Waitlist", "fills cancelled slots from the waitlist", "first come, first served")],
    "Invoices": [("Invoice Maker", "turns finished jobs into invoices", "sent same day"),
                 ("Payment Chaser", "polite reminders at 7, 14 and 30 days", "3 polite reminders"),
                 ("Receipt Reader", "reads receipts into the books", "1 photo per receipt"),
                 ("Month-end", "builds the monthly money summary", "ready on the 1st")],
    "Marketing": [("Idea Finder", "collects questions customers keep asking", "10 ideas a week"),
                  ("Post Drafter", "turns one idea into posts for each app", "3 drafts per idea"),
                  ("Scheduler", "queues approved posts at good times", "5 posts a week"),
                  ("Reporter", "sums up what worked this week", "1 page on Monday")],
    "Ops": [("Stock Watcher", "warns before supplies run low", "alert at 20% left"),
            ("Order Placer", "drafts supplier orders for approval", "1 tap to approve"),
            ("Shift Planner", "drafts the staff rota from bookings", "rota in 3 min"),
            ("Daily Brief", "sends the owner a morning summary", "at 8 am daily")],
}
TOTAL = {"Sales": "saves about 12 h/week", "Support": "saves about 15 h/week", "Bookings": "saves about 8 h/week",
         "Invoices": "saves about 6 h/week", "Marketing": "saves about 10 h/week", "Ops": "saves about 7 h/week"}
ICONS = {"Sales": "sales", "Support": "support", "Bookings": "bookings", "Invoices": "invoices",
         "Marketing": "marketing", "Ops": "ops"}

# Made-up sample businesses (fictional names) and which departments we dive into for each.
BUSINESSES = [
    ("Pedal & Spoke", "bike repair shop", ["Sales", "Support", "Bookings", "Invoices", "Marketing", "Ops"], ["Bookings", "Invoices"]),
    ("Brightsmile Studio", "dental clinic", ["Bookings", "Support", "Invoices", "Marketing", "Ops"], ["Support", "Bookings"]),
    ("Fernway Interiors", "interior design studio", ["Sales", "Support", "Invoices", "Marketing", "Ops"], ["Sales", "Marketing"]),
    ("Copperpot Kitchen", "catering business", ["Sales", "Bookings", "Invoices", "Ops", "Marketing"], ["Ops", "Sales"]),
    ("Little Oak Tutors", "tutoring centre", ["Sales", "Bookings", "Support", "Invoices", "Marketing"], ["Bookings", "Support"]),
    ("Northpaw Grooming", "pet grooming salon", ["Bookings", "Support", "Marketing", "Invoices", "Ops"], ["Marketing", "Bookings"]),
    ("Clearline Plumbing", "plumbing company", ["Sales", "Support", "Bookings", "Invoices", "Ops"], ["Invoices", "Sales"]),
    ("Studio Halden", "5-person design agency", ["Sales", "Support", "Invoices", "Marketing", "Ops"], ["Sales", "Invoices"]),
    ("Mossgate Fitness", "small gym", ["Sales", "Bookings", "Support", "Marketing", "Invoices", "Ops"], ["Support", "Ops"]),
    ("Saltmarsh Stays", "4-room guesthouse", ["Bookings", "Support", "Invoices", "Marketing", "Ops"], ["Bookings", "Marketing"]),
]
# Rotation order: every business once (first focus), then every business again (second focus).
PAIRS = [(b, f[k]) for k in range(2) for b, *_rest, f in BUSINESSES]


def _sample(biz: str, focus: str) -> dict:
    name, kind, depts, _ = next(b for b in BUSINESSES if b[0] == biz)
    return {"company": name, "kind": kind,
            "departments": [{"name": d, "icon": ICONS[d]} for d in depts],
            "focus": focus,
            "agents": [{"name": n, "job": j, "metric": m} for n, j, m in AGENTS[focus]],
            "total": TOTAL[focus]}


def pick() -> dict:
    """The next made-up sample business + focus department (rotates with kv map_turn)."""
    with connect() as db:
        turn = int(kv_get(db, "map_turn", "0") or 0)
        kv_set(db, "map_turn", str(turn + 1))
    return _sample(*PAIRS[turn % len(PAIRS)])


def angle(m: dict) -> str:
    """Brief for the script writer: walk through exactly this department and these agents, in order."""
    agents = "; ".join(f"{i + 1}. {a['name']}: {a['job']} ({a['metric']})" for i, a in enumerate(m.get("agents", [])))
    depts = ", ".join(d["name"] for d in m.get("departments", []))
    return (f"Use this made-up sample business (say it is a sample, never a real client): {m.get('company')}, a "
            f"{m.get('kind')}. Open on the whole business as a map of departments ({depts}), then zoom into "
            f"{m.get('focus')} and walk through its AI agents in exactly this order, one scene each: {agents}. "
            f"Last scene zooms back out to the map: as a typical setup it {m.get('total')}. These numbers are a "
            f"typical setup, not results; never invent client results, revenue or testimonials.")


def _s(x, n: int) -> str:
    return " ".join(str(x or "").split())[:n].strip()


def extra(m: dict) -> dict:
    """props.extra for the CompanyMap composition, trimmed to what fits on screen."""
    m = m if isinstance(m, dict) else {}
    depts = [{"name": _s(d.get("name"), 16), "icon": _s(d.get("icon"), 16)}
             for d in (m.get("departments") or []) if isinstance(d, dict) and _s(d.get("name"), 16)]
    focus = _s(m.get("focus"), 16)
    names = [d["name"] for d in depts]
    if focus and focus not in names[:6]:  # the focus must be on the map
        depts = [d for d in depts if d["name"] != focus][:5] + [{"name": focus, "icon": focus.lower()}]
    depts = depts[:6]
    if not focus and depts:
        focus = depts[0]["name"]
    agents = [{"name": _s(a.get("name"), 22), "job": _s(a.get("job"), 60), "metric": _s(a.get("metric"), 24)}
              for a in (m.get("agents") or []) if isinstance(a, dict) and _s(a.get("name"), 22)][:5]
    return {"company": _s(m.get("company"), 40), "kind": _s(m.get("kind"), 40), "departments": depts,
            "focus": focus, "agents": agents, "total": _s(m.get("total"), 28)}
