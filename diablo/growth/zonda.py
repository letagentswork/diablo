"""Zonda, the monetization agent: get YouTube and Instagram (plus Facebook, Threads, the guides site) paid
by every platform payout program as early as possible, and track how far each requirement is.

- Table `monetization_programs`: one row per platform program, seeded from the official help pages
  (sources in docs/integration/zonda-huayra.md), re-checked monthly with diablo.llm.grounded (changes are
  flagged and queued as an approval, never applied silently).
- Daily: read the numbers we already store (follower_history, reels, YouTube Analytics when the token has
  yt-analytics.readonly) -> progress per requirement, the binding one and an ETA at current pace.
- A program turning eligible -> approval "Apply for <program> - steps inside". The owner applies in-app;
  Zonda never signs terms or touches payout details.
- Weekly: post concrete asks to "diablo" (and veyron for long-form) for the requirement furthest behind.
"""
from __future__ import annotations

import json
import logging
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .. import bus, db, llm
from ..config import env, settings
from ..money import ledger

log = logging.getLogger("diablo.zonda")

NAME = "Zonda"
ROLE = "Monetization: tracks every platform payout program, progress, ETA and when to apply"
IST = ZoneInfo("Asia/Kolkata")
ANALYTICS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
YT_HELP = "https://support.google.com/youtube/answer/"

# Metric keys -> (label, short label used in lines).
METRICS = {
    "yt_subs": ("YouTube subscribers", "subs"),
    "yt_uploads_90d": ("public uploads in the last 90 days", "uploads (90d)"),
    "yt_watch_hours_365d": ("qualified long-form watch hours, last 365 days", "watch hours (12mo)"),
    "yt_shorts_views_90d": ("qualified Shorts views, last 90 days", "Shorts views (90d)"),
    "ig_followers": ("Instagram followers", "IG followers"),
    "fb_followers": ("Facebook Page followers", "FB followers"),
    "custom_domain": ("guides site on its own domain (not *.github.io)", "own domain"),
}

