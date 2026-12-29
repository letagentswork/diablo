"""Weekly reel series (owner approved 2 Dec 2026): one of each, Monday to Friday. Since 29 Dec two reels a week (Thursday
and Saturday) are for owners of small Indian businesses. Sundays stay normal reels.

The planner tags that weekday's first slot with its series; the series brief rides along with the topic into
the script; the style comes from the series (kv style:<series> once its own look is approved, else the reel style
the owner picked); "Part N" is counted when a part is POSTED, so rejected reels leave no gaps.
"""
from __future__ import annotations

import json

from .db import connect, kv_get, kv_set

SERIES = {
    "pipelines": {"name": "Agent Pipelines", "day": 0, "format": "reel",
                  "brief": "one real automation built step by step: each scene is one agent or tool in the chain, "
                           "what it hands to the next, and what the whole thing costs"},
    "company_map": {"name": "Company Map", "day": 1, "format": "reel",
                    "brief": "how one department of a small business runs on AI agents (sales, support, bookings, "
                             "invoices): the agents, what each does, real numbers"},
    "built": {"name": "We Built This", "day": 2, "format": "reel",
              "brief": "a website or app Offdefault built (our own sites or a made-up sample business, NEVER a real "
                       "business that hasn't signed): what it does, how fast it was built, what it would cost"},
    "tools": {"name": "Free Tools Thursday", "day": 3, "format": "carousel",
              "brief": "8 free tools or GitHub repos for one job, numbered, each with what it replaces"},
    "repo": {"name": "Free Repo Friday", "day": 4, "format": "reel",
             "brief": "one free GitHub repo: its stars, what paid tool it replaces, how to use it in 3 steps"},
    "owners": {"name": "For Business Owners", "day": (3, 5), "format": "reel",
               "brief": "one problem an owner of a small Indian business has today and what an AI agent does about it, step "
                        "by step; what it would do, never what it did for someone"},
}

# (who, the problem they have today, what an agent does about it). Taken in turn, so the trades keep changing.
OWNER_CASES = [
    ("clinic", "patients message for an appointment after closing time and nobody answers until morning",
     "answers on WhatsApp at any hour, offers the free slots and writes the booking into the calendar"),
    ("small hotel", "guests ask about rooms on Instagram, WhatsApp and the phone, and the front desk misses some",
     "collects every question in one place, answers the common ones and passes the rest to the desk with a summary"),
    ("shop", "customers ask \"is this in stock?\" all day while the owner is serving someone else",
     "checks the stock sheet and replies with the answer, the price in that sheet and the shop's hours"),
    ("restaurant", "table bookings come by phone during the dinner rush and get written on paper",
     "takes the booking by message, confirms the time and number of people, and keeps one list for the evening"),
    ("clinic", "people book and then don't turn up, and the slot stays empty",
     "sends a reminder the day before, asks for a yes or no, and offers a freed slot to the waiting list"),
    ("small hotel", "guests arrive and ask the same ten questions about breakfast, wifi and checkout",
     "sends each guest one clear message before arrival and answers those questions by itself"),
    ("shop", "regular customers are never told when something they like comes back",
     "keeps a list of who asked for what and drafts a message for the owner to approve when it arrives"),
    ("restaurant", "nobody has time to thank people for reviews or answer the unhappy ones",
     "drafts a polite reply to every new review for the owner to approve with one tap"),
    ("clinic", "the same questions about timings, fees and which doctor is in take up the front desk's morning",
     "answers them from the clinic's own list and hands medical questions to a person at once"),
    ("small hotel", "a guest asks for a group booking and the reply comes two days later",
     "asks for the dates and number of rooms right away and prepares a quote for the owner to check"),
    ("shop", "bills and supplier invoices sit in a drawer until the accountant calls",
     "reads a photo of each bill, files it in a sheet and lists what is due this week"),
    ("restaurant", "the kitchen finds out something has run out in the middle of service",
     "asks for a two minute stock check every afternoon and writes the order list for the morning"),
]


def for_day(weekday: int, fmt: str) -> str | None:
    return next((k for k, s in SERIES.items() if s["format"] == fmt
                 and weekday in (s["day"] if isinstance(s["day"], tuple) else (s["day"],))), None)


