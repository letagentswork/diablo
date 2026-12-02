"""Weekly reel series (owner approved 2 Dec 2026): one of each, Monday to Friday. Weekends stay normal reels.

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
}


def for_day(weekday: int, fmt: str) -> str | None:
    return next((k for k, s in SERIES.items() if s["day"] == weekday and s["format"] == fmt), None)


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
