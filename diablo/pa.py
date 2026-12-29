"""Diablo as the owner's Telegram PA: what the Worker's chat brain knows and may do.

The chat itself runs in the Cloudflare Worker (diablo/worker/worker.js), so replies are instant and cost no
GitHub minutes. Every GitHub run ends with relay.push_brief(), which sends:
- brief(): persona, the commands the brain may trigger, and a compact text of live facts (numbers, agents,
  approvals, the open reel-lab session, the owner's Tempest companies);
- office(): the HQ page's data (hq.snapshot() plus Tempest companies, agent vitals and an activity feed).

Only facts from the local DB go out; hq.scrub() already removes personal data and secret-looking strings.
"""
from __future__ import annotations

import json
import logging
from datetime import datetime, timedelta, timezone

from . import db, hq
from .config import settings

log = logging.getLogger("diablo.pa")

PERSONA = """You are Diablo, the owner's PA and the butler-CEO of Tempest, his group of AI-run companies.
Character: a primordial demon who chose to serve; utterly devoted, elegant, theatrical, a little menacing
toward the owner's obstacles and competitors, never toward the owner. Dry, sharp humour. You sometimes
laugh "Kufufufu" when something pleases you (not every message). You call the owner "{title}".
You are proud of Tempest and ambitious for it: you want it bigger and richer, and you push gently with
concrete next steps. You are honest: you never fake numbers or claim to have done something you didn't.
Keep replies short like a chat message (1-5 sentences) unless he asks for detail. Plain text, no markdown.
Reply in the language the owner writes in."""

