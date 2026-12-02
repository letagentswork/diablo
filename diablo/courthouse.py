"""Tempest's courthouse: the owner's company briefs are judged here with the founder-skill pack
(github.com/Jakeschincariol/founder-skill, MIT; installed at .claude/skills/founder-*).

/brief <the idea>  (or a company brief in chat) ->
  1. the idea file (name, customer, product + price, where/how, budget), facts only;
  2. the competitor scout (real web research, every fact linked);
  3. the board: three members, each ONE published framework (Offers, Monopoly, Product: lenses.md), score + vote;
  4. the CFO: unit economics and margin;
  5. the consumer panel: a dozen simulated buyers from the target customer;
  -> the verdict. GO: the company is opened in Tempest (CEO from the reserve names, a starting team whose first
     project is getting clients; anything public or any first contact still waits for the owner's tap).
     NOT YET: kept in the idea vault (kv idea:<n>) with the reasons and what would change the verdict.
/ideas lists the vault; /ideas <n> shows one; /ideas <n> rejudge runs it again (after he changed something).
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timezone

from . import db, fmt, llm, telegram
from .config import ROOT

log = logging.getLogger("diablo.courthouse")
SKILLS = ROOT / ".claude" / "skills"
STARTING_TEAM = ["cro", "cmo", "cco", "cfo", "customer"]
PANEL = 12  # simulated buyers (founder-consumer runs 100 with sub-agents; one free call holds a dozen honestly)


def _skill(name: str, file: str = "SKILL.md", limit: int = 3500) -> str:
    p = SKILLS / name / file
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return ""
    if file == "SKILL.md" and text.startswith("---"):  # drop the front matter
        text = text.split("---", 2)[-1]
    return text[:limit]


IDEA = """You are the clerk of the court. From the owner's brief, write the idea file. Facts only: never invent a
budget, market size or competitor; what is missing stays missing.
BRIEF: {brief}
OWNER'S STANDING INSTRUCTIONS: {notes}
JSON only: {{"name": "business name or a working name", "what": "one sentence", "who": "the target customer, specific",
"sells": "core product and its price (or 'price not set')", "where": "city/online, how customers find it, delivery",
"budget": "money, time, skills, constraints (or 'not given')", "missing": ["what the brief does not say"],
"searches": ["2-3 web searches to find its direct competitors and their prices"]}}"""

COMPETITORS = """You are the Competitor Scout of the founder pack. Method:
{skill}

THE IDEA: {idea}
WEB RESEARCH (numbered sources, may be noisy): {research}
Use only facts from the research; link every fact with its source number. JSON only:
{{"direct": [{{"name": "...", "price": "...", "positioning": "...", "complaints": "...", "source": n}}],
"substitutes": ["what customers use instead"], "gap": "the opening, if any, in one sentence"}}"""

LENS = """You are a member of the founder pack's board of directors applying ONLY the {lens} lens below. You are not
the person the lens comes from; never speak as them or quote them.
{lenses}

THE IDEA: {idea}
COMPETITORS FOUND: {competitors}
Score the business, not the founder. No made-up facts: name missing numbers as open questions. JSON only:
{{"score": 1-10, "vote": "FUND|FUND IF|PASS", "strong": ["..."], "kill": ["the top 3 risks, most dangerous first"],
"questions": ["..."], "conditions": ["if FUND IF"]}}"""

CFO = """You are the founder pack's CFO. Method:
{skill}

THE IDEA: {idea}
Work out the unit economics from what is known; mark every assumption as an assumption; no invented market sizes.
JSON only: {{"price": "...", "unit_cost": "...", "gross_margin_pct": number or null, "break_even": "...",
"cash_needed_to_start": "...", "verdict": "one sentence: can this make money at $0 start?", "assumptions": ["..."]}}"""

CONSUMER = """You are the founder pack's consumer panel. Method (scaled to {n} buyers in one pass):
{skill}