# Seed data, checked 2026-11-30 against the official pages in `source`. A rule is {"metric","target"} or
# {"any": [rules]}. `changes` lists rule sets that replace `rules` from a date (YouTube's Feb 2027 update).
SEED: list[dict] = [
    {"platform": "youtube", "program": "YPP expanded (fan funding + Shopping)", "key": "ypp_expanded",
     "source": YT_HELP + "13429240",
     "rules": [{"metric": "yt_subs", "target": 500}, {"metric": "yt_uploads_90d", "target": 3},
               {"any": [{"metric": "yt_watch_hours_365d", "target": 3000},
                        {"metric": "yt_shorts_views_90d", "target": 3_000_000}]}],
     "also": "Live in India (listed), 2-Step Verification, no active Community Guidelines strikes, one AdSense for "
             "YouTube account. Unlocks memberships, Super Thanks/Chat/Stickers, Jewels, Shopping."},
    {"platform": "youtube", "program": "YPP full (ads + Premium revenue)", "key": "ypp_full",
     "source": YT_HELP + "72851",
     "rules": [{"metric": "yt_subs", "target": 1000},
               {"any": [{"metric": "yt_watch_hours_365d", "target": 4000},
                        {"metric": "yt_shorts_views_90d", "target": 10_000_000}]}],
     "changes": [{"from": "2027-02-01", "source": YT_HELP + "12843009",
                  "rules": [{"metric": "yt_subs", "target": 1000},
                            {"any": [{"metric": "yt_watch_hours_365d", "target": 8000},
                                     {"metric": "yt_shorts_views_90d", "target": 20_000_000}]}]}],
     "also": "From 2027-02-01 new entrants need 8,000 hours/365d or 20M Shorts views/90d; to earn from the Shorts "
             "pool each month a channel must keep 10M qualified Shorts views/90d. Shorts-feed watch time never "
             "counts toward watch hours."},
    {"platform": "youtube", "program": "YouTube Shopping affiliate", "key": "yt_shopping",
     "source": YT_HELP + "13376398",
     "rules": [{"metric": "yt_subs", "target": 500}, {"metric": "program:ypp_expanded", "target": 1}],
     "also": "Must be in YPP; not a music or Made-for-Kids channel. India is a launched market (Flipkart/Myntra)."},
    {"platform": "instagram", "program": "Gifts on Reels", "key": "ig_gifts",
     "source": "https://help.instagram.com/738469380549477",
     "rules": [{"metric": "ig_followers", "target": 500}],
     "also": "Professional account, 18+, payout account set up, India listed. Collab posts can't earn Gifts."},
    {"platform": "instagram", "program": "Creator Marketplace (brand deals)", "key": "ig_marketplace",
     "source": "https://help.instagram.com/427415519366046",
     "rules": [{"metric": "ig_followers", "target": 1000}],
     "also": "Threshold reported by Indian creator guides (Sep 2026); confirm in Professional dashboard."},
    {"platform": "instagram", "program": "Subscriptions", "key": "ig_subscriptions",
     "source": "https://help.instagram.com/478012211024479",
     "rules": [{"metric": "ig_followers", "target": 10_000}], "also": "Professional account, 18+, India listed."},
    {"platform": "instagram", "program": "Bonuses", "key": "ig_bonuses", "invite_only": True, "india": False,
     "source": "https://help.instagram.com/427415519366046", "rules": [],
     "also": "Invite-only; reported as US/Japan/South Korea only. Not available in India today."},
    {"platform": "facebook", "program": "Stars", "key": "fb_stars",
     "source": "https://www.facebook.com/business/help/267128784014981",
     "rules": [{"metric": "fb_followers", "target": 500}], "also": "500 followers kept for 30 days, 18+."},
    {"platform": "facebook", "program": "Content Monetization (reels/posts)", "key": "fb_cm", "invite_only": True,
     "source": "https://creators.facebook.com/tools/facebook-content-monetization/", "rules": [],
     "also": "Invite-only; invitations go out periodically to eligible Pages. Keep posting reels to the Page."},
    {"platform": "threads", "program": "Threads bonus", "key": "threads_bonus", "invite_only": True, "india": False,
     "source": "https://threadstomillions.com/blog/threads-monetization-requirements", "rules": [],
     "also": "Invite-only bonus wound down in 2025; no open Threads payout program in late 2026."},
    {"platform": "web", "program": "AdSense (guides site)", "key": "adsense",
     "source": "https://support.google.com/adsense/answer/9724",
     "rules": [{"metric": "custom_domain", "target": 1}],
     "also": "AdSense is not approved on *.github.io subdomains (consistent reports); needs a custom domain "
             "(a paid domain, so it breaks the $0 rule until the owner decides)."},
]

# Click-by-click application steps (the owner does these in-app).
STEPS = {
    "ypp_expanded": "1. YouTube Studio (studio.youtube.com) -> Earn in the left menu.\n2. Click 'Apply' and review "
                    "the base terms -> Start -> Accept.\n3. Turn on 2-Step Verification on the Google account if asked.\n"
                    "4. 'Set up AdSense' -> sign in with the same Google account, Indian address + PAN when asked.\n"
                    "5. Wait for review (about a month). Tell Diablo 'zonda applied ypp_expanded' or approve this item.",
    "ypp_full": "1. YouTube Studio -> Earn.\n2. If already in the expanded tier, open 'Ads' / 'Shorts feed' modules "
                "-> Start -> accept the Commerce/Watch Page/Shorts module terms.\n3. Otherwise Apply -> accept terms -> "
                "link AdSense for YouTube.\n4. Review takes about a month.",
    "yt_shopping": "1. YouTube Studio -> Earn -> Shopping.\n2. Click 'Join' on the Shopping affiliate program and "
                   "accept its terms.\n3. Tag products (Flipkart/Myntra) on Shorts with the 'Products' button in upload.",
    "ig_gifts": "1. Instagram app -> Profile -> Professional dashboard -> Monetization status (check: green).\n"
                "2. Professional dashboard -> Gifts -> Get started -> accept Gifts creator terms.\n"
                "3. Set up payouts (bank account / PAN in Payouts). 4. Gifts now show on Reels.",
    "ig_marketplace": "1. Professional dashboard -> Partnership ads / Creator marketplace -> Get started.\n"
                      "2. Fill the portfolio (niche: AI agents & tools), add rates and email for brand offers.",
    "ig_subscriptions": "1. Professional dashboard -> Subscriptions -> Get started.\n2. Pick a monthly price, perks "
                        "(subscriber-only guides/lives), set up payouts, submit.",
    "fb_stars": "1. Meta Business Suite -> Monetization (or professional dashboard on the Page) -> Stars -> Get started.\n"
                "2. Accept Stars terms, add payout account. 3. Stars appear on reels and lives.",
    "adsense": "1. Only after a custom domain is pointed at the guides site.\n2. adsense.google.com -> Get started -> "
               "add the site -> paste the AdSense code into the site head (lead adds it via guides.py) -> Request review.",
}