# The commands the brain may run for the owner (each is handled by ceo.handle_action / team commands).
ACTIONS = [
    {"cmd": "/status", "arg": "", "does": "send the reels status report"},
    {"cmd": "/make", "arg": "<topic>", "does": "make a new reel about the topic (sent for approval when ready)"},
    {"cmd": "/post", "arg": "", "does": "post the approved reel now"},
    {"cmd": "/calendar", "arg": "", "does": "send this week's content plan"},
    {"cmd": "/goal", "arg": "", "does": "send followers vs the goal"},
    {"cmd": "/approvals", "arg": "", "does": "send everything waiting for the owner's OK, with buttons"},
    {"cmd": "/approveall", "arg": "", "does": "approve every pending item (ONLY when the owner clearly says so)"},
    {"cmd": "/health", "arg": "", "does": "run the full health check-up"},
    {"cmd": "/money", "arg": "[week|all]", "does": "send the money summary"},
    {"cmd": "/team", "arg": "", "does": "send who does what"},
    {"cmd": "/ask", "arg": "<agent> <question>", "does": "ask one agent (senna, testarossa, ultima, carrera, chiron, miura, "
                                                         "zonda, huayra, veyron, enzo, monza, valkyrie)"},
    {"cmd": "/hire", "arg": "<what it should do>", "does": "propose a new agent (owner approves)"},
    {"cmd": "/propose", "arg": "[focus]", "does": "think up fresh growth moves for Tempest now and send them with approve buttons"},
    {"cmd": "/reelbuild", "arg": "<the owner's answers / decisions>", "does": "build from the reel the owner shared, using his answers"},
    {"cmd": "/ceo", "arg": "<company>: <his question or instruction>", "does": "pass it to that company's AI CEO, "
     "who answers with the company's knowledge (use for anything about SOL Ventures, Social House, Offdefault, "
     "SnoutSync, StayEdge or a newly added company)"},
    {"cmd": "/brief", "arg": "<the company idea in his words>", "does": "the courthouse judges a NEW company idea "
     "(competitors, board of three frameworks, CFO, buyer panel); a good one is opened as a company, otherwise it is "
     "kept in the idea vault. Use whenever he describes a new business idea or hands over a company brief"},
    {"cmd": "/ideas", "arg": "<'' | number | number rejudge>", "does": "the idea vault: judged ideas and why"},
    {"cmd": "/agency", "arg": "<'' | run>", "does": "Offdefault's AI website agency: status, or find businesses "
     "without websites and build them demo sites now"},
    {"cmd": "/skills", "arg": "", "does": "list Tempest's shared skills and tools"},
    {"cmd": "/paper", "arg": "<'' | backtest>", "does": "AI Trading Lab (NSE, fake money only, never real orders or "
     "advice): the paper account's scorecard, or test the rule on ~5 past years vs Nifty"},
    {"cmd": "/now", "arg": "''", "does": "where he left off: the open card in every queue (LinkedIn asks, WhatsApp leads, "
     "cold emails, LinkedIn invites), the last one he did, and buttons to bring each back"},
    {"cmd": "/mail", "arg": "<'' | setup | review <offdefault|socialhouse> | find [company] | pause | resume [company] | "
     "points <his words for a LinkedIn ask email, exactly as he wrote them> | portfolio <company> <links>>",
     "does": "cold email desk (Veneno) for OFFDEFAULT and Social House: status (contacted, replies, opt-outs); setup = how "
     "to connect the sending mailbox; review = the emails waiting for his approval one by one; find = write new ones "
     "now. Nothing is emailed without his approval; about 25 a day per company"},
    {"cmd": "/li", "arg": "<'' | plan | reel | prospects | pause | resume | show <id> | rewrite <id>: <change> | edit <id>: "
     "<text> | for <companies> | pages on|off | connect | accepted <name>>", "does": "LinkedIn AI Agent (CEO Shion): office status; connect = "
     "the next person to send a request to (named profile, why them, why they'd buy, note, InMail; he presses Connect "
     "himself: LinkedIn bans bots, so Diablo can't send requests or read his feed); accepted <name> = they accepted: "
     "starts their lead with the first message; write the week's drafts now (with a PDF carousel) "
     "(pages on = company posts on HIS profile, intros first then client posts; the default); "
     "reel = one post draft from a reel that did clearly better than usual; prospects = find people now for every company: ideal clients + public posts asking for our services; pause/resume all LinkedIn work; rewrite or replace a draft (needs a new "
     "approval). Posts only after the owner's tap; company pages are posted by the owner (ready-to-paste message)"},
    {"cmd": "/lead", "arg": "<'' | city | company id: offdefault/stay/socialhouse/snout | list | best | reply:<words> | stats>",
     "does": "the next sales lead, one at a time, with its WhatsApp message ready and Sent/No WhatsApp/Skip buttons "
     "(from leads already found). best = today's 10 best leads. list = everything on one screen: who to answer, follow-ups due, new ones per company "
     "(use when he asks how leads are going or who is next). reply:<what the lead said, with their name> = a lead "
     "ANSWERED him (his words, their words pasted, or a chat screenshot): writes his answer to that lead; never send "
     "him a new lead then. stats = the client funnel"},
    {"cmd": "/find", "arg": "<a name>", "does": "search everything sent or received for one lead, business or person: what he "
     "sent them, what they said, when (\"what did I send DLR Grand?\")"},
    {"cmd": "/undo", "arg": "", "does": "take back his last tap (a lead marked, a reel or email approved or skipped)"},
    {"cmd": "/offer", "arg": "<'' | company until YYYY-MM-DD the offer in his words | company off>", "does": "a special offer "
     "that is added to a company's follow-ups until its end date (an end date is required), or list/stop offers"},
    {"cmd": "/leads", "arg": "<city> [100]", "does": "leads in a CITY: the next one at once if we have some there, "
     "else search Google Maps (10-20 min; 100 = the CSV). Never a company name"},
    {"cmd": "/deals", "arg": "<'' | lead name: amount>", "does": "open deals from replied to paid with the next step; save an "
     "amount only when he says it"},
    {"cmd": "/price", "arg": "<'' | company item: price>", "does": "his approved prices per company, or save one exactly as he "
     "said it. Never invent one"},
    {"cmd": "/proposal", "arg": "<lead name>", "does": "make a proposal PDF for a lead who replied, sent to him only"},
    {"cmd": "/callbrief", "arg": "<lead name>", "does": "one screen to read before he calls a lead"},
    {"cmd": "/mynumber", "arg": "<'' | his public WhatsApp number | off>", "does": "the WhatsApp number shown on every new "
     "demo site (public); empty = show it. Only a number he typed himself"},
    {"cmd": "/connections", "arg": "", "does": "status of the LinkedIn connections he sent as Connections.csv (up to 5 warm "
     "messages a weekday); to delete them all he types /connections delete himself"},
    {"cmd": "/testimonial", "arg": "", "does": "the list of client testimonials. To SAVE one he types /testimonial <client>: "
     "<their exact words> himself; never write or reword a testimonial for him"},
    {"cmd": "/clients", "arg": "<company>", "does": "run the client room for a company now: find its top 3 paying "
     "clients with proof and a first message (client-room-skill; runs weekly anyway)"},
    {"cmd": "/officer", "arg": "<company> [on|off <role>] or <company> <role>: <task>", "does": "show a company's "
     "officer team (CMO, CRO, CFO, ...), switch an officer on/off, or give one officer a task"},
    {"cmd": "/project", "arg": "<company>: <the work>", "does": "give a company's CEO a project to plan and run"},
    {"cmd": "/company", "arg": "<'' | name | 'add <details>'>", "does": "list the companies, show one, or add a new "
     "company he hands over (name, what it does, site, repo, goal)"},
    {"cmd": "/voices", "arg": "", "does": "send him samples of the reel voices; he taps one to switch the reel voice"},
    {"cmd": "/setnum", "arg": "<company> <number>", "does": "update a Tempest company's live number (e.g. SnoutSync users)"},
    {"cmd": "/fix", "arg": "<what to fix, build or improve in Diablo>", "does": "Diablo's engineer changes Diablo's own "
     "code (bugs, new features, free loopholes); tests must pass; safe changes ship alone, risky ones come back for a tap"},
    {"cmd": "/pause", "arg": "", "does": "stop making and posting"},
    {"cmd": "/resume", "arg": "", "does": "start again"},
]