THE IDEA: {idea}
COMPETITORS: {competitors}
Create {n} distinct, realistic buyers from the target customer (vary budget, urgency, scepticism) and put the offer
to each honestly. JSON only: {{"buyers": [{{"who": "...", "buys": true/false, "price_ok": true/false,
"objection": "...", "what_would_change_mind": "..."}}], "top_objections": ["..."], "best_segment": "..."}}"""


def _vault_key(n: int) -> str:
    return f"idea:{n:04d}"


def ideas() -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute("SELECT value FROM kv WHERE key LIKE 'idea:%' ORDER BY key").fetchall()
    return [json.loads(v) for (v,) in rows]


def _save(rec: dict) -> dict:
    with db.connect() as conn:
        db.kv_set(conn, _vault_key(rec["n"]), json.dumps(rec, ensure_ascii=False))
    return rec


def judge(brief: str, n: int | None = None) -> dict:
    """Run the courthouse on a brief. Returns the case record (also saved in the vault)."""
    from . import pa, webtools

    notes = pa.notes_text() or "none"
    idea = llm.ask_json(IDEA.format(brief=brief[:4000], notes=notes), max_tokens=1200)
    idea_txt = json.dumps({k: idea.get(k) for k in ("name", "what", "who", "sells", "where", "budget")}, ensure_ascii=False)
    research = webtools.research([str(q) for q in (idea.get("searches") or [])][:3])
    comp = llm.ask_json(COMPETITORS.format(skill=_skill("founder-competitors", limit=1800), idea=idea_txt,
                                           research=research[:8000]), max_tokens=1800)
    comp_txt = json.dumps(comp, ensure_ascii=False)[:2500]
    lenses = _skill("founder-board", "lenses.md", 4200)
    board = {}
    for lens in ("Offers", "Monopoly", "Product"):
        try:
            board[lens] = llm.ask_json(LENS.format(lens=lens, lenses=lenses, idea=idea_txt, competitors=comp_txt), max_tokens=1200)
        except Exception as e:  # noqa: BLE001 - a missing memo is recorded, not invented
            board[lens] = {"score": None, "vote": "ABSENT", "kill": [f"memo failed: {e}"[:120]]}
    cfo = llm.ask_json(CFO.format(skill=_skill("founder-cfo", limit=2500), idea=idea_txt), max_tokens=1200)
    panel = llm.ask_json(CONSUMER.format(n=PANEL, skill=_skill("founder-consumer", limit=2500), idea=idea_txt,
                                         competitors=comp_txt), max_tokens=3000)
    rec = verdict({"brief": brief[:4000], "idea": idea, "competitors": comp, "board": board, "cfo": cfo, "panel": panel})
    if n is None:
        n = max([i["n"] for i in ideas()] or [0]) + 1
    rec.update(n=n, at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
    return _save(rec)


def verdict(case: dict) -> dict:
    """GO when the board backs it (2+ FUND/FUND IF, average score 6.5+), the panel would buy (30%+) and the CFO sees
    a positive margin. Otherwise NOT YET, with the reasons. Rule-based: the brains give opinions, this decides."""
    votes = [m.get("vote") for m in case["board"].values()]
    scores = [m.get("score") for m in case["board"].values() if isinstance(m.get("score"), (int, float))]
    avg = round(sum(scores) / len(scores), 1) if scores else 0
    backed = sum(v in ("FUND", "FUND IF") for v in votes)
    buyers = [b for b in (case["panel"].get("buyers") or []) if isinstance(b, dict)]
    buy_pct = round(100 * sum(bool(b.get("buys")) for b in buyers) / len(buyers)) if buyers else 0
    margin = case["cfo"].get("gross_margin_pct")
    why = []
    if backed < 2:
        why.append(f"the board did not back it ({', '.join(str(v) for v in votes)})")
    if avg < 6.5:
        why.append(f"board score {avg}/10 (needs 6.5)")
    if buy_pct < 30:
        why.append(f"only {buy_pct}% of the buyer panel would buy (needs 30%)")
    if isinstance(margin, (int, float)) and margin <= 0:
        why.append(f"no margin ({margin}%)")
    case.update(go=not why, avg=avg, backed=backed, buy_pct=buy_pct, why=why)
    return case


def _report(rec: dict) -> fmt.Html:
    e, idea = fmt.esc, rec["idea"]
    board = " · ".join(f"{k} {m.get('score', '?')}/10 {m.get('vote', '?')}" for k, m in rec["board"].items())
    kills = []
    for m in rec["board"].values():
        kills += [k for k in (m.get("kill") or [])[:1]]
    out = [f"<b>⚖️ The court on: {e(idea.get('name', 'your idea'))}</b>", e(str(idea.get("what", ""))), "",
           f"<b>Board:</b> {e(board)} (avg {rec['avg']})",
           f"<b>Buyer panel:</b> {rec['buy_pct']}% of {PANEL} would buy" + (f"; best fit: {e(str(rec['panel'].get('best_segment', '')))}" if rec["panel"].get("best_segment") else ""),
           f"<b>CFO:</b> {e(str(rec['cfo'].get('verdict', '')))}",
           f"<b>Competitors:</b> {e(', '.join(str(c.get('name')) for c in (rec['competitors'].get('direct') or [])[:4]) or 'none found')}"]
    if kills:
        out += ["", "<b>What could kill it</b>", *(f"• {e(str(k))}" for k in kills[:3])]
    return fmt.Html("\n".join(out))


def hear(brief: str) -> str:
    """The owner's /brief: judge it, then open the company or keep it in the vault. Returns the closing message."""
    if len(brief.split()) < 6:
        return "Tell me the idea like this: /brief <what it is, who it's for, what it sells and for how much, where>"
    telegram.send("⚖️ The court is in session: researching competitors, then the board, the CFO and a buyer panel. A few minutes.")
    rec = judge(brief)
    telegram.send(_report(rec))
    if rec["go"]:
        return open_company(rec)
    return (f"\U0001f5c4 Not yet: {'; '.join(rec['why'])}. Kept in the idea vault as #{rec['n']}. "
            f"Change the idea and send /ideas {rec['n']} rejudge, or /ideas to see the vault.")


