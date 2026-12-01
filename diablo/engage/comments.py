"""Comment replies and keyword DMs for posted reels.

Every reel ends with 'Comment "KEYWORD" and I'll send you the full guide'. `run()` reads new
comments on recent reels, and for each keyword comment:
  1. sends an Instagram *private reply* (one DM per comment, within 7 days of the comment)
     with the guide link: POST /{page-id}/messages  recipient={"comment_id": ...}
  2. replies publicly: POST /{ig-comment-id}/replies  message=...
On YouTube (if diablo.publish.youtube exists) keyword comments get a public reply with the link.

The private reply also invites the person to reply; a reply opens Meta's normal 24-hour messaging
window. `followups()` polls the Page's Instagram conversations and, inside that window, sends the
printable guide PDF (diablo.publish.guide_pdf) and a one-time welcome to people who DM us first.
Message wording lives in settings `engage.templates` (see docs/integration/dm-templates.md).
"""
from __future__ import annotations

import importlib
import json
import logging
import random
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from typing import Callable

from .. import db as dbmod
from .. import meta
from ..config import env, settings

log = logging.getLogger("diablo.engage")

DM_WINDOW = timedelta(days=7)          # Meta: private replies only within 7 days of the comment
MESSAGING_PERMISSION = "pages_messaging"  # instagram_manage_messages is granted; private replies also need this
PERMISSION_CODES = {3, 10, 200, 230, 299}  # Graph "no permission / capability" error codes

DEFAULTS = {
    "lookback_days": 7,
    "max_actions_per_run": 25,
    "reply_to_questions": False,
    "sleep_seconds": 3,
    "max_pages": 10,
}

# Message templates. settings engage.templates.<kind> (a list) overrides each kind. Placeholders:
# {keyword}, {url}, {name}. Picked at random, never the same one twice in a row (per kind).
DEFAULT_TEMPLATES: dict[str, list[str]] = {
    # public comment reply after the DM went out
    "public_reply": [
        "Sent! Check your DMs 📩",
        "Orbit just slid into your DMs 🦉",
        "Done. The agents delivered it to your inbox 📬",
        "In your DMs. Go build something 🚀",
        "Check your DMs, the guide is waiting ✨",
        "Sent. You chill, the guide's in your inbox 🙌",
    ],
    # the private reply (one message per comment): guide link + invite to reply for the PDF
    "dm_with_link": [
        "Hey {name}! Here's your {keyword} guide 👇\n{url}\n\nWant the printable version? Reply PDF and I'll send it 🦉",
        "{keyword} guide, as promised 📬\n{url}\n\nReply PDF if you want a copy to save or print.",
        "Orbit here 🦉 your {keyword} guide just landed:\n{url}\n\nReply PDF and I'll drop the printable version too.",
        "You asked, the agents delivered 🤖\n{url}\n\nP.S. reply PDF for the offline version.",
        "Here you go {name} 👇\n{url}\n\nOne step, zero effort: reply PDF and the printable guide is yours.",
    ],
    # after they reply and Diablo sees they follow: the guide link
    "link_after_follow": [
        "You're in 🎉 Here's your {keyword} guide: {url}",
        "Follow spotted, Orbit approves 🦉 Your {keyword} guide: {url}",
        "Welcome to the lazy-genius club 😎 {url}",
    ],
    # they replied but don't follow yet (sent once)
    "follow_nudge": [
        "Almost! I can't see your follow yet 👀 Hit follow on @letagentswork and reply LINK again.",
    ],
    # (unused now: PDFs are off) sent right before the PDF attachment
    "pdf_followup": [
        "Here's the printable {keyword} guide 📎 Save it, print it, frame it. Your call.",
        "PDF incoming 📎 Orbit packed everything in one file.",
        "As promised, the {keyword} guide as a PDF 👇 Questions? Just reply.",
        "Your offline copy 📎 The agents did the formatting, you do the building.",
        "Fresh PDF for you {name} 📎 Have fun with it.",
    ],
    # first DM from someone who didn't come from a comment
    "welcome_dm": [
        "Hey {name}! Orbit here 🦉 Welcome to Let Agents Work. Today's free guide: {url}",
        "Welcome {name} 👋 We teach AI agents to do the work so you don't have to. Start here: {url}",
        "Hi {name}! You found the lazy-genius corner of Instagram 🦉 Free guide: {url}",
        "Hey {name} 👋 Thanks for the message! A real human reads these too. Today's guide: {url}",
        "Hey {name}! Thanks for dropping by 🦉 Ask me anything about AI agents, or grab a guide from the link in my bio.",
    ],
}
# Public replies when the DM could not be sent: point to the bio link instead.
BIO_TEMPLATES = [
    "Grab the full guide from the link in my bio 🔗",
    "The full guide is in the link in my bio 🙌",
    "Link in bio has the full guide 📌",
    "You'll find the guide at the link in my bio ✨",
]
SENT_TEMPLATES = DEFAULT_TEMPLATES["public_reply"]  # kept for older imports
DM_NO_URL = ("Hey! Thanks for commenting {keyword} 🙌 The full guide is at the link in my bio.\n\n"
             "Reply PDF and I'll send you the printable version.")
