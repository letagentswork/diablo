"""Carrera's affiliate desk: the owner fills in one affiliate form a day and Carrera handles the rest.

- daily_form(): at most one Telegram message a day (after 09:00 IST): the next program to join, its link, and
  the answers to paste (tap-to-copy). Buttons: ✅ Submitted · ⏭ Later (back of the line for 3 days) · 🚫 Not for us.
  If yesterday's form wasn't answered, the same program comes back instead of a new one.
- check_inbox(): reads the owner's Gmail (gmail.readonly, from the second Google login) for affiliate emails.
  Approved -> joined. Rejected -> rejected. A referral link in the email -> one approval tap before it goes into
  guides. A payout email with the amount in its subject/preview -> recorded as commission revenue (once per email).
  Commission/referral notices are only mentioned, never counted, so nothing is counted twice.
- discover(): when fewer than 2 programs are left to join, one grounded search a week finds new ones; each URL is
  checked to load before it is added.
Agents never move money: this only reads emails and keeps the books.
"""
from __future__ import annotations

import logging
import re
from datetime import datetime, timedelta
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

import requests

from .. import db, fmt, llm
from ..config import settings
from . import carrera, ledger

log = logging.getLogger("diablo.affdesk")

IST = ZoneInfo("Asia/Kolkata")
FORM_HOUR = 9
RANK = {"not_joined": 0, "not_interested": 0, "applied": 1, "rejected": 1, "joined": 2}
INSTAGRAM = "https://www.instagram.com/letagentswork/"
YOUTUBE = "https://www.youtube.com/@LetAgentsWork"
NETWORKS = {"partnerstack": "PartnerStack", "impact.com": "Impact", "rewardful": "Rewardful", "tolt": "Tolt",
            "firstpromoter": "FirstPromoter", "lemon squeezy": "Lemon Squeezy", "dub.co": "Dub"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS aff_mail (
    id    TEXT PRIMARY KEY,   -- Gmail message id, so each email is handled once
    tool  TEXT,
    kind  TEXT,               -- approved | rejected | payout | commission | other
    note  TEXT,
    at    TEXT
);
"""

PAYOUT = re.compile(r"(?i)(payout|payment (has been |was )?(sent|processed|issued|initiated)|you('ve| have) been paid|"
                    r"paid out|you('ve| have) got money|sent you \S+)")
REJECTED = re.compile(r"(?i)(not (been )?(approved|accepted)|unfortunately|declined|rejected|unable to (accept|approve)|"
                      r"not a (good )?fit|did not (meet|qualify))")
COMMISSION = re.compile(r"(?i)(new (commission|referral|conversion|sale|signup)|you earned|commission (earned|approved|"
                        r"pending)|earned a commission|referred .{0,30}(signed up|subscribed))")
APPROVED = re.compile(r"(?i)(approved|accepted|welcome to (the )?.{0,40}(affiliate|partner|creator|ambassador)|"
                      r"you'?re (in|approved)|congratulations|application .{0,20}(approved|accepted)|"
                      r"account (is )?(now )?active)")
AMOUNT = re.compile(r"(?:(US\$|\$|€|£|₹|USD|EUR|GBP|INR)\s?(\d[\d,]*(?:\.\d{1,2})?))|"
                    r"(?:(\d[\d,]*(?:\.\d{1,2})?)\s?(USD|EUR|GBP|INR)\b)")
CUR = {"$": "USD", "US$": "USD", "€": "EUR", "£": "GBP", "₹": "INR"}
URL = re.compile(r"https?://[^\s\"'<>)\]]+")
REF_KEYS = {"via", "ref", "fpr", "aff", "affiliate", "referral", "ref_id", "refid", "partner", "gr_pk", "pscd",
            "lmref", "sscid", "a_aid", "aff_id", "tap_a", "deal"}
NOT_LINK = re.compile(r"(?i)unsubscribe|/log-?in|/sign-?in|/dashboard|/settings|/preferences|/terms|/privacy|"
                      r"mailto:|\.(png|gif|jpe?g|svg)(\?|$)|list-manage|facebook\.com|twitter\.com|x\.com/|"
                      r"linkedin\.com|instagram\.com|youtube\.com|help\.|support\.|/password")


def _now() -> datetime:
    return datetime.now(IST)


def _cfg() -> dict:
    return settings().get("carrera") or {}


def ensure(conn) -> None:
    carrera.ensure_tables(conn)
    conn.executescript(SCHEMA)


def _names(r) -> list[str]:
    return [r["tool"], *[a for a in (r["aliases"] or "").split("|") if a]]


def _set_status(conn, tool: str, status: str, note: str | None = None) -> None:
    conn.execute("UPDATE affiliates SET signup_status=?, updated_at=?, notes=COALESCE(?, notes) WHERE tool=?",
                 (status, db.now(), note, tool))


# ---------------------------------------------------------------- owner's reported statuses

def apply_owner_statuses() -> int:
    """settings carrera.affiliate_status {tool: joined|applied|...}: only ever moves a program forward."""
    changed = 0
    want = _cfg().get("affiliate_status") or {}
    with db.connect() as conn:
        ensure(conn)
        for tool, status in want.items():
            r = carrera._find_tool(conn, tool)
            status = str(status).lower()
            if r is None or status not in RANK:
                continue
            if RANK[status] > RANK.get(r["signup_status"], 0) or (status == "not_interested" and
                                                                     r["signup_status"] == "not_joined"):
                _set_status(conn, r["tool"], status)
                changed += 1
    return changed


# ---------------------------------------------------------------- one form a day

def _queue(conn) -> list[dict]:
    ensure(conn)
    today = _now().date().isoformat()
    rows = conn.execute("SELECT * FROM affiliates WHERE signup_status='not_joined' "
                        "AND program_state IN ('open','apply') ORDER BY rowid").fetchall()
    return [dict(r) for r in rows if (db.kv_get(conn, f"carrera.snooze.{r['tool'].lower()}") or "") <= today]


def queue() -> list[dict]:
    """Programs still to join, in order, without the ones put back for later."""
    with db.connect() as conn:
        return _queue(conn)


def _audience_line() -> str:
    bits = []
    try:
        f = carrera._followers()
        if f:
            bits.append(f"{f:,} Instagram followers")
    except Exception:  # noqa: BLE001
        pass
    try:
        aud = carrera._audience()
        if aud.get("newsletter"):
            bits.append(f"{aud['newsletter']:,} newsletter readers")
        if aud.get("telegram") or aud.get("discord"):
            bits.append(f"{(aud.get('telegram') or 0) + (aud.get('discord') or 0):,} community members")
    except Exception:  # noqa: BLE001
        pass
    return ", ".join(bits) or "A new, fast-growing AI automation page (Instagram Reels + YouTube Shorts)"


def answers(tool: str) -> list[tuple[str, str]]:
    """Form answers to paste. Facts only: no invented numbers."""
    site = (settings().get("guides") or {}).get("pages_url") or "https://letagentswork.github.io/guides/"
    return [
        ("Website / main channel", INSTAGRAM),
        ("Other channels", f"{YOUTUBE} , {site}"),
        ("Audience size", _audience_line()),
        ("Audience", "Founders, freelancers and small business owners who want to automate work with AI agents "
                     "and no-code tools (India, US, UK)."),
        ("How will you promote", f"Short tutorial reels and YouTube Shorts that build a real workflow with {tool}, "
                                 f"a free step-by-step guide page for each reel, and our newsletter and Telegram "
                                 f"community. The link sits in the guide and the newsletter, always labelled as an "
                                 f"affiliate link."),
        ("Paid ads on your brand name?", "No. Organic content only, no brand-name bidding, no coupon sites."),
    ]


def form_message(r: dict, left: int) -> fmt.Html:
    found = "found by Carrera" in (r.get("notes") or "")
    parts = [fmt.h(f"Today's affiliate form: {r['tool']}", "📝"),
             fmt.esc(f"About 3 minutes. {left} program{'s' if left != 1 else ''} left to join."),
             fmt.kv("Pays", r.get("commission") or "see the page"),
             fmt.link("Open the form", r.get("program_url") or ""),
             fmt.esc("")]
    if found:
        parts.insert(2, fmt.i("New find: check the terms on the page first."))
    parts.append(fmt.b("Answers to paste (tap to copy):"))
    for label, value in answers(r["tool"]):
        parts.append(fmt.esc(f"{label}:"))
        parts.append(fmt.code(value))
    parts.append(fmt.esc("\nUse your usual name and email. Tap ✅ when it's sent; I'll watch your inbox for the reply."))
    return fmt.join(parts)


def _buttons(tool: str) -> list[list[tuple[str, str]]]:
    t = tool[:40]
    return [[("✅ Submitted", f"af:done:{t}"), ("⏭ Later", f"af:later:{t}")], [("🚫 Not for us", f"af:no:{t}")]]


def daily_form(now: datetime | None = None) -> str | None:
    """Send today's one form (after 09:00 IST). Returns a log line or None."""
    from .. import telegram

    now = now or _now()
    if now.hour < FORM_HOUR or _cfg().get("daily_form", True) is False:
        return None
    today = now.date().isoformat()
    with db.connect() as conn:
        ensure(conn)
        if db.kv_get(conn, "carrera.form_day") == today:
            return None
        db.kv_set(conn, "carrera.form_day", today)
        q = _queue(conn)
        last = db.kv_get(conn, "carrera.form_tool") or ""
        pick = next((r for r in q if r["tool"] == last), None) or (q[0] if q else None)
        if pick is None:
            return None
        db.kv_set(conn, "carrera.form_tool", pick["tool"])
    telegram.send(form_message(pick, len(q)), buttons=_buttons(pick["tool"]))
    return f"Carrera: today's affiliate form sent ({pick['tool']})"


def handle_tap(arg: str) -> str:
    """af:done:<tool> | af:later:<tool> | af:no:<tool>"""
    what, _, tool = (arg or "").partition(":")
    with db.connect() as conn:
        ensure(conn)
        r = carrera._find_tool(conn, tool)
        if r is None:
            return f"I can't find {tool} in the list."
        name = r["tool"]
        if (db.kv_get(conn, "carrera.form_tool") or "") == name:
            db.kv_set(conn, "carrera.form_tool", "")
        if what == "done":
            _set_status(conn, name, "applied")
            db.kv_set(conn, f"carrera.applied_on.{name.lower()}", _now().date().isoformat())
            return f"✅ {name}: marked as applied. I'll watch your inbox for their reply and tell you."
        if what == "later":
            until = (_now().date() + timedelta(days=3)).isoformat()
            db.kv_set(conn, f"carrera.snooze.{name.lower()}", until)
            return f"⏭ {name}: back of the line. Tomorrow you get a different one."
        if what == "no":
            _set_status(conn, name, "not_interested")
            return f"🚫 {name}: removed from your list."
    return "Unknown button."


# ---------------------------------------------------------------- inbox watch

def _match_tool(conn, text: str):
    rows = conn.execute("SELECT * FROM affiliates WHERE signup_status IN ('applied','joined','rejected')").fetchall()
    for r in rows:
        if carrera._mentions(text, _names(r)):
            return r
    for r in conn.execute("SELECT * FROM affiliates"):  # an email from a program we never marked
        if carrera._mentions(text, _names(r)):
            return r
    return None


def classify(subject: str, snippet: str) -> str:
    head = f"{subject}\n{snippet}"
    if PAYOUT.search(head):
        return "payout"
    if REJECTED.search(head):
        return "rejected"
    if COMMISSION.search(head):
        return "commission"
    if APPROVED.search(head):
        return "approved"
    return "other"


def amount(text: str) -> tuple[float, str] | None:
    m = AMOUNT.search(text or "")
    if not m:
        return None
    if m.group(2):
        cur, val = CUR.get(m.group(1), m.group(1).upper()), m.group(2)
    else:
        val, cur = m.group(3), m.group(4).upper()
    try:
        v = float(val.replace(",", ""))
    except ValueError:
        return None
    return (v, cur) if v > 0 else None


def find_link(text: str, names: list[str]) -> str | None:
    """A referral link in an email: has a referral parameter, or is the tool's own short 'try./get./go.' address."""
    keys = {re.sub(r"[^a-z0-9]", "", n.lower().split(".")[0]) for n in names if n}
    best = None
    for raw in URL.findall(text or ""):
        u = raw.rstrip(".,;:!)")
        if NOT_LINK.search(u):
            continue
        p = urlparse(u)
        host = p.netloc.lower()
        q = {k.lower() for k in parse_qs(p.query)}
        own = any(k and k in host.replace("-", "") for k in keys)
        if q & REF_KEYS and (own or "partnerstack" not in host):
            return u
        if own and host.split(".")[0] in ("try", "get", "go", "join", "start") and len(p.path) > 2:
            best = best or u
    return best


def check_inbox(days: int = 4) -> list[str]:
    """Read new affiliate emails. Returns owner-facing lines (also sent to Telegram when there's news)."""
    from . import gmail

    with db.connect() as conn:
        ensure(conn)
        tracked = [r["tool"] for r in conn.execute(
            "SELECT tool FROM affiliates WHERE signup_status IN ('applied','joined')")]
    words = ['affiliate', '"partner program"', 'partnerstack', 'referral', 'commission', 'payout',
             '"creator program"', '"ambassador program"']
    words += [f'"{t}"' for t in tracked if t.lower() not in carrera.AMBIGUOUS] + ['"make.com"']
    query = f"newer_than:{days}d -in:sent -in:chats ({' OR '.join(words)})"
    ids = gmail.search(query, limit=30)
    news: list[str] = []
    for mid in ids:
        with db.connect() as conn:
            ensure(conn)
            if conn.execute("SELECT 1 FROM aff_mail WHERE id=?", (mid,)).fetchone():
                continue
        m = gmail.read(mid)
        head = f"{m['from']}\n{m['subject']}\n{m['snippet']}"
        with db.connect() as conn:
            ensure(conn)
            r = _match_tool(conn, head)
            kind = classify(m["subject"], m["snippet"])
            tool = r["tool"] if r is not None else None
            if tool is None:
                net = next((v for k, v in NETWORKS.items() if k in head.lower()), None)
                tool = net if (net and kind == "payout") else None
            conn.execute("INSERT OR IGNORE INTO aff_mail (id, tool, kind, note, at) VALUES (?,?,?,?,?)",
                         (mid, tool, kind, m["subject"][:200], db.now()))
            if tool is None:
                continue
            subj = m["subject"][:90]
            if kind == "approved" and r is not None and r["signup_status"] != "joined":
                _set_status(conn, tool, "joined")
                news.append(f"🎉 {tool} approved you (email: “{subj}”).")
            elif kind == "rejected" and r is not None and r["signup_status"] != "joined":
                _set_status(conn, tool, "rejected")
                news.append(f"❌ {tool} said no this time (email: “{subj}”). Nothing to do.")
            elif kind == "commission":
                news.append(f"📈 {tool}: new referral or commission (“{subj}”). I'll count it when it's paid out.")
        if kind == "payout":
            amt = amount(f"{m['subject']}\n{m['snippet']}")
            if amt:
                new = ledger.record_revenue(carrera.AGENT, f"affiliate:{tool.lower()}", "commission", amt[0], amt[1],
                                            ref=f"gmail-{mid}", note=f"payout email: {subj}")
                if new:
                    news.append(f"💸 Recorded {amt[0]:g} {amt[1]} payout from {tool}.")
            else:
                news.append(f"💸 {tool} sent a payout email (“{subj}”) but I couldn't read the amount. "
                            f"Send /earn {tool.split()[0].lower()} <amount> <currency> if you want it counted.")
        if r is not None and kind in ("approved", "other", "commission"):
            news += _propose_link(r, m)
    return news


def _propose_link(r, m: dict) -> list[str]:
    tool = r["tool"]
    with db.connect() as conn:
        ensure(conn)
        cur = conn.execute("SELECT link, signup_status FROM affiliates WHERE tool=?", (tool,)).fetchone()
        if cur is None or cur["link"] or cur["signup_status"] != "joined":
            return []
        link = find_link(m["text"], _names(r))
        if not link or db.kv_get(conn, f"carrera.linkprop.{tool.lower()}") == link:
            return []
        db.kv_set(conn, f"carrera.linkprop.{tool.lower()}", link)
    ledger.queue_approval(carrera.AGENT, "carrera.use_link", f"Use this {tool} affiliate link in guides?",
                          detail=f"Found in the email “{m['subject'][:100]}”: {link}",
                          payload={"tool": tool, "link": link})
    return [f"🔗 Found your {tool} link in your inbox; it's in the approvals for one tap."]


@ledger.register_action("carrera.use_link")
def _act_use_link(payload: dict) -> None:
    carrera.set_affiliate(payload["tool"], payload["link"])
    try:
        carrera.publish_go_pages()
    except Exception as e:  # noqa: BLE001 - the link is saved either way
        log.warning("go pages failed: %s", e)


def missing_links() -> list[str]:
    with db.connect() as conn:
        ensure(conn)
        return [r["tool"] for r in conn.execute(
            "SELECT tool FROM affiliates WHERE signup_status='joined' AND (link IS NULL OR link='')")]


# ---------------------------------------------------------------- finding new programs

def _url_ok(url: str, tool: str) -> bool:
    try:
        p = urlparse(url)
        key = re.sub(r"[^a-z0-9]", "", tool.lower())
        host = p.netloc.lower().replace("-", "")
        if p.scheme != "https" or not (key[:5] in host or any(n.split(".")[0] in host for n in NETWORKS)):
            return False
        r = requests.get(url, timeout=20, allow_redirects=True, headers={"User-Agent": "Mozilla/5.0"})
        return r.status_code < 400
    except requests.RequestException:
        return False


def discover(max_new: int = 4) -> int:
    """One grounded search for affiliate programs we don't have yet. Each URL must load. Returns rows added."""
    with db.connect() as conn:
        ensure(conn)
        have = [r["tool"] for r in conn.execute("SELECT tool FROM affiliates")]
    prompt = ("Find AI and no-code tools popular with automation creators that run an affiliate or partner program "
              "a small creator can join for free today. Skip these: " + ", ".join(have) + ". Return JSON only: "
              '[{"tool": "...", "program_url": "official affiliate page (https)", "commission": "short terms"}] '
              f"with at most {max_new + 2} items. Use only official pages you found; no guesses.")
    try:
        items = llm.extract_json(llm.grounded(prompt)) or []
    except Exception as e:  # noqa: BLE001
        log.warning("affiliate discovery failed: %s", e)
        return 0
    added = 0
    for it in items if isinstance(items, list) else []:
        tool, url = str(it.get("tool") or "").strip()[:40], str(it.get("program_url") or "").strip()
        if not tool or not url or tool.lower() in {h.lower() for h in have} or not _url_ok(url, tool):
            continue
        with db.connect() as conn:
            ensure(conn)
            conn.execute("INSERT OR IGNORE INTO affiliates (tool, aliases, program_url, program_state, commission, "
                         "notes, updated_at) VALUES (?,?,?,?,?,?,?)",
                         (tool, "", url, "open", str(it.get("commission") or "")[:120],
                          f"found by Carrera {_now().date().isoformat()}; check the terms", db.now()))
        have.append(tool)
        added += 1
        if added >= max_new:
            break
    return added


# ---------------------------------------------------------------- called from carrera.tick()

def tick() -> list[str]:
    lines: list[str] = []
    try:
        n = apply_owner_statuses()
        if n:
            lines.append(f"Carrera: {n} affiliate status(es) updated from settings")
    except Exception as e:  # noqa: BLE001
        log.warning("owner statuses failed: %s", e)
    today = _now().date().isoformat()
    with db.connect() as conn:
        ensure(conn)
        inbox_due = db.kv_get(conn, "carrera.inbox_day") != today or _now().hour in (13, 14, 19, 20)
        if inbox_due:
            db.kv_set(conn, "carrera.inbox_day", today)
        week = "%d-W%02d" % _now().date().isocalendar()[:2]
        discover_due = db.kv_get(conn, "carrera.discover_week") != week
    if inbox_due and _gmail_ready():
        try:
            news = check_inbox()
            with db.connect() as conn:
                db.kv_set(conn, "carrera.inbox_error", "")  # a good read clears an old error
            if news:
                from .. import telegram

                telegram.send(fmt.join([fmt.h("Affiliate news", "🤝"), *[fmt.esc(n) for n in news]]))
                lines += [f"Carrera: {n}" for n in news]
        except Exception as e:  # noqa: BLE001 - e.g. the Drive/Gmail login isn't done yet
            log.warning("affiliate inbox check failed: %s", e)
            with db.connect() as conn:
                db.kv_set(conn, "carrera.inbox_error", f"{type(e).__name__}: {str(e)[:160]}")
    if discover_due and len(queue()) < 2:
        with db.connect() as conn:
            db.kv_set(conn, "carrera.discover_week", week)
        n = discover()
        if n:
            lines.append(f"Carrera: found {n} new affiliate program(s) for your daily form")
    try:
        sent = daily_form()
        if sent:
            lines.append(sent)
    except Exception as e:  # noqa: BLE001
        log.warning("daily affiliate form failed: %s", e)
    return lines


def gmail_check() -> str:
    """Manual job `gmail-check`: prove the Drive + Gmail login works right now (read-only)."""
    from . import gmail

    if not _gmail_ready():
        return "❌ GOOGLE_REFRESH_TOKEN is not set."
    try:
        n = len(gmail.search("newer_than:7d", limit=5))
        news = check_inbox()
    except Exception as e:  # noqa: BLE001
        with db.connect() as conn:
            db.kv_set(conn, "carrera.inbox_error", f"{type(e).__name__}: {str(e)[:160]}")
        return f"❌ Gmail login failed: {type(e).__name__}: {str(e)[:200]}"
    with db.connect() as conn:
        db.kv_set(conn, "carrera.inbox_error", "")
    return (f"✅ Gmail works: read access OK ({n} recent message ids seen), affiliate inbox checked"
            + (f", {len(news)} new item(s)." if news else ", nothing new."))


def _gmail_ready() -> bool:
    from ..config import env

    return bool(env("GOOGLE_REFRESH_TOKEN", required=False))


def health() -> dict:
    if not _gmail_ready():
        return {"check": "Carrera affiliate inbox", "status": "setup",
                "detail": "waiting for the Drive + Gmail login (GOOGLE_REFRESH_TOKEN)",
                "fix": "Run: python youtube_auth.py --google, save the result as the GOOGLE_REFRESH_TOKEN secret"}
    with db.connect() as conn:
        err = db.kv_get(conn, "carrera.inbox_error") or ""
    if err:
        return {"check": "Carrera affiliate inbox", "status": "amber", "detail": err,
                "fix": "Re-run python youtube_auth.py --google and update GOOGLE_REFRESH_TOKEN"}
    return {"check": "Carrera affiliate inbox", "status": "green", "detail": "reading affiliate emails", "fix": ""}