_ASKS = {
    "yt_shorts_views_90d": ("diablo", "monetization: more Shorts",
                            "Shorts views are the binding constraint for YPP. More Shorts per day and stronger first-2s hooks; "
                            "re-cut the best reels as fresh Shorts."),
    "yt_watch_hours_365d": ("veyron", "monetization: long video needed",
                            "Watch hours only count from long-form (Shorts feed doesn't count). One 8-15 min long video a week "
                            "that the Shorts link to would move this."),
    "yt_subs": ("diablo", "monetization: subscriber CTA",
                "Subscribers are the binding constraint. Add a spoken 'subscribe for the next build' end card and link "
                "Shorts to a related video."),
    "yt_uploads_90d": ("diablo", "monetization: upload cadence", "Need 3+ public YouTube uploads in 90 days."),
    "ig_followers": ("diablo", "monetization: IG followers", "Instagram followers gate Gifts (500) and Marketplace (1k). "
                     "Push follow CTAs and collab reels."),
}


def _cfg() -> dict:
    return (settings() or {}).get("zonda") or {}


def _today() -> date:
    return datetime.now(timezone.utc).astimezone(IST).date()


def ensure_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS monetization_programs (
            key               TEXT PRIMARY KEY,
            platform          TEXT NOT NULL,
            program           TEXT NOT NULL,
            requirements_json TEXT,            -- {"rules": [...], "changes": [...], "invite_only", "india", "also"}
            status            TEXT DEFAULT 'not_eligible',  -- not_eligible | eligible | applied | active
            progress_json     TEXT,            -- {"pct", "binding", "items": [...], "eta"}
            source_url        TEXT,
            checked_at        TEXT,            -- last official/grounded check of the requirements
            updated_at        TEXT,
            note              TEXT             -- last flagged change
        )""")
    conn.execute(
        """CREATE TABLE IF NOT EXISTS monetization_metrics (
            date TEXT PRIMARY KEY,   -- IST date
            json TEXT NOT NULL       -- {metric: value or null}
        )""")


def seed() -> int:
    """Insert seed programs that aren't in the table yet. Returns how many were added."""
    added = 0
    with db.connect() as conn:
        ensure_tables(conn)
        for p in SEED:
            req = {k: p[k] for k in ("rules", "changes", "invite_only", "india", "also") if k in p}
            cur = conn.execute(
                "INSERT OR IGNORE INTO monetization_programs (key, platform, program, requirements_json, source_url,"
                " checked_at, updated_at) VALUES (?,?,?,?,?,?,?)",
                (p["key"], p["platform"], p["program"], json.dumps(req), p["source"], "2026-11-30", db.now()))
            added += cur.rowcount
    return added


def programs() -> list[dict]:
    seed()
    with db.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT * FROM monetization_programs ORDER BY platform, key")]
    for r in rows:
        r["req"] = json.loads(r["requirements_json"] or "{}")
        r["progress"] = json.loads(r["progress_json"] or "{}")
    return rows