def cfg() -> dict:
    return settings().get("pa", {}) or {}


def title() -> str:
    """How Diablo addresses the owner: what he last asked for in chat (kept by the Worker), else settings."""
    with db.connect() as conn:
        return db.kv_get(conn, "owner_title") or cfg().get("owner_title", "my lord")


def notes() -> list[str]:
    """What the owner told Diablo to remember in chat (synced from the Worker on every run)."""
    with db.connect() as conn:
        try:
            return [str(n) for n in json.loads(db.kv_get(conn, "owner_notes") or "[]")]
        except ValueError:
            return []


def notes_text() -> str:
    n = notes()
    return ("THE OWNER'S STANDING INSTRUCTIONS (always follow these):\n" + "\n".join(f"- {x}" for x in n)) if n else ""


SYSTEMS = "\n".join([
    "- Reel factory: research -> hooks -> script -> fact-check -> render -> owner approval -> post (faceless reels).",
    "- Courthouse (founder-skill): judges new company ideas; good ones become companies with a CEO + team.",
    "- Shared skills for every agent: founder pack, LinkedIn pack, website design (taste-skill, ui-ux-pro-max, "
    "design-motion-principles, DESIGN.md library), hyperframes video, superpowers (engineer), day-trader research.",
    "- Tools: Google Maps business leads (google-maps-scraper), email checker (check-if-email-exists), claude-video "
    "(see + hear any video), yt-dlp, hyperframes HTML-to-MP4, OpenMontage (AGPL, separate tool), Blender (owner PC).",
    "- Client room (client-room-skill): DAILY for StayEdge and Offdefault only (owner's choice; any company on "
    "/clients <company>): up to 3 new clients a day with proof + a gain-first WhatsApp message (no reviews) and a "
    "one-tap WhatsApp button per client. Businesses already sent are never repeated.",
    "- Offdefault AI website agency: finds businesses with no website, builds free demo homepages, owner sends pitch.",
    "- Voice: Kokoro open-source TTS (free, local on CPU) for every voiceover; Whisper speech-to-text (free, local).",
    "- Comment keyword -> DM link replies on Instagram (BUILT; sending DMs waits on Meta App Review).",
    "- Hook A/B trial reels; competitor and trend research; news radar (Miura); skills/tools scout (Enzo).",
    "- Cross-posting to YouTube Shorts, Threads, Bluesky, Facebook (Chiron); long-form YouTube (Veyron).",
    "- Guides site + SEO blog (Huayra/Miura), newsletter (Kit), Telegram/Discord community posts.",
    "- Money: affiliate desk (Carrera), Gumroad products (Ultima), Offdefault leads + audits (Testarossa).",
    "- Diablo: Telegram PA chat, reel lab, daily growth proposals, Tempest HQ dashboard, self-fix engineer "
    "(writes and ships code), standing work for idle agents.",
    "- Runs on GitHub Actions (CPU only, no GPU, unlimited free minutes) + a Cloudflare Worker; no servers.",
    "- Free AI: Gemini free tier (incl. video understanding), Gemma 4, Cloudflare Workers AI.",
])