DEFAULT_ICE_BREAKERS = [
    "Send me today's free guide",
    "What do you post about?",
    "How do I start with AI agents?",
]
PDF_WINDOW = timedelta(hours=24)       # Meta: standard messaging window after the person's last message
YT_TEMPLATES = [
    "Here's the full guide: {url} 🙌",
    "Full guide right here: {url} 🚀",
    "Here you go: {url} ✨",
    "Enjoy! The guide: {url} 📌",
]
YT_NO_URL = "The full guide is linked in the channel description 🙌"

SPAM_RE = re.compile(
    r"(https?://|www\.|\.com\b|dm me|check my (page|profile|bio)|promo(te|tion)?\b|collab|"
    r"crypto|bitcoin|forex|invest(ment)?\b|earn \$|giveaway|follow me|f4f|l4l|sub4sub|onlyfans)",
    re.I,
)
QUESTION_WORDS = ("how", "what", "which", "why", "where", "when", "can", "does", "do", "is", "are",
                  "will", "should", "could", "would", "any", "who")


# ---------- storage ----------

def ensure_tables(conn) -> None:
    conn.execute(
        """CREATE TABLE IF NOT EXISTS engagements (
            comment_id      TEXT PRIMARY KEY,
            platform        TEXT,
            media_id        TEXT,
            reel_id         INTEGER,
            username        TEXT,
            text            TEXT,
            matched_keyword TEXT,
            replied         INTEGER DEFAULT 0,
            dm_sent         INTEGER DEFAULT 0,
            error           TEXT,
            created_at      TEXT
        )"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS dm_threads (
            igsid            TEXT PRIMARY KEY,   -- Instagram-scoped user id ('user:<name>' until known)
            username         TEXT,
            reel_id          INTEGER,            -- guide this person asked for (NULL: DMed us directly)
            keyword          TEXT,
            first_contact_at TEXT,               -- when we last sent them a guide link
            last_user_msg_at TEXT,
            pdf_sent         INTEGER DEFAULT 0,
            greeted          INTEGER DEFAULT 0
        )"""
    )


def _cfg() -> dict:
    return {**DEFAULTS, **((settings() or {}).get("engage") or {})}


# ---------- matching ----------

def _normalize(text: str) -> str:
    """Lowercase, drop accents, turn emoji/punctuation into spaces."""
    text = unicodedata.normalize("NFKD", text or "")
    text = "".join(c for c in text if not unicodedata.combining(c))
    return re.sub(r"[^0-9a-z]+", " ", text.lower()).strip()


def match_keyword(text: str, keyword: str | None) -> bool:
    """True if the keyword appears as a whole word: 'grade!', 'GRADE pls', 'Grade 🙏' all match 'GRADE'."""
    kw = _normalize(keyword or "")
    if not kw:
        return False
    return re.search(rf"(?<![0-9a-z]){re.escape(kw)}(?![0-9a-z])", _normalize(text)) is not None


def is_spam(text: str) -> bool:
    return bool(SPAM_RE.search(text or "")) or len(re.findall(r"@\w+", text or "")) >= 2


def looks_like_question(text: str) -> bool:
    words = _normalize(text).split()
    return len(words) >= 3 and ("?" in (text or "") or words[0] in QUESTION_WORDS)


# ---------- replies ----------

class _Blank(dict):
    def __missing__(self, key: str) -> str:
        return ""


def fill(template: str, **values) -> str:
    """str.format_map that leaves unknown placeholders empty and tidies the spacing they leave."""
    out = template.format_map(_Blank({k: ("" if v is None else str(v)) for k, v in values.items()}))
    return re.sub(r"[ \t]+([!?.,])", r"\1", re.sub(r"[ \t]{2,}", " ", out)).strip()


def templates(kind: str) -> list[str]:
    """Template list for a kind: settings engage.templates.<kind> if set, else the defaults."""
    custom = ((_cfg().get("templates") or {}).get(kind)) or []
    custom = [str(t) for t in custom if str(t).strip()]
    return custom or list(DEFAULT_TEMPLATES.get(kind, []))