def active_rules(req: dict, today: date | None = None) -> list[dict]:
    """The rule set in force today (later `changes` override earlier ones)."""
    today, rules = today or _today(), req.get("rules") or []
    for ch in sorted(req.get("changes") or [], key=lambda c: c["from"]):
        if date.fromisoformat(ch["from"]) <= today:
            rules = ch["rules"]
    return rules


# ============================================================================ metrics

def _yt_analytics(start: date, end: date) -> dict[str, dict]:
    """{creatorContentType: {"views", "minutes"}} from the YouTube Analytics API, or {} if unavailable."""
    if not env("YT_REFRESH_TOKEN", required=False):
        return {}
    try:
        from ..publish import youtube

        r = youtube._call("GET", ANALYTICS_URL, params={
            "ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(),
            "metrics": "views,estimatedMinutesWatched", "dimensions": "creatorContentType"})
        data = r.json()
    except Exception as e:  # noqa: BLE001 - scope missing, quota, network: fall back to stored stats
        log.warning("YouTube Analytics unavailable: %s", e)
        return {}
    names = [h.get("name") for h in data.get("columnHeaders", [])]
    out = {}
    for row in data.get("rows") or []:
        d = dict(zip(names, row))
        out[str(d.get("creatorContentType", "UNSPECIFIED"))] = {
            "views": int(d.get("views") or 0), "minutes": float(d.get("estimatedMinutesWatched") or 0)}
    return out


def _fb_followers() -> int | None:
    if not env("META_PAGE_TOKEN", required=False):
        return None
    try:
        from .. import meta
        from .platforms import facebook

        data = meta.get(facebook.page_id(), {"fields": "followers_count"}, token=env("META_PAGE_TOKEN"))
        return int(data.get("followers_count") or 0)
    except Exception as e:  # noqa: BLE001
        log.warning("Facebook followers unavailable: %s", e)
        return None


def _site_is_custom_domain() -> int:
    url = str(((settings() or {}).get("guides") or {}).get("pages_url") or "")
    return int(bool(url) and "github.io" not in url)


def collect(today: date | None = None) -> dict:
    """Today's numbers for every metric (None = unknown) and store them in monetization_metrics."""
    today = today or _today()
    m: dict = {k: None for k in METRICS}
    since90 = (datetime.now(timezone.utc) - timedelta(days=90)).isoformat()
    with db.connect() as conn:
        ensure_tables(conn)
        try:
            from ..agents import goal

            goal.ensure_tables(conn)
            last = conn.execute("SELECT instagram, youtube FROM follower_history ORDER BY date DESC LIMIT 1").fetchone()
            if last:
                m["ig_followers"], m["yt_subs"] = last["instagram"], last["youtube"]
        except Exception as e:  # noqa: BLE001
            log.warning("follower_history unreadable: %s", e)
        reels = conn.execute("SELECT insights_json, posted_at FROM reels WHERE yt_video_id IS NOT NULL"
                             " AND posted_at >= ?", (since90,)).fetchall()
    m["yt_uploads_90d"] = len(reels)
    yt = _yt_analytics(today - timedelta(days=90), today)
    if yt:
        m["yt_shorts_views_90d"] = yt.get("SHORTS", {}).get("views", 0)
        year = _yt_analytics(today - timedelta(days=365), today)
        m["yt_watch_hours_365d"] = round(sum(v["minutes"] for k, v in year.items() if k != "SHORTS") / 60, 1)
        m["source_yt"] = "analytics"
    else:  # fallback: lifetime views of Shorts posted in the last 90 days (an upper bound of the window)
        views = 0
        for r in reels:
            try:
                views += int(((json.loads(r["insights_json"] or "{}").get("youtube") or {}).get("views")) or 0)
            except (TypeError, ValueError):
                continue
        m["yt_shorts_views_90d"] = views
        m["source_yt"] = "stored"
    m["fb_followers"] = _fb_followers()
    m["custom_domain"] = _site_is_custom_domain()
    with db.connect() as conn:
        conn.execute("INSERT INTO monetization_metrics (date, json) VALUES (?,?) ON CONFLICT(date) DO UPDATE SET"
                     " json=excluded.json", (today.isoformat(), json.dumps(m)))
    return m