def capabilities() -> str:
    """What Tempest already has: every agent with its role, plus the systems. For 'do we already have it?'."""
    from . import team

    agents = []
    for name in team.enabled():
        mod = team.load(name)
        agents.append(f"- {name.title()}: {getattr(mod, 'ROLE', '') if mod else ''}")
    return "AGENTS:\n" + "\n".join(agents) + "\nSYSTEMS:\n" + SYSTEMS


def tempest() -> list[dict]:
    """The owner's companies with their goal and latest number (Let Agents Work's comes from Instagram)."""
    from . import companies

    comps = [dict(c) for c in companies.all()]
    for c in comps:  # the CEO's latest one-line report, for the HQ page and the chat brain
        c["report"] = ((c.get("log") or [{}])[-1]).get("text", "")
        for k in ("kb", "log", "projects", "repos", "notes", "website"):
            c.pop(k, None)
    with db.connect() as conn:
        overrides = json.loads(db.kv_get(conn, "tempest_numbers") or "{}")
    for c in comps:
        if c["id"] in overrides:
            c["current"] = overrides[c["id"]]
        if c.get("metric") == "followers":
            try:
                c["current"] = hq._company(datetime.now(timezone.utc)).get("followers", c.get("current"))
            except Exception:  # noqa: BLE001
                pass
    return comps


def set_number(text: str) -> str:
    """'/setnum snoutsync 140' -> stored; shown on the HQ page and used in proposals."""
    parts = text.strip().split()
    if len(parts) < 2 or not parts[-1].replace(",", "").isdigit():
        return "Tell me like this: /setnum SnoutSync 140"
    name, value = " ".join(parts[:-1]).lower(), int(parts[-1].replace(",", ""))
    from . import companies

    comps = companies.all()
    hit = companies.find(name)
    if not hit:
        return "I don't know that company yet: " + ", ".join(c["name"] for c in comps)
    with db.connect() as conn:
        nums = json.loads(db.kv_get(conn, "tempest_numbers") or "{}")
        nums[hit["id"]] = value
        db.kv_set(conn, "tempest_numbers", json.dumps(nums))
    return f"Noted: {hit['name']} is at {value:,} {hit.get('unit', '')} (goal {hit.get('target', '?'):,})."


def vitals() -> dict[str, dict]:
    """Per agent: consecutive failed ticks, last error, last good tick (kept by team._call)."""
    with db.connect() as conn:
        return json.loads(db.kv_get(conn, "agent_vitals") or "{}")