def _pick(conn, kind: str, options: list[str]) -> str:
    """Random template, never the same one as the previous message of this kind."""
    key = f"engage.last_template.{kind}"
    last = dbmod.kv_get(conn, key)
    choices = [t for t in options if t != last] or options
    choice = random.choice(choices)
    dbmod.kv_set(conn, key, choice)
    return choice


def _url_options(options: list[str], url: str | None) -> list[str]:
    with_url = [t for t in options if "{url}" in t]
    return (with_url or options) if url else [t for t in options if "{url}" not in t]


def compose(conn, kind: str, *, keyword: str | None = None, url: str | None = None,
            name: str | None = None, fallback: str = "") -> str:
    """Pick a template of `kind` and fill it. With a url, templates that use {url} are preferred;
    without one, those are skipped."""
    options = _url_options(templates(kind), url)
    if not options:
        return fill(fallback, keyword=keyword, url=url, name=name)
    return fill(_pick(conn, kind, options), keyword=keyword or "", url=url, name=name)


def dm_text(keyword: str, url: str | None, name: str | None = None, conn=None) -> str:
    """The private-reply DM: guide link plus an invite to reply PDF (which opens the 24h window)."""
    if conn is None:
        options = _url_options(templates("dm_with_link"), url)
        return fill(random.choice(options) if options else DM_NO_URL, keyword=keyword, url=url, name=name)
    return compose(conn, "dm_with_link", keyword=keyword, url=url, name=name, fallback=DM_NO_URL)


def question_reply(text: str) -> str | None:
    """Short friendly LLM reply for a genuine question; None if it isn't one (or the LLM says spam)."""
    from .. import llm

    brand = settings().get("brand", {})
    out = llm.ask_json(
        "You manage comments for the Instagram account "
        f"@{brand.get('instagram', 'letagentswork')} ({brand.get('niche', 'AI agents and automation')}).\n"
        f"Voice: {brand.get('voice', 'clear, friendly, practical')}\n"
        f"Comment: {text!r}\n"
        'Return {"is_question": bool, "is_spam": bool, "reply": str}. reply: one or two short friendly '
        "sentences (max 200 characters), no links, no hashtags, no promises you can't keep. If it is not "
        "a genuine question about the content, set is_question false and reply \"\".",
        tier="fast", max_tokens=300,
    )
    if not isinstance(out, dict) or out.get("is_spam") or not out.get("is_question"):
        return None
    reply = str(out.get("reply") or "").strip()
    return reply[:300] or None


# ---------- Graph API ----------

def _graph_post(path: str, params: dict) -> dict:
    from ..publish.instagram import _post  # Page token preferred, raises GraphError
    return _post(path, params)


def _is_permission_error(e: Exception) -> bool:
    if not isinstance(e, meta.GraphError):
        return False
    err = e.payload.get("error", {}) if isinstance(e.payload, dict) else {}
    msg = str(err.get("message", "")).lower()
    return err.get("code") in PERMISSION_CODES or "permission" in msg or e.status == 403


def _err(e: Exception) -> str:
    if isinstance(e, meta.GraphError):
        err = e.payload.get("error", {}) if isinstance(e.payload, dict) else {}
        return f"{err.get('code', e.status)}: {err.get('message', e)}"[:300]
    return f"{type(e).__name__}: {e}"[:300]


def fetch_ig_comments(media_id: str, max_pages: int = 10) -> list[dict]:
    """All top-level comments on a media object, following cursor paging."""
    out: list[dict] = []
    params = {"fields": "id,text,username,timestamp,from", "limit": 50}
    for _ in range(max_pages):
        data = meta.get(f"{media_id}/comments", params)
        out += data.get("data", [])
        after = (data.get("paging") or {}).get("cursors", {}).get("after")
        if not after or not (data.get("paging") or {}).get("next"):
            break
        params = {**params, "after": after}
    return out


def reply_public(comment_id: str, message: str) -> dict:
    return _graph_post(f"{comment_id}/replies", {"message": message})


def send_private_reply(comment_id: str, text: str) -> dict:
    """Instagram private reply via the Facebook-Login Messenger Platform: POST /{page-id}/messages.

    With a Page token, 'me' is the Page; set META_PAGE_ID to be explicit.
    """
    page = env("META_PAGE_ID", required=False) or "me"
    return _graph_post(f"{page}/messages", {
        "recipient": json.dumps({"comment_id": comment_id}),
        "message": json.dumps({"text": text}, ensure_ascii=False),
    })


# ---------- run ----------