def _history() -> list[tuple[date, dict]]:
    with db.connect() as conn:
        ensure_tables(conn)
        return [(date.fromisoformat(r["date"]), json.loads(r["json"]))
                for r in conn.execute("SELECT * FROM monetization_metrics ORDER BY date")]


def rate_per_day(metric: str, hist: list[tuple[date, dict]] | None = None) -> float | None:
    """Growth per day over the last ~14 days of snapshots (None until two points a day+ apart)."""
    pts = [(d, v[metric]) for d, v in (hist if hist is not None else _history()) if v.get(metric) is not None]
    if len(pts) < 2:
        return None
    last_d, last_v = pts[-1]
    older = [p for p in pts if p[0] <= last_d - timedelta(days=14)]
    base_d, base_v = older[-1] if older else pts[0]
    days = (last_d - base_d).days
    return (last_v - base_v) / days if days > 0 else None


# ============================================================================ progress

def _status_of(key: str) -> str | None:
    with db.connect() as conn:
        ensure_tables(conn)
        r = conn.execute("SELECT status FROM monetization_programs WHERE key=?", (key,)).fetchone()
    return r["status"] if r else None


def _value(metric: str, m: dict):
    if metric.startswith("program:"):
        return int(_status_of(metric.split(":", 1)[1]) in ("applied", "active"))
    return m.get(metric)


def evaluate(req: dict, m: dict, today: date | None = None, hist: list | None = None) -> dict:
    """{"pct", "eligible", "binding", "items": [{metric,value,target,pct,eta}], "eta"} for one program."""
    rules = active_rules(req, today)
    if req.get("invite_only") or req.get("india") is False:
        return {"pct": 0, "eligible": False, "binding": "not in India" if req.get("india") is False else "invite only",
                "items": [], "eta": None}
    today = today or _today()
    items, groups = [], []
    for rule in rules:
        opts = rule.get("any") or [rule]
        best = None
        for o in opts:
            v = _value(o["metric"], m)
            pct = min(1.0, (v or 0) / o["target"]) if o["target"] else 1.0
            rate = rate_per_day(o["metric"], hist) if not o["metric"].startswith("program:") else None
            eta = None
            if pct < 1 and rate and rate > 0:
                eta = (today + timedelta(days=int((o["target"] - (v or 0)) / rate) + 1)).isoformat()
            it = {"metric": o["metric"], "value": v, "target": o["target"], "pct": round(pct, 4), "eta": eta}
            items.append(it)
            if best is None or it["pct"] > best["pct"]:
                best = it
        groups.append(best)
    if not groups:
        return {"pct": 0, "eligible": False, "binding": None, "items": [], "eta": None}
    binding = min(groups, key=lambda g: g["pct"])
    eligible = all(g["pct"] >= 1 for g in groups)
    etas = [g["eta"] for g in groups if g["pct"] < 1]
    eta = None if not etas or None in etas else max(etas)
    return {"pct": round(binding["pct"], 4), "eligible": eligible, "binding": binding["metric"], "items": items,
            "eta": eta}


def _num(n) -> str:
    if n is None:
        return "?"
    n = float(n)
    for div, suf in ((1e6, "M"), (1e3, "k")):
        if abs(n) >= div:
            s = f"{n / div:.1f}".rstrip("0").rstrip(".")
            return f"{s}{suf}"
    return f"{n:,.0f}"


def _target(n) -> str:
    return f"{n:,.0f}" if n < 1_000_000 else _num(n)