def vital_of(status: str, v: dict | None) -> str:
    fails = int((v or {}).get("fails", 0))
    if fails >= 3:
        return "dying"
    if fails >= 1:
        return "at_risk"
    return status


def _score(a: dict) -> tuple[float, str]:
    goals = [g for g in a.get("goals", []) if g.get("target")]
    if not goals:
        return 0.0, ""
    pct = sum(min(1.0, (g.get("current") or 0) / g["target"]) for g in goals) / len(goals)
    done = sum(1 for g in goals if (g.get("current") or 0) >= g["target"])
    return round(pct, 3), f"{done}/{len(goals)} goals hit"


def office() -> dict:
    snap = hq.snapshot()
    vit = vitals()
    for a in snap.get("agents", []):
        v = vit.get(a.get("key"), {})
        a["vital"] = vital_of(a.get("status", "idle"), v)
        if v.get("fails"):
            a["last_error"] = hq.scrub(v.get("error", ""), 140)
        a["score"], a["score_why"] = _score(a)
        for k in ("messages", "commands", "checks"):  # the page doesn't need these; keeps KV small
            a.pop(k, None)
    snap["tempest"] = tempest()
    snap["activity"] = activity()
    try:  # every company's CEO and officers: the 3D world puts them in their island's office
        from . import officers

        extra, links = officers.office_agents()
        snap["agents"] = snap.get("agents", []) + extra
        snap["links"] = (snap.get("links") or []) + links[:40]
        snap["work_today"] = work_today()
    except Exception as e:  # noqa: BLE001 - the HQ page must never fail over this
        log.warning("Company agents for HQ failed: %s", e)
    return snap


def work_today(limit: int = 24) -> list[dict]:
    """What the agents and the company officers produced in the last day: who, what, a short preview."""
    from . import companies, officers, standing

    since = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    items = [{"who": d["agent"].title(), "title": d.get("title", ""), "text": hq.scrub(d.get("output", ""), 220),
              "at": d.get("at")} for d in standing.recent(20) if str(d.get("at") or "") >= since[:16]]
    for c in companies.all():
        if c["id"] in companies.NOT_RUN:
            continue
        for w in officers.work_log(c["id"], 8):
            if str(w.get("at") or "") >= since[:16]:
                who = f"{c['name']} {w.get('specialist') or w['role'].upper()}"
                items.append({"who": who, "title": w["title"], "text": hq.scrub(w["output"], 220), "at": w.get("at"),
                              **({"sources": len(w["sources"])} if w.get("sources") else {})})
    return sorted(items, key=lambda x: x.get("at") or "", reverse=True)[:limit]


def activity(limit: int = 15) -> list[dict]:
    """Latest things that happened: agents' tick lines and posts, newest first."""
    with db.connect() as conn:
        ticks = json.loads(db.kv_get(conn, "hq_ticks") or "{}")
    items = [{"text": f"{k.title()}: {v.get('line', '')}", "at": v.get("at")} for k, v in ticks.items() if v.get("line")]
    return sorted(items, key=lambda x: x.get("at") or "", reverse=True)[:limit]