def _parse_time(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        try:
            dt = datetime.strptime(value, "%Y-%m-%dT%H:%M:%S%z")  # Graph: 2026-11-28T10:00:00+0000
        except ValueError:
            return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def _recent_reels(conn, column: str, max_media: int, days: int) -> list:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    rows = conn.execute(
        f"SELECT id, keyword, {column} AS media_id, posted_at FROM reels "
        f"WHERE status='posted' AND {column} IS NOT NULL AND {column} != '' ORDER BY posted_at DESC"
    ).fetchall()
    return [r for r in rows if (_parse_time(r["posted_at"]) or since) >= since][:max_media]


def _seen(conn, comment_id: str) -> bool:
    return conn.execute("SELECT 1 FROM engagements WHERE comment_id=?", (comment_id,)).fetchone() is not None


def _record(conn, **row) -> None:
    row.setdefault("created_at", dbmod.now())
    cols = ",".join(row)
    conn.execute(f"INSERT OR REPLACE INTO engagements ({cols}) VALUES ({','.join('?' * len(row))})",
                 tuple(row.values()))


def _own_ig(c: dict) -> bool:
    me_id = env("IG_USER_ID", required=False)
    handle = str(settings().get("brand", {}).get("instagram", "")).lstrip("@").lower()
    frm = c.get("from") or {}
    return bool((me_id and frm.get("id") == me_id)
                or (handle and (c.get("username") or frm.get("username") or "").lower() == handle))


def _empty_result() -> dict:
    return {"comments": 0, "matches": 0, "replies": 0, "dms": 0, "question_replies": 0, "youtube_replies": 0,
            "errors": [], "needs_permission": None, "permission_first_seen": False, "capped": False}


def run(guide_url_for: Callable[[int], str | None] | None = None, max_media: int = 10) -> dict:
    """Process new comments on recently posted reels. Returns a summary dict (see summary_text)."""
    cfg = _cfg()
    guide_url_for = guide_url_for or (lambda _rid: None)
    res = _empty_result()
    budget = {"left": int(cfg["max_actions_per_run"])}

    def act(fn, *a):
        """One write call: counts against the cap and sleeps politely afterwards."""
        budget["left"] -= 1
        try:
            return fn(*a)
        finally:
            time.sleep(float(cfg["sleep_seconds"]))

    with dbmod.connect() as conn:
        ensure_tables(conn)
        for reel in _recent_reels(conn, "ig_media_id", max_media, int(cfg["lookback_days"])):
            if budget["left"] <= 0:
                res["capped"] = True
                break
            try:
                comments = fetch_ig_comments(reel["media_id"], int(cfg["max_pages"]))
            except Exception as e:  # noqa: BLE001
                res["errors"].append(f"reel {reel['id']}: fetching comments failed ({_err(e)})")
                if _is_permission_error(e) and not res["needs_permission"]:
                    res["needs_permission"] = "instagram_manage_comments"
                continue
            for c in comments:
                if budget["left"] <= 0:
                    res["capped"] = True  # unrecorded comments are picked up next run
                    break
                if not c.get("id") or _seen(conn, c["id"]) or _own_ig(c):
                    continue
                res["comments"] += 1
                _handle_ig(conn, reel, c, guide_url_for, cfg, res, budget, act)
        _run_youtube(conn, guide_url_for, max_media, cfg, res, budget, act)

        if res["needs_permission"] == MESSAGING_PERMISSION:
            first = dbmod.kv_get(conn, "engage.permission_notified") != MESSAGING_PERMISSION
            res["permission_first_seen"] = first
            dbmod.kv_set(conn, "engage.permission_notified", MESSAGING_PERMISSION)
        elif res["dms"]:
            dbmod.kv_set(conn, "engage.permission_notified", "")
    return res


def _handle_ig(conn, reel, c: dict, guide_url_for, cfg: dict, res: dict, budget: dict, act) -> None:
    text = c.get("text") or ""
    username = c.get("username") or (c.get("from") or {}).get("username")
    row = dict(comment_id=c["id"], platform="instagram", media_id=reel["media_id"], reel_id=reel["id"],
               username=username, text=text, matched_keyword=None, replied=0, dm_sent=0, error=None)
    errors: list[str] = []

    if match_keyword(text, reel["keyword"]):
        res["matches"] += 1
        row["matched_keyword"] = reel["keyword"]
        created = _parse_time(c.get("timestamp"))
        if created and datetime.now(timezone.utc) - created > DM_WINDOW:
            errors.append("dm: comment older than 7 days (private reply window closed)")
        elif res["needs_permission"] == MESSAGING_PERMISSION:
            errors.append(f"dm: skipped, missing {MESSAGING_PERMISSION}")  # don't hammer a known failure
        else:
            try:
                text_ = dm_text(reel["keyword"], guide_url_for(reel["id"]), username, conn)
                sent = act(send_private_reply, c["id"], text_) or {}
                row["dm_sent"] = 1
                res["dms"] += 1
                _track_thread(conn, sent.get("recipient_id"), username, reel["id"], reel["keyword"])
            except Exception as e:  # noqa: BLE001
                errors.append(f"dm: {_err(e)}")
                if _is_permission_error(e):
                    res["needs_permission"] = MESSAGING_PERMISSION
        if budget["left"] > 0:
            if row["dm_sent"]:
                message = compose(conn, "public_reply", keyword=reel["keyword"], name=username,
                                  fallback=SENT_TEMPLATES[0])
            else:
                message = _pick(conn, "bio", BIO_TEMPLATES)
            try:
                act(reply_public, c["id"], message)
                row["replied"] = 1
                res["replies"] += 1
            except Exception as e:  # noqa: BLE001
                errors.append(f"reply: {_err(e)}")
        else:
            errors.append("reply: skipped, action cap reached")
            res["capped"] = True
    elif cfg["reply_to_questions"] and not is_spam(text) and looks_like_question(text):
        try:
            reply = question_reply(text)
            if reply:
                act(reply_public, c["id"], reply)
                row["replied"] = 1
                res["question_replies"] += 1
        except Exception as e:  # noqa: BLE001
            errors.append(f"question reply: {_err(e)}")

    if errors:
        row["error"] = "; ".join(errors)
        res["errors"].append(f"@{username or '?'} on reel {reel['id']}: {row['error']}")
    _record(conn, **row)


def _yt_module():
    try:  # built by another department; optional
        youtube = importlib.import_module("diablo.publish.youtube")
    except Exception:  # noqa: BLE001
        return None
    if hasattr(youtube, "list_recent_comments") and hasattr(youtube, "reply_to_comment"):
        return youtube
    return None


def _run_youtube(conn, guide_url_for, max_media: int, cfg: dict, res: dict, budget: dict, act) -> None:
    yt = _yt_module()
    if yt is None:
        return
    own = {str(x).lower() for x in (env("YT_CHANNEL_ID", required=False),
                                    settings().get("brand", {}).get("youtube")) if x}
    for reel in _recent_reels(conn, "yt_video_id", max_media, int(cfg["lookback_days"])):
        if budget["left"] <= 0:
            res["capped"] = True
            return
        try:
            comments = yt.list_recent_comments(reel["media_id"]) or []
        except Exception as e:  # noqa: BLE001
            res["errors"].append(f"youtube reel {reel['id']}: listing comments failed ({_err(e)})")
            continue
        for c in comments:
            if budget["left"] <= 0:
                res["capped"] = True
                return
            cid = c.get("id")
            author = c.get("author") or c.get("author_name") or c.get("authorDisplayName")
            author_ids = {str(c.get(k) or "").lower() for k in ("author_channel_id", "authorChannelId")} | {
                str(author or "").lower()}
            if not cid or _seen(conn, cid) or c.get("is_owner") or (own & author_ids):
                continue
            text = c.get("text") or c.get("textOriginal") or c.get("textDisplay") or ""
            res["comments"] += 1
            row = dict(comment_id=cid, platform="youtube", media_id=reel["media_id"], reel_id=reel["id"],
                       username=author, text=text, matched_keyword=None, replied=0, dm_sent=0, error=None)
            if match_keyword(text, reel["keyword"]):
                res["matches"] += 1
                row["matched_keyword"] = reel["keyword"]
                url = guide_url_for(reel["id"])
                message = _pick(conn, "yt", YT_TEMPLATES).format(url=url) if url else YT_NO_URL
                try:
                    act(yt.reply_to_comment, cid, message)
                    row["replied"] = 1
                    res["replies"] += 1
                    res["youtube_replies"] += 1
                except Exception as e:  # noqa: BLE001
                    row["error"] = f"reply: {_err(e)}"
                    res["errors"].append(f"youtube {author or '?'} on reel {reel['id']}: {row['error']}")
            _record(conn, **row)


# ---------- DM conversations: PDF follow-ups, welcomes, ice breakers ----------

FOLLOWUP_DEFAULTS = {"followup_max_actions": 20, "conversation_pages": 4}
DM_PERMISSION = MESSAGING_PERMISSION


def _page() -> str:
    return env("META_PAGE_ID", required=False) or "me"


def _track_thread(conn, igsid: str | None, username: str | None, reel_id: int | None, keyword: str | None) -> None:
    """Remember who got a guide link, so a reply within 24h gets the PDF."""
    key = str(igsid) if igsid else (f"user:{username.lower()}" if username else None)
    if not key:
        return
    conn.execute(
        """INSERT INTO dm_threads (igsid, username, reel_id, keyword, first_contact_at, pdf_sent, greeted)
           VALUES (?,?,?,?,?,0,1) ON CONFLICT(igsid) DO UPDATE SET username=COALESCE(excluded.username, username),
           reel_id=excluded.reel_id, keyword=excluded.keyword, first_contact_at=excluded.first_contact_at,
           pdf_sent=CASE WHEN reel_id IS excluded.reel_id THEN pdf_sent ELSE 0 END, greeted=1""",
        (key, username, reel_id, keyword, dbmod.now()))


def send_text(igsid: str, text: str) -> dict:
    """Plain DM to someone inside the 24h window: POST /{page-id}/messages recipient={"id": IGSID}."""
    return _graph_post(f"{_page()}/messages", {
        "recipient": json.dumps({"id": igsid}),
        "message": json.dumps({"text": text}, ensure_ascii=False),
    })


def send_attachment(igsid: str, attachment_id: str) -> dict:
    """Send an uploaded attachment. Meta's IG docs use type MEDIA_SHARE + payload.attachment_id;
    if that type is refused (not a permission problem) retry once with the Messenger-style "file"."""
    def post(kind: str) -> dict:
        return _graph_post(f"{_page()}/messages", {
            "recipient": json.dumps({"id": igsid}),
            "message": json.dumps({"attachment": {"type": kind, "payload": {"attachment_id": attachment_id}}}),
        })
    try:
        return post("MEDIA_SHARE")
    except meta.GraphError as e:
        if _is_permission_error(e):
            raise
        return post("file")


def fetch_conversations(max_pages: int = 4, since: datetime | None = None) -> list[dict]:
    """Recent Instagram conversations of the Page, newest first, with their last 10 messages.

    GET /{page-id}/conversations?platform=instagram&fields=participants,updated_time,
        messages.limit(10){id,message,from,created_time}
    Stops paging once conversations are older than `since`.
    """
    out: list[dict] = []
    params = {"platform": "instagram", "limit": 25,
              "fields": "participants,updated_time,messages.limit(10){id,message,from,created_time}"}
    for _ in range(max_pages):
        data = meta.get(f"{_page()}/conversations", params)
        batch = data.get("data", [])
        out += batch
        oldest = _parse_time((batch[-1] if batch else {}).get("updated_time"))
        after = (data.get("paging") or {}).get("cursors", {}).get("after")
        if not batch or not after or not (data.get("paging") or {}).get("next") or (since and oldest and oldest < since):
            break
        params = {**params, "after": after}
    return out


def _latest_guide(conn, guide_url_for) -> tuple[int | None, str | None, str | None]:
    """(reel_id, keyword, url) of the newest posted reel that has a guide link."""
    for r in conn.execute("SELECT id, keyword FROM reels WHERE status='posted' ORDER BY posted_at DESC LIMIT 5"):
        url = guide_url_for(r["id"])
        if url:
            return r["id"], r["keyword"], url
    return None, None, None


def _keyword_reel(conn, texts: list[str]) -> tuple[int | None, str | None]:
    """A recent posted reel whose keyword appears in what the person wrote."""
    for r in conn.execute("SELECT id, keyword FROM reels WHERE status='posted' AND keyword IS NOT NULL "
                          "ORDER BY posted_at DESC LIMIT 30"):
        if any(match_keyword(t, r["keyword"]) for t in texts):
            return r["id"], r["keyword"]
    return None, None


def _default_guide_url(reel_id: int) -> str | None:
    try:
        from ..publish import guides
        return guides.url_for(reel_id)
    except Exception:  # noqa: BLE001
        return None


def _find_thread(conn, igsid: str, username: str | None):
    row = conn.execute("SELECT * FROM dm_threads WHERE igsid=?", (igsid,)).fetchone()
    if row or not username:
        return row
    pending = conn.execute("SELECT * FROM dm_threads WHERE igsid=?", (f"user:{username.lower()}",)).fetchone()
    if pending:  # the private reply didn't return an IGSID: re-key the thread now that we know it
        conn.execute("DELETE FROM dm_threads WHERE igsid=?", (igsid,))
        conn.execute("UPDATE dm_threads SET igsid=? WHERE igsid=?", (igsid, pending["igsid"]))
        return conn.execute("SELECT * FROM dm_threads WHERE igsid=?", (igsid,)).fetchone()
    return None


def is_following(igsid: str) -> bool | None:
    """Does this person follow us? Instagram User Profile API (is_user_follow_business). None = unknown."""
    try:
        data = meta.get(igsid, {"fields": "is_user_follow_business"})
        v = data.get("is_user_follow_business")
        return bool(v) if v is not None else None
    except Exception as e:  # noqa: BLE001
        log.info("Follow check for %s failed: %s", igsid, e)
        return None


def followups(guide_url_for: Callable[[int], str | None] | None = None) -> dict:
    """Work the DM inbox inside Meta's 24h window. Call hourly, right after run().

    - Someone who got a guide link (private reply) and has replied since: send a short line plus
      the guide PDF (rendered + uploaded once per reel, then reused), once per guide.
    - Someone who messages us first (not via a comment) and never heard from us: one welcome DM.
    Returns {conversations, pdfs, welcomes, errors, needs_permission, permission_first_seen, capped}.
    """
    cfg = {**DEFAULTS, **FOLLOWUP_DEFAULTS, **_cfg()}
    guide_url_for = guide_url_for or _default_guide_url
    res = {"conversations": 0, "links": 0, "nudges": 0, "welcomes": 0, "errors": [], "needs_permission": None,
           "permission_first_seen": False, "capped": False}
    budget = {"left": int(cfg["followup_max_actions"])}
    me_id = str(env("IG_USER_ID", required=False) or "")
    handle = str(settings().get("brand", {}).get("instagram", "")).lstrip("@").lower()
    now = datetime.now(timezone.utc)

    def act(fn, *a):
        budget["left"] -= 1
        try:
            return fn(*a)
        finally:
            time.sleep(float(cfg["sleep_seconds"]))

    def failed(who: str, e: Exception) -> bool:
        """Record an error; True if it's a permission problem (then stop messaging this run)."""
        res["errors"].append(f"@{who}: {_err(e)}")
        if _is_permission_error(e):
            res["needs_permission"] = DM_PERMISSION
            return True
        return False

    with dbmod.connect() as conn:
        ensure_tables(conn)
        try:
            convs = fetch_conversations(int(cfg["conversation_pages"]), since=now - PDF_WINDOW)
        except Exception as e:  # noqa: BLE001
            res["errors"].append(f"reading conversations failed ({_err(e)})")
            if _is_permission_error(e):
                res["needs_permission"] = DM_PERMISSION
            convs = []
        for conv in convs:
            if res["needs_permission"]:
                break
            people = (conv.get("participants") or {}).get("data", [])
            other = next((p for p in people if str(p.get("id")) != me_id
                          and str(p.get("username") or "").lower() != handle), None)
            if not other or not other.get("id"):
                continue
            igsid, username = str(other["id"]), other.get("username")
            msgs = sorted((conv.get("messages") or {}).get("data", []),
                          key=lambda m: _parse_time(m.get("created_time")) or now, reverse=True)
            theirs = [m for m in msgs if str((m.get("from") or {}).get("id")) == igsid]
            last = _parse_time(theirs[0].get("created_time")) if theirs else None
            if not last or now - last > PDF_WINDOW:
                continue  # window closed (or they never wrote): Meta doesn't allow a message now
            res["conversations"] += 1
            thread = _find_thread(conn, igsid, username)
            if thread:
                conn.execute("UPDATE dm_threads SET last_user_msg_at=?, username=COALESCE(?, username) WHERE igsid=?",
                             (last.isoformat(), username, igsid))
            if budget["left"] <= 0:
                res["capped"] = True
                break

            if thread and thread["reel_id"] and not thread["pdf_sent"]:  # pdf_sent = "guide link sent"
                first = _parse_time(thread["first_contact_at"])
                if first and last <= first:
                    continue  # no reply since we asked them to follow
                url = guide_url_for(thread["reel_id"])
                following = is_following(igsid)
                nudge_key = f"engage.nudged:{igsid}:{thread['reel_id']}"
                try:
                    if following is False and _cfg().get("follow_gate", True):
                        if dbmod.kv_get(conn, nudge_key) != "1":  # one friendly nudge, then wait for the next reply
                            act(send_text, igsid, compose(conn, "follow_nudge", keyword=thread["keyword"], name=username))
                            dbmod.kv_set(conn, nudge_key, "1")
                            res["nudges"] += 1
                        elif first is None or last > first:
                            conn.execute("UPDATE dm_threads SET first_contact_at=? WHERE igsid=?", (dbmod.now(), igsid))
                        continue
                    # following (or Meta couldn't tell us): send the guide link
                    act(send_text, igsid, compose(conn, "link_after_follow", keyword=thread["keyword"], name=username,
                                                  url=url, fallback="Here's your {keyword} guide: {url}"))
                except Exception as e:  # noqa: BLE001
                    failed(username or igsid, e)
                    continue
                conn.execute("UPDATE dm_threads SET pdf_sent=1 WHERE igsid=?", (igsid,))
                res["links"] += 1
            elif not thread:
                if any(str((m.get("from") or {}).get("id")) != igsid for m in msgs):
                    _track_thread(conn, igsid, username, None, None)  # we've talked before: no welcome
                    continue
                reel_id, keyword = _keyword_reel(conn, [m.get("message") or "" for m in theirs])
                url = guide_url_for(reel_id) if reel_id else None
                if not url:
                    _, _, url = _latest_guide(conn, guide_url_for)
                try:
                    act(send_text, igsid, compose(conn, "welcome_dm", keyword=keyword, url=url, name=username,
                                                  fallback="Hey {name}! Thanks for the message 🦉"))
                except Exception as e:  # noqa: BLE001
                    failed(username or igsid, e)
                    continue
                conn.execute(
                    """INSERT OR REPLACE INTO dm_threads (igsid, username, reel_id, keyword, first_contact_at,
                       last_user_msg_at, pdf_sent, greeted) VALUES (?,?,?,?,?,?,0,1)""",
                    (igsid, username, reel_id, keyword, dbmod.now(), last.isoformat()))
                res["welcomes"] += 1

        key = "engage.followups_permission_notified"
        if res["needs_permission"]:
            res["permission_first_seen"] = dbmod.kv_get(conn, key) != res["needs_permission"]
            dbmod.kv_set(conn, key, res["needs_permission"])
        elif res["links"] or res["welcomes"]:
            dbmod.kv_set(conn, key, "")
    return res


def set_ice_breakers(questions: list[str] | None = None) -> dict:
    """Set the up-to-4 FAQ buttons shown to people opening a DM with us for the first time.

    POST /{page-id}/messenger_profile  platform=instagram  ice_breakers=[{"call_to_actions": [...],
    "locale": "default"}]. Needs a Page token with pages_messaging (and likely pages_manage_metadata).
    Tapped questions arrive as normal messages, so followups() answers them with the welcome DM.
    """
    questions = [str(q).strip()[:80] for q in (questions or _cfg().get("ice_breakers") or DEFAULT_ICE_BREAKERS)
                 if str(q).strip()][:4]
    body = [{"locale": "default", "call_to_actions": [
        {"question": q, "payload": f"ICEBREAKER_{i + 1}"} for i, q in enumerate(questions)]}]
    try:
        _graph_post(f"{_page()}/messenger_profile", {"platform": "instagram",
                                                     "ice_breakers": json.dumps(body, ensure_ascii=False)})
    except Exception as e:  # noqa: BLE001
        perm = _is_permission_error(e)
        return {"ok": False, "questions": questions, "error": _err(e),
                "needs_permission": "pages_manage_metadata, pages_messaging" if perm else None}
    return {"ok": True, "questions": questions, "error": None, "needs_permission": None}


def followups_summary(result: dict) -> str:
    """Telegram line, e.g. '📎 3 PDFs sent, 2 welcome DMs (5 open conversations)'."""
    text = (f"🔗 {result.get('links', 0)} guide links sent, {result.get('nudges', 0)} follow nudges, "
            f"{result.get('welcomes', 0)} welcome DMs "
            f"({result.get('conversations', 0)} open conversations)")
    if result.get("capped"):
        text += " (hit the per-run cap, rest next run)"
    if result.get("errors"):
        text += f"\n⚠️ {len(result['errors'])} errors, first: {result['errors'][0][:160]}"
    if result.get("needs_permission"):
        text += (f"\n🔑 DM follow-ups need the {result['needs_permission']} permission. "
                 "See docs/integration/engagement.md.")
    return text


def summary_text(result: dict) -> str:
    """Short Telegram line, e.g. '💬 12 new comments, 9 keyword matches, 9 replies, 9 DMs sent'."""
    text = (f"💬 {result.get('comments', 0)} new comments, {result.get('matches', 0)} keyword matches, "
            f"{result.get('replies', 0)} replies, {result.get('dms', 0)} DMs sent")
    extra = []
    if result.get("question_replies"):
        extra.append(f"{result['question_replies']} questions answered")
    if result.get("youtube_replies"):
        extra.append(f"{result['youtube_replies']} on YouTube")
    if result.get("capped"):
        extra.append("hit the per-run cap, rest next run")
    if extra:
        text += " (" + ", ".join(extra) + ")"
    if result.get("errors"):
        text += f"\n⚠️ {len(result['errors'])} errors, first: {result['errors'][0][:160]}"
    if result.get("needs_permission"):
        text += (f"\n🔑 DMs need the {result['needs_permission']} permission. "
                 "See docs/integration/engagement.md to add it.")
    return text