def progress_line(p: dict) -> str:
    """e.g. 'YPP full: 5/1,000 subs · 12k/10M Shorts views (90d) · ETA ~Apr 2027 at current pace'."""
    pr = p["progress"]
    name = p["program"].replace(" (ads + Premium revenue)", "").replace(" (fan funding + Shopping)", "")
    if not pr.get("items"):
        return f"{name}: {pr.get('binding') or 'no data yet'}"
    shown = [i for i in pr["items"] if not i["metric"].startswith("program:")]
    parts = [f"{_num(i['value'])}/{_target(i['target'])} {METRICS[i['metric']][1]}" for i in shown]
    if pr.get("eligible"):
        tail = "eligible ✅"
    elif pr.get("eta"):
        tail = f"ETA ~{date.fromisoformat(pr['eta']).strftime('%b %Y')} at current pace"
    else:
        tail = "ETA: measuring pace"
    return f"{name}: {' · '.join(parts)} · {tail}"


def update_progress(m: dict | None = None, today: date | None = None) -> list[str]:
    """Recompute progress for every program; queue an 'Apply' approval when one turns eligible."""
    m = m if m is not None else collect(today)
    hist, lines = _history(), []
    for p in programs():
        pr = evaluate(p["req"], m, today, hist)
        status = p["status"]
        if pr["eligible"] and status == "not_eligible":
            status = "eligible"
            steps = STEPS.get(p["key"], "Open the platform's monetization page and follow the steps.")
            ledger.queue_approval(NAME.lower(), "zonda.mark_applied", f"Apply for {p['program']} — steps inside",
                                  f"{p['program']} ({p['platform']}) is now eligible.\n\n{steps}\n\nRequirements: "
                                  f"{p['source_url']}\nApprove = 'I have applied'. Zonda never signs anything.",
                                  {"key": p["key"]})
            lines.append(f"Zonda: {p['program']} is eligible — apply steps queued")
        elif not pr["eligible"] and status == "eligible":
            status = "not_eligible"  # dropped below before applying
        with db.connect() as conn:
            conn.execute("UPDATE monetization_programs SET progress_json=?, status=?, updated_at=? WHERE key=?",
                         (json.dumps(pr), status, db.now(), p["key"]))
    return lines


@ledger.register_action("zonda.mark_applied")
def mark_applied(payload: dict) -> None:
    """Owner approved = they applied in the app. Status moves to 'applied'."""
    set_status(payload["key"], "applied")


def set_status(key: str, status: str) -> None:
    assert status in ("not_eligible", "eligible", "applied", "active"), status
    with db.connect() as conn:
        ensure_tables(conn)
        conn.execute("UPDATE monetization_programs SET status=?, updated_at=? WHERE key=?", (status, db.now(), key))


# ============================================================================ monthly re-check

RECHECK_PROMPT = """Check the CURRENT official requirements for "{program}" on {platform} for a creator living in India,
today ({today}). Use the official help center ({source}). Reply with JSON only:
{{"available_in_india": true|false, "invite_only": true|false,
  "thresholds": {{"<one of: {metrics}>": <number>}}, "summary": "<one line>", "source_url": "<official url>"}}
Only include thresholds you actually found. Thresholds for watch hours are hours, Shorts views are a count."""


def recheck(today: date | None = None) -> list[str]:
    """Monthly: ask grounded search for each program's requirements; flag differences as an approval."""
    today, lines = today or _today(), []
    for p in programs():
        if p["platform"] == "web":
            continue
        try:
            got = llm.extract_json(llm.grounded(RECHECK_PROMPT.format(
                program=p["program"], platform=p["platform"], today=today, source=p["source_url"],
                metrics=", ".join(k for k in METRICS if k != "custom_domain"))))
        except Exception as e:  # noqa: BLE001 - free tier hiccup: try again later
            log.warning("Recheck %s failed: %s", p["key"], e)
            break  # Gemini is busy: stop here instead of waiting on every program
        rules = active_rules(p["req"], today)
        flat = {o["metric"]: o["target"] for r in rules for o in (r.get("any") or [r])}
        diffs = {k: v for k, v in (got.get("thresholds") or {}).items()
                 if k in flat and isinstance(v, (int, float)) and float(v) != float(flat[k])}
        if p["req"].get("india", True) and got.get("available_in_india") is False:
            diffs["available_in_india"] = False
        with db.connect() as conn:
            conn.execute("UPDATE monetization_programs SET checked_at=?, note=? WHERE key=?",
                         (today.isoformat(), json.dumps(diffs) if diffs else None, p["key"]))
        if diffs:
            ledger.queue_approval(NAME.lower(), "zonda.accept_change", f"{p['program']}: requirements changed?",
                                  f"Grounded search says: {got.get('summary', '')}\nChanges: {diffs}\n"
                                  f"Source: {got.get('source_url') or p['source_url']}\nApprove to update the tracker.",
                                  {"key": p["key"], "diffs": diffs, "source_url": got.get("source_url")})
            lines.append(f"Zonda: requirement change flagged for {p['program']}")
    return lines