def pick_owner_case(record: bool = True) -> dict:
    with connect() as db:
        turn = int(kv_get(db, "owners_turn", "0") or 0)
        if record:
            kv_set(db, "owners_turn", str(turn + 1))
    return dict(zip(("who", "problem", "agent"), OWNER_CASES[turn % len(OWNER_CASES)]))


def owner_angle(c: dict) -> str:
    return (f"Talk to the owner of a {c['who']} in India. The problem they have today: {c['problem']}. Start with that moment, name the "
            f"business in the first line, then show step by step how an AI agent {c['agent']}. Say what it WOULD do. It is an example, "
            f"not a client: never invent a business, a result, money saved or a number. Ask the owner one question just before the closing comment scene.")


def angle(series_id: str | None, angle_text: str | None) -> str | None:
    """The slot's angle with the series brief added (the script writer follows it)."""
    s = SERIES.get(series_id or "")
    if not s:
        return angle_text
    return f"{angle_text + '. ' if angle_text else ''}This is our weekly series \"{s['name']}\": {s['brief']}."


def style_for(series_id: str | None) -> str | None:
    """The series' own approved look, else None (= the reel style the owner picked)."""
    if not series_id:
        return None
    with connect() as db:
        return kv_get(db, f"style:{series_id}")


def of_reel(reel) -> str | None:
    try:
        return json.loads(reel["plan_json"] or "{}").get("series")
    except (TypeError, ValueError, KeyError, IndexError):
        return None


REPO_SEARCHES = ["ai agents", "automation", "self-hosted", "llm tools", "workflow automation", "developer tools",
                 "no-code", "productivity", "web scraping", "chatbot", "voice ai", "document ai"]


# Never feature these (ban evasion, cracking, spam, personal data) and never a repo whose stars look bought.
BAD_REPO = ("reverse engineer", "crack", "bypass", "jailbreak", "spam", "mass account", "account creat", "osint",
            "scrape personal", "keylog", "stealer", "cheat", "aimbot", "unlock", "piracy", "torrent", "evade", "evasion")


def repo_ok(r: dict, today: str | None = None) -> bool:
    """A repo we'd stand behind: 1K+ stars, older than 6 months, nothing shady, stars not wildly ahead of its age."""
    from datetime import date

    text = f"{r.get('repo', '')} {r.get('about', '')} {' '.join(r.get('topics') or [])}".lower()
    if r.get("stars", 0) < 1000 or any(b in text for b in BAD_REPO):
        return False
    try:
        age = (date.fromisoformat(today or date.today().isoformat()) - date.fromisoformat(r["created"])).days
    except (KeyError, ValueError, TypeError):
        return False
    return age >= 180 and r["stars"] / max(age, 1) < 400  # >400 stars a day for its whole life = likely bought


def mentions(script: dict, repo: dict) -> bool:
    """Did the script actually talk about the picked repo (its name in the narration)?"""
    name = repo["name"].lower().replace("-", " ")
    text = " ".join(str(s.get("narration", "")) for s in script.get("scenes", [])).lower().replace("-", " ")
    return name in text


def pick_repo(record: bool = True) -> dict | None:
    """Free Repo Friday: one real, popular GitHub repo we haven't covered (facts straight from GitHub).
    record=False (style tests) leaves it free for a real Friday."""
    from .production import carousel

    with connect() as db:
        done = set(json.loads(kv_get(db, "repo_done") or "[]"))
        turn = int(kv_get(db, "repo_turn", "0"))
        for k in range(len(REPO_SEARCHES)):
            q = REPO_SEARCHES[(turn + k) % len(REPO_SEARCHES)]
            try:
                repos = carousel.github_tools(q)
            except Exception:  # noqa: BLE001
                continue
            pick = next((r for r in repos if r["repo"].lower() not in done and repo_ok(r)), None)
            if pick:
                if record:
                    kv_set(db, "repo_turn", str(turn + k + 1))
                    kv_set(db, "repo_done", json.dumps(sorted(done | {pick["repo"].lower()})))
                return pick
    return None


def repo_angle(repo: dict) -> str:
    return (f"EVERY scene is about this one repo, say its name \"{repo['name']}\" out loud, never switch to another tool. "
            f"The repo is {repo['repo']} ({repo['stars']:,} GitHub stars, real number from GitHub today): {repo['about']}. "
            f"Show it with the visual {{\"type\":\"repo\",\"repo\":\"{repo['repo']}\"}} early, and a stat scene with its real "
            f"star count. Only say what the description supports; no invented features.")