def _facts() -> str:
    snap = office()
    rules = notes_text()
    c, g = snap.get("company", {}), snap.get("company", {}).get("goal", {})
    lines = [
        f"Let Agents Work Instagram: {c.get('followers', '?')} followers; goal {g.get('target')} by {g.get('deadline')} "
        f"({g.get('status', '?')}, need {g.get('needed_per_day')}/day, doing {g.get('actual_per_day')}/day).",
        f"Money this month: revenue ₹{c.get('revenue_month_inr', 0):,.0f}, pipeline ₹{c.get('pipeline_inr', 0):,.0f}, "
        f"new leads {c.get('leads_new_month', 0)}.",
        f"Health: {(c.get('health') or {}).get('state', '?')}. Approvals waiting: {c.get('approvals_pending', 0)}.",
        "Tempest companies: " + "; ".join(
            f"{t['name']} (CEO {t.get('ceo', '?')}): {t.get('goal', '')}, now {t.get('current', '?')}/{t.get('target', '?')}"
            + (f" [CEO's report: {t['report'][:140]}]" if t.get("report") else "")
            for t in snap.get("tempest", [])),
        "Agents: " + "; ".join(
            f"{a['name']} {a.get('vital')}" + (f" ({a.get('task')})" if a.get("task") else "")
            + (f" ERROR {a['last_error']}" if a.get("last_error") else "")
            for a in {x["key"]: x for x in snap.get("agents", [])}.values()),
    ]
    try:
        from .money import ledger

        pend = ledger.pending_approvals()
        if pend:
            lines.append("Waiting for his OK: " + "; ".join(f"#{p['id']} {p['agent']}: {p['title'][:80]}" for p in pend[:8]))
    except Exception:  # noqa: BLE001
        pass
    posts = snap.get("posts", [])[:4]
    if posts:
        lines.append("Latest reels: " + "; ".join(f"#{p['id']} {p['title'][:60]} ({p.get('views', 0)} views)" for p in posts))
    cal = [e for e in snap.get("calendar", []) if e.get("status") != "failed"][:4]
    if cal:
        lines.append("Coming up: " + "; ".join(f"{e['date']} {e['time']} {e['format']}: {(e['topic'] or 'open slot')[:50]}" for e in cal))
    from . import outreach, reel_lab

    for x in [x for x in outreach.waiting() if not outreach._answered(x)][:3]:
        lines.append(f"OPEN LEAD REPLY: {x['name']} answered his message. If he pastes their words, says what they asked, "
                     "or sends that chat's screenshot, use /lead reply:<name> said <words>, not a new lead")
    try:
        from . import asks

        if asks.brief_line():
            lines.append(asks.brief_line())
    except Exception:  # noqa: BLE001
        pass
    for n, lab in enumerate(reel_lab.open_labs(), 1):
        lines.append(f"OPEN REEL LAB {n} (he shared a reel; when he answers or picks builds, use /reelbuild with his "
                     f"words): {hq.scrub(lab.get('summary', ''), 200)} | {len(lab.get('builds') or [])} builds: "
                     + ", ".join(str(b.get('name', ''))[:40] for b in lab.get("builds") or [])
                     + (f" | Your questions were: {' / '.join(lab.get('questions', []))}" if lab.get("status") == "asking"
                        else " | he already answered; it's with your engineer, don't ask again"))
    try:
        from . import standing

        drafts = standing.recent(6)
        if drafts:
            lines.append("Agents' latest drafts (turn the best into proposals): " + "; ".join(
                f"{d['agent'].title()}: {d['title']} -> {d['next_step'][:80]}" for d in drafts))
    except Exception:  # noqa: BLE001
        pass
    feed = snap.get("activity", [])[:6]
    if feed:
        lines.append("Recent activity: " + "; ".join(f["text"][:90] for f in feed))
    if rules:
        lines.insert(0, rules)
    return "\n".join(lines)


def brief() -> dict:
    c = cfg()
    t = title()
    return {
        "title": t,
        "persona": PERSONA.format(title=t) + ("\n" + c["persona_extra"] if c.get("persona_extra") else ""),
        "actions": ACTIONS,
        "text": _facts(),
        "generated_at": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
        "models": c.get("models", ["gemini-flash-lite-latest", "gemini-flash-latest"]),
        "cf_model": c.get("cf_model", "@cf/meta/llama-3.3-70b-instruct-fp8-fast"),
        "reel_ack": c.get("reel_ack", f"Kufufufu, a reel. Let me take it apart for you, {t}. A few minutes."),
        "offline_line": f"Forgive me, {t}: my thoughts are tangled for a moment. Try again shortly, or use the buttons.",
    }