@ledger.register_action("zonda.accept_change")
def accept_change(payload: dict) -> None:
    """Apply flagged threshold changes to the program's current rule set."""
    with db.connect() as conn:
        ensure_tables(conn)
        row = conn.execute("SELECT requirements_json FROM monetization_programs WHERE key=?", (payload["key"],)).fetchone()
        req = json.loads(row["requirements_json"])
        rules = active_rules(req)
        for r in rules:
            for o in r.get("any") or [r]:
                if o["metric"] in payload["diffs"]:
                    o["target"] = payload["diffs"][o["metric"]]
        if payload["diffs"].get("available_in_india") is False:
            req["india"] = False
        conn.execute("UPDATE monetization_programs SET requirements_json=?, source_url=COALESCE(?, source_url),"
                     " note=NULL, updated_at=? WHERE key=?",
                     (json.dumps(req), payload.get("source_url"), db.now(), payload["key"]))


# ============================================================================ weekly strategy

def furthest_behind() -> dict | None:
    """The binding requirement of the YouTube YPP tier we are closest to joining."""
    yt = [p for p in programs() if p["key"] in ("ypp_expanded", "ypp_full") and p["status"] == "not_eligible"]
    yt = [p for p in yt if p["progress"].get("binding") in METRICS]
    if not yt:
        return None
    p = next((x for x in yt if x["key"] == "ypp_expanded"), yt[0])
    it = next(i for i in p["progress"]["items"] if i["metric"] == p["progress"]["binding"])
    return {"program": p["program"], **it}


def strategy() -> list[str]:
    """Post concrete asks for the furthest-behind requirement to Diablo (and veyron for long-form)."""
    fb = furthest_behind()
    if not fb:
        return []
    metric = fb["metric"]
    targets = [_ASKS.get(metric, ("diablo", "monetization: focus", f"Push {METRICS[metric][0]}"))]
    if metric == "yt_shorts_views_90d":  # watch hours is the other road to the same tier
        targets.append(_ASKS["yt_watch_hours_365d"])
    for to, subject, body in targets:
        bus.post(NAME.lower(), to, subject, f"{body}\nNow: {_num(fb['value'])}/{_target(fb['target'])} "
                 f"{METRICS[metric][1]} for {fb['program']}.", {"metric": metric, **fb})
    return [f"Zonda: asked {', '.join(t[0] for t in targets)} to push {METRICS[metric][1]}"]


# ============================================================================ agent contract

def _once(key: str, value: str) -> bool:
    with db.connect() as conn:
        ensure_tables(conn)
        if db.kv_get(conn, key) == value:
            return False
        db.kv_set(conn, key, value)
        return True


def tick() -> list[str]:
    """Daily progress, weekly asks (Monday IST), monthly requirement re-check. Cheap otherwise."""
    lines: list[str] = []
    today = _today()
    seed()
    if _once("zonda_daily", today.isoformat()):
        m = collect(today)
        lines += update_progress(m, today)
        if m.get("yt_subs") is None:
            lines.append("Zonda: waiting for YouTube subscriber data (YT_REFRESH_TOKEN, see checklist)")
    if today.weekday() == int(_cfg().get("strategy_weekday", 0)) and _once("zonda_weekly", "%d-W%02d" % today.isocalendar()[:2]):
        lines += strategy()
    if _cfg().get("recheck_monthly", True) and _once("zonda_monthly", today.strftime("%Y-%m")):
        lines += recheck(today)
    return lines