def repo_topic(repo: dict) -> str:
    return f"{repo['name']} ({repo['repo']}): {repo['about']}"[:200]


def write_repo_script(reel_id: int, repo: dict) -> dict:
    """Write the script; one more try if it drifted off the repo (the narration must name it)."""
    from .agents import script

    out = script.write(reel_id)
    if not mentions(out["script"], repo):
        out = script.write(reel_id)
    return out


def prepare(series_id: str, angle_text: str | None = None, record: bool = True) -> dict | None:
    """The plan fields for one series reel: the brief, plus its real repo (repo) or sample business (built,
    company_map). None = the series can't be made today (e.g. GitHub found no repo): make a normal reel instead."""
    s = SERIES.get(series_id)
    if not s:
        return None
    out = {"series": series_id, "angle": angle(series_id, angle_text)}
    if series_id == "repo":
        repo = pick_repo(record=record)
        if not repo:
            return None
        out.update(repo=repo, topic=repo_topic(repo), angle=f"{out['angle']} {repo_angle(repo)}")
    elif series_id == "owners":
        case = pick_owner_case(record=record)
        out.update(topic=f"For {case['who']} owners: {case['problem']}", angle=f"{angle(series_id, None)} {owner_angle(case)}")
    elif series_id in ("built", "company_map"):
        try:
            if series_id == "built":
                from .production import showcase as mod

                key = "site"
            else:
                from .production import company_map as mod

                key = "map"
            data = mod.pick()
            out.update({key: data, "topic": f"{s['name']}: {data.get('name') or data.get('company') or ''}".strip(": "),
                        "angle": f"{out['angle']} {mod.angle(data)}"})
        except Exception as e:  # noqa: BLE001 - no sample today: the plain series brief still works
            import logging

            logging.getLogger("diablo.series").warning("%s sample failed: %s", series_id, e)
    return out


def write_script(reel_id: int, plan: dict) -> dict:
    from .agents import script

    return write_repo_script(reel_id, plan["repo"]) if isinstance(plan.get("repo"), dict) else script.write(reel_id)


def render_extras(reel) -> dict:
    """What a series reel's render needs besides the script: the series name, the real repo (repo cards), the demo
    site (Showcase) or the business map (Company Map). Never raises: a missing piece = the look's own fallback."""
    try:
        plan = json.loads(reel["plan_json"] or "{}")
    except (TypeError, ValueError, KeyError, IndexError):
        return {}
    s = SERIES.get(plan.get("series") or "")
    out = {"eyebrow": s["name"]} if s else {}
    if isinstance(plan.get("repo"), dict):
        out["repo"] = plan["repo"]
    try:
        if isinstance(plan.get("site"), dict):
            from .config import ROOT
            from .production import showcase

            out["extra"] = plan["site"]  # sections, colours, domain, build time, price for the callouts
            out["site_html"] = str(showcase.site_html(plan["site"], ROOT / "renders" / f"site-{reel['id']:04d}"))
        if isinstance(plan.get("map"), dict):
            from .production import company_map

            out["extra"] = company_map.extra(plan["map"])
    except Exception as e:  # noqa: BLE001
        import logging

        logging.getLogger("diablo.series").warning("render extras failed: %s", e)
    return out


def part_label(reel_id: int, count: bool = True) -> str:
    """'Agent Pipelines · Part 3' for a series reel ('' otherwise). count=True takes the next number (call it when
    the reel is posted); the number is kept on the reel, so YouTube and Instagram show the same one."""
    with connect() as db:
        row = db.execute("SELECT plan_json FROM reels WHERE id=?", (reel_id,)).fetchone()
        plan = json.loads((row and row[0]) or "{}")
        sid = plan.get("series")
        if sid not in SERIES:
            return ""
        if not plan.get("part") and count:
            n = int(kv_get(db, f"series_part:{sid}", "0")) + 1
            kv_set(db, f"series_part:{sid}", str(n))
            plan["part"] = n
            db.execute("UPDATE reels SET plan_json=? WHERE id=?", (json.dumps(plan), reel_id))
        return f"{SERIES[sid]['name']} · Part {plan['part']}" if plan.get("part") else SERIES[sid]["name"]