def open_company(rec: dict) -> str:
    """GO: the court's idea becomes a Tempest company with a CEO and a starting team whose first job is clients."""
    from . import companies, officers

    idea = rec["idea"]
    name = str(idea.get("name") or f"Company {rec['n']}")[:60]
    c = companies.find(name) or {"id": companies._slug(name), "name": name, "ceo": companies._next_ceo(), "projects": [],
                                 "log": [], "added": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    c.update(what=str(idea.get("what", ""))[:300], goal="First 10 paying customers", unit="customers", current=0, target=10,
             kb="\n".join(f"- {k}: {idea.get(k)}" for k in ("what", "who", "sells", "where", "budget") if idea.get(k))
             + f"\n- The court (#{rec['n']}): board avg {rec['avg']}, {rec['buy_pct']}% of the buyer panel would buy."
             + f"\n- Board conditions: {'; '.join(x for m in rec['board'].values() for x in (m.get('conditions') or [])[:2])}"
             + f"\n- Top objections: {'; '.join(rec['panel'].get('top_objections') or [])}",
             idea=rec["n"])
    c.setdefault("projects", []).append({"what": "Get the first 10 paying customers (outreach drafts for the owner's tap)",
                                         "status": "open", "at": datetime.now(timezone.utc).date().isoformat()})
    companies.save(c)
    for role in STARTING_TEAM:
        o = officers.get(c["id"], role)
        o.update(active=True, inbox=o.get("inbox") or [])
        officers.put(c["id"], role, o)
    officers.tell(c["id"], "cro", "Build the first lead list and outreach drafts for the first 10 customers; the owner taps before any contact.", "The court")
    rec.update(company=c["id"])
    _save(rec)
    return (f"\U0001f3e2 GO. {name} is open in Tempest: CEO {c['ceo']}, with a CRO, CMO, CCO, CFO and customer officer. "
            f"First project: the first 10 paying customers. Their first report comes with tomorrow's company updates; "
            f"nothing goes out to anyone without your tap.")


def vault(arg: str = "") -> str:
    """/ideas · /ideas <n> · /ideas <n> rejudge"""
    parts = arg.split()
    if parts and parts[0].lstrip("#").isdigit():
        n = int(parts[0].lstrip("#"))
        rec = next((i for i in ideas() if i["n"] == n), None)
        if not rec:
            return f"No idea #{n} in the vault."
        if len(parts) > 1 and parts[1].lower().startswith("rejudge"):
            new = judge(rec["brief"] + (" " + " ".join(parts[2:]) if len(parts) > 2 else ""), n=n)
            telegram.send(_report(new))
            return open_company(new) if new["go"] else f"Still not yet: {'; '.join(new['why'])}."
        return str(_report(rec)) + ("\n\nOpened as a company." if rec.get("company") else f"\n\nWhy not yet: {'; '.join(rec['why'])}")
    items = ideas()
    if not items:
        return "The idea vault is empty. Send me a company brief: /brief <your idea>"
    return "\U0001f5c4 Idea vault\n" + "\n".join(
        f"#{i['n']} {i['idea'].get('name', '?')}: {'opened' if i.get('company') else 'not yet'} (board {i['avg']}, panel {i['buy_pct']}%)"
        for i in items[-15:])