def _main() -> dict | None:
    p = {q["key"]: q for q in programs()}.get("ypp_full")
    return None if not p or p["status"] in ("active", "applied") else p


def morning() -> str:
    """e.g. 'Zonda: YouTube monetization 1% · next: 1,000 subs'."""
    p = _main()
    if not p:
        return "Zonda: YouTube monetization active ✅"
    pr = p["progress"]
    if not pr.get("items"):
        return "Zonda: YouTube monetization — measuring (first daily check pending)"
    nxt = next((i for i in pr["items"] if i["metric"] == pr.get("binding")), None)
    tail = f" · next: {_target(nxt['target'])} {METRICS[nxt['metric']][1]}" if nxt else ""
    elig = [q["program"] for q in programs() if q["status"] == "eligible"]
    extra = f" · eligible now: {', '.join(elig)}" if elig else ""
    return f"Zonda: YouTube monetization {pr['pct'] * 100:.0f}%{tail}{extra}"


def sheet_tab() -> tuple[str, list[str], list[list]]:
    rows = []
    for p in programs():
        pr = p["progress"]
        rows.append([p["platform"], p["program"], p["status"], f"{(pr.get('pct') or 0) * 100:.0f}%",
                     progress_line(p), pr.get("eta") or "", p["source_url"], p["checked_at"] or "", p["note"] or ""])
    return ("Monetization", ["Platform", "Program", "Status", "Progress", "Detail", "ETA", "Source", "Checked",
                             "Flagged change"], rows)


def on_message(msg: dict) -> dict | None:
    """'monetization' / 'status' / 'ypp' requests get the progress lines; 'applied <key>' marks a program applied."""
    subj = (msg.get("subject") or "").lower()
    if msg.get("kind") in ("reply", "fyi"):
        return None
    if subj.startswith("applied") or (msg.get("payload") or {}).get("applied"):
        key = (msg.get("payload") or {}).get("applied") or subj.split()[-1]
        set_status(key, "applied")
        return {"text": f"Marked {key} as applied"}
    if any(w in subj for w in ("monetiz", "ypp", "status", "payout")):
        ps = programs()
        return {"text": "\n".join(progress_line(p) for p in ps if p["platform"] in ("youtube", "instagram")),
                "programs": [{"key": p["key"], "status": p["status"], "pct": p["progress"].get("pct"),
                              "binding": p["progress"].get("binding"), "eta": p["progress"].get("eta")} for p in ps]}
    return None


def health() -> list[dict]:
    out = []

    def add(check, ok, detail, fix):
        out.append({"check": check, "status": "green" if ok else "amber", "detail": detail, "fix": "" if ok else fix})

    hist = _history()
    last = hist[-1][1] if hist else {}
    add("Zonda: YouTube data", bool(env("YT_REFRESH_TOKEN", required=False)), "YouTube token for subs/analytics",
        "Run youtube_auth once and set YT_CLIENT_ID / YT_CLIENT_SECRET / YT_REFRESH_TOKEN")
    add("Zonda: YouTube Analytics", last.get("source_yt") == "analytics", f"source: {last.get('source_yt', 'none')}",
        "Token needs the yt-analytics.readonly scope: re-run youtube_auth and update YT_REFRESH_TOKEN")
    fresh = bool(hist) and (_today() - hist[-1][0]).days <= 2
    add("Zonda: daily progress", fresh, f"last snapshot {hist[-1][0] if hist else 'never'}", "Check the run log")
    stale = [p["program"] for p in programs() if not p["checked_at"]
             or (_today() - date.fromisoformat(p["checked_at"][:10])).days > 45]
    add("Zonda: requirements checked", not stale, f"{len(stale)} stale", "Monthly recheck failing: check Gemini quota")
    flagged = [p["program"] for p in programs() if p["note"]]
    add("Zonda: requirement changes", not flagged, ", ".join(flagged) or "none", "Review the queued approval")
    return out
