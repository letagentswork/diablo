"""Telegram: Diablo's line to you.

- Sends finished reels with Approve / Reject buttons, and reports.
- Reads your button taps and commands. Only messages from TELEGRAM_CHAT_ID are obeyed;
  everyone else is ignored.
- Phone-first: messages built with diablo.fmt go out as Telegram HTML (bold heads, folded details),
  with a persistent button keyboard, and voice notes work both ways (Whisper in, Kokoro out).
- Keeps each rendered video on Telegram (file_id), so a later run can download it to post.
"""
from __future__ import annotations

import contextvars
import json
import logging
import os
import re
from contextlib import contextmanager
from pathlib import Path

import requests

from .config import DATA_DIR, env, settings
from .db import connect, kv_get, kv_set
from .fmt import LIMIT, Html, clip, esc, split, strip_tags

log = logging.getLogger("diablo.telegram")

HELP = Html("""<b>❓ Diablo commands</b>
Tap a button below, send a voice note, or type:

<b>🎬 Reels</b>
/make <i>topic</i> — make a reel about it
/voices — hear the reel voices and pick one

<b>🏢 Companies</b>
/company — every company, its CEO and status
/ceo <i>company</i>: <i>question</i> — talk to a company's CEO
/project <i>company</i>: <i>work</i> — give a company a project
/officer <i>company</i> [<i>role</i>: <i>task</i>] — the team; give an officer a task
/brief <i>idea</i> — the courthouse judges a company idea (good: it opens)
/ideas — the idea vault · /agency — Offdefault's website agency · /lead — next lead with its WhatsApp message (Sent button) · /leads Tirupati — search a city (10 samples, then 100 as CSV) · /find <i>name</i> — what you sent anyone, and what they said · /undo — take back your last tap · /deals — open deals and the next step · /price — your approved prices · /proposal <i>name</i> — proposal PDF for a lead · /callbrief <i>name</i> — read before a call · /connections — people you know on LinkedIn · /testimonial — client words · /mynumber — WhatsApp number on demo sites · /paper — AI Trading Lab (fake money) · /li — LinkedIn office (Shion) · /mail — cold email desk (Veneno) · /now — where you left off (open cards in every queue) · /skills — what the agents know
/clients <i>company</i> — the client room: top 3 clients with proof and a first message
/post — post the approved reel now
/status — what's made, waiting and posted
/calendar — this week's plan
/goal — followers vs the 1,000 goal

<b>✅ Approvals</b>
/approvals — everything waiting for your OK

<b>💰 Money</b>
/money — money summary (add <i>week</i> or <i>all</i>)
/lead — Offdefault leads, e.g. /lead 3 call
/aff — affiliate links
/earn <i>tool amount currency</i> — log a commission
/deal <i>company amount currency what</i> — log a paid collab
/paid <i>deal</i> — mark a collab paid
/exp <i>id result</i> — close an income experiment
/budget <i>5000 INR month</i> — give Monza a budget
/sub — paid subscriptions (add / set / cancel)

<b>👥 Team &amp; health</b>
/team — who does what
/health — full check-up
/dms 870 — ReplyKaro DMs used this month
/ask <i>agent question</i> — ask one agent, e.g. /ask senna earnings this week
/hire <i>what it should do</i> — Diablo proposes a new agent
/agents — agents Diablo hired · /fire <i>name</i>

<b>⏯ Control</b>
/pause — stop making and posting
/resume — start again
/help — this list""")

TEAM_COMMANDS = ("/team", "/approvals", "/health", "/dms", "/money", "/lead", "/aff", "/earn", "/deal", "/paid", "/exp", "/budget", "/sub", "/ask", "/hire", "/agents", "/fire")
DIABLO_COMMANDS = ("/status", "/make", "/post", "/pause", "/resume", "/help", "/start", "/calendar", "/goal",
                   "/propose", "/reelbuild", "/approveall", "/setnum", "/hq", "/fix", "/voices", "/company", "/project", "/ceo", "/officer", "/brief", "/ideas", "/agency", "/skills", "/clients", "/leads", "/lead", "/paper", "/li", "/mail", "/offer", "/now", "/find", "/undo", "/mynumber", "/testimonial", "/connections", "/price", "/proposal", "/callbrief", "/deals")

# Persistent phone keyboard under the chat box. Pass buttons=MENU to send() to show it.
MENU = "menu"
MENU_ROWS = [["🔥 Hot leads", "📍 Where I left off"], ["↩️ Undo last tap", "🔎 Search"], ["📅 Calendar", "✅ Approvals"], ["🩺 Health", "💰 Money"], ["👥 Team", "❓ Help"]]
MENU_MAP = {"calendar": "/calendar", "approvals": "/approvals", "health": "/health", "money": "/money",
            "team": "/team", "help": "/help", "where i left off": "/now",
            "hot leads": "/lead list", "undo last tap": "/undo", "undo": "/undo", "search": "/find"}
# Words a voice note may start with -> command
SPOKEN = {**MENU_MAP, "status": "/status", "goal": "/goal", "post": "/post", "pause": "/pause",
          "resume": "/resume", "followers": "/goal", "plan": "/calendar", "approval": "/approvals"}


def _cfg() -> dict:
    try:
        return settings().get("telegram") or {}
    except Exception:  # noqa: BLE001 - settings file missing in some tests
        return {}


# Three chats (owner, 21 Dec): main Diablo, Studio (reels/content) and Sales (leads, asks, emails, invites).
# A bot without its secret, or one the owner hasn't pressed Start in, falls back to the main chat.
BOTS = {"main": "TELEGRAM_BOT_TOKEN", "studio": "TELEGRAM_STUDIO_TOKEN", "sales": "TELEGRAM_SALES_TOKEN"}
_CH: contextvars.ContextVar[str] = contextvars.ContextVar("tg_channel", default="main")
_DEAD: set[str] = set()  # bots that refused to send in this run


def has(bot: str) -> bool:
    return bot == "main" or bool((os.environ.get(BOTS.get(bot, ""), "") or "").strip().strip('"').strip("'"))


def live_bots() -> list[str]:
    return [b for b in BOTS if has(b)]


@contextmanager
def channel(bot: str | None):
    """Everything sent inside goes to that bot's chat (inner blocks win)."""
    tok = _CH.set(bot if bot in BOTS else "main")
    try:
        yield
    finally:
        _CH.reset(tok)


def via(bot: str):
    """Decorator: what this function sends goes to that bot's chat."""
    import functools

    def deco(fn):
        @functools.wraps(fn)
        def inner(*args, **kw):
            with channel(bot):
                return fn(*args, **kw)
        return inner
    return deco


def use(bot: str | None) -> None:
    """For a one-job process (python -m diablo <job>): send everything to that bot's chat from now on."""
    _CH.set(bot if bot in BOTS else "main")


def current() -> str:
    b = _CH.get()
    return b if has(b) and b not in _DEAD else "main"


def _url(method: str, bot: str | None = None) -> str:
    return f"https://api.telegram.org/bot{env(BOTS[bot or current()])}/{method}"


def _refused(e: Exception) -> bool:
    m = str(e).lower()
    return any(w in m for w in ("forbidden", "chat not found", "unauthorized", "blocked", "initiate conversation"))


def _call(method: str, data: dict | None = None, files: dict | None = None, bot: str | None = None) -> dict:
    """_call_bot through the current chat's bot; a Studio/Sales bot that refuses to send (no Start pressed yet,
    bad token) hands the message to the main chat, and the owner is told once."""
    bot = bot or current()
    try:
        return _call_bot(method, data, files, bot)
    except RuntimeError as e:
        if bot == "main" or not method.startswith("send") or not _refused(e):
            raise
        _DEAD.add(bot)
        log.warning("The %s bot refused to send; using the main chat", bot)
        out = _call_bot(method, data, files, "main")
        with connect() as db:
            told = kv_get(db, f"tg_dead_told:{bot}")
            if not told:
                kv_set(db, f"tg_dead_told:{bot}", "1")
        if not told:
            _call_bot("sendMessage", {"chat_id": env("TELEGRAM_CHAT_ID"), "text":
                      f"ℹ️ The {bot.title()} bot can't message you yet, so its messages come here. Open that bot "
                      "in Telegram and press Start (or send it hi)."}, None, "main")
        return out


def quiet_now(hour: int | None = None) -> bool:
    """Quiet hours at night (settings telegram.quiet_hours, IST): automatic messages arrive without a sound. An answer
    to his own tap still rings."""
    from datetime import datetime
    from zoneinfo import ZoneInfo

    hours = _cfg().get("quiet_hours")
    if not hours or os.environ.get("GITHUB_WORKFLOW") == "Diablo tap":
        return False
    h, (start, end) = datetime.now(ZoneInfo("Asia/Kolkata")).hour if hour is None else hour, hours
    return h >= start or h < end if start > end else start <= h < end


def _call_bot(method: str, data: dict | None, files: dict | None, bot: str) -> dict:
    """Retries a dropped connection, Telegram's flood limit (429) and its 5xx hiccups: one network blip used to
    crash a whole tap run."""
    import time

    if method.startswith("send") and data and "chat_id" in data and quiet_now():
        data = {**data, "disable_notification": "true"}  # it's there in the morning, his phone stays silent
    for attempt in range(4):
        try:
            if files:
                for f in files.values():  # rewind uploads for a retry
                    fh = f[1] if isinstance(f, tuple) else f
                    if hasattr(fh, "seek"):
                        fh.seek(0)
            r = requests.post(_url(method, bot), data=data, files=files, timeout=300)
        except (requests.ConnectionError, requests.Timeout):
            if attempt == 3:
                raise
            time.sleep(2 * (attempt + 1))
            continue
        if (r.status_code == 429 or r.status_code >= 500) and attempt < 3:
            try:
                wait = int((r.json().get("parameters") or {}).get("retry_after", 0))
            except ValueError:
                wait = 0
            time.sleep(min(max(wait, 2 * (attempt + 1)), 30))
            continue
        break
    out = r.json()
    if not out.get("ok"):
        raise RuntimeError(f"Telegram {method} failed: {out.get('description')}")
    return out["result"]


def _keyboard(buttons) -> str | None:
    if not buttons:
        return None
    if buttons == MENU:
        return json.dumps({"keyboard": [[{"text": t} for t in row] for row in MENU_ROWS],
                           "resize_keyboard": True, "is_persistent": True})
    return json.dumps({"inline_keyboard": [[{"text": t, **({"url": d} if str(d).startswith("https://") else
                                                          {"copy_text": {"text": d[5:261]}} if str(d).startswith("copy:")
                                                          else {"callback_data": d})}
                                            for t, d in row] for row in buttons]})


def wa_link(phone: str, text: str) -> str | None:
    """One-tap WhatsApp: opens the owner's own WhatsApp with this message ready to that number ($0, official
    click-to-chat). He presses send himself: first contact stays his. None without a usable number."""
    from urllib.parse import quote

    if re.fullmatch(r"9715\d{8}", re.sub(r"\D", "", phone or "")):  # a Dubai mobile: Social House hunts there too
        return f"https://wa.me/{re.sub(r'[^0-9]', '', phone)}?text={quote(text[:1500])}"
    groups = re.findall(r"\d+", re.sub(r"^\s*\+?91[\s-]+", "", phone or ""))
    if len(groups) > 1 and 2 <= len(groups[0].lstrip("0")) <= 4:  # "+91 877 222 3333", "080 2222 3333": an STD
        return None  # area code, so a landline (Maps writes mobiles as "+91 98490 12345")
    digits = re.sub(r"\D", "", phone or "").lstrip("0")
    if len(digits) == 10 and digits[0] in "6789":  # an Indian mobile without the country code
        digits = "91" + digits
    if not (len(digits) == 12 and digits.startswith("91") and digits[2] in "6789"):
        return None  # landlines and anything odd: no button (WhatsApp needs a mobile)
    return f"https://wa.me/{digits}?text={quote(text[:1500])}"


def _bad_html(e: Exception) -> bool:
    msg = str(e).lower()
    return "parse entities" in msg or "can't parse" in msg or "unsupported start tag" in msg


def _send_one(method: str, data: dict, text_key: str, html: bool, files_fn=None) -> dict:
    """Send with parse_mode=HTML; if Telegram rejects the HTML, send the same words as plain text."""
    if html:
        try:
            return _call(method, {**data, "parse_mode": "HTML"}, files=files_fn() if files_fn else None)
        except RuntimeError as e:
            if not _bad_html(e):
                raise
            log.warning("Telegram rejected the HTML (%s); sending plain text", e)
            data = {**data, text_key: strip_tags(data[text_key])}
    return _call(method, data, files=files_fn() if files_fn else None)


OUTBOX_KEEP = 150  # sent messages remembered (encrypted memory): Diablo checks his own variety against them
REPEAT_HOURS = 6


def _norm_msg(text: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"\d+", "#", strip_tags(str(text)).lower())).strip()[:400]


def recent_sent(hours: float = 24) -> list[dict]:
    """What Diablo sent on Telegram lately, newest last: [{"at", "text"}]."""
    from datetime import datetime, timedelta, timezone

    since = (datetime.now(timezone.utc) - timedelta(hours=hours)).strftime("%Y%m%d%H%M%S")
    with connect() as db:
        rows = db.execute("SELECT key, value FROM kv WHERE key LIKE 'tg_out:%' AND key >= ? ORDER BY key",
                          (f"tg_out:{since}",)).fetchall()
    out = []
    for k, v in rows:
        try:
            out.append(json.loads(v))
        except ValueError:
            pass
    return out


def _is_repeat(text: str) -> bool:
    """An automatic message he already got, word for word (numbers aside), in the last few hours."""
    import os

    if os.environ.get("GITHUB_WORKFLOW") == "Diablo tap":  # he just asked for it: always answer
        return False
    key = _norm_msg(text)
    return bool(key) and any(_norm_msg(m.get("text", "")) == key for m in recent_sent(REPEAT_HOURS))


def _remember_sent(text: str) -> None:
    from datetime import datetime, timezone

    now = datetime.now(timezone.utc)
    try:
        with connect() as db:  # one row per message: runs saving at once merge row by row
            kv_set(db, f"tg_out:{now.strftime('%Y%m%d%H%M%S%f')}",
                   json.dumps({"at": now.isoformat(timespec="seconds"), "text": strip_tags(str(text))[:1500]},
                              ensure_ascii=False))
            old = db.execute("SELECT key FROM kv WHERE key LIKE 'tg_out:%' ORDER BY key DESC LIMIT -1 OFFSET ?",
                             (OUTBOX_KEEP,)).fetchall()
            for (k,) in old:
                db.execute("DELETE FROM kv WHERE key = ?", (k,))
    except Exception as e:  # noqa: BLE001 - never lose a message over the log
        log.info("Couldn't log the sent message: %s", e)


def vary(key: str, options: list[str]) -> str:
    """A stock line that doesn't sound the same every time: never the one used last time for this key."""
    import random

    with connect() as db:
        last = kv_get(db, f"vary:{key}", "")
        pool = [o for o in options if o != last] or options
        pick = random.choice(pool)
        kv_set(db, f"vary:{key}", pick)
    return pick


def send(text: str, buttons=None, to: str | None = None) -> dict:
    """Send a message. `fmt.Html` text goes out in HTML mode (with a plain-text fallback);
    long text is split into several messages, buttons on the last. buttons=MENU shows the phone keyboard.
    An automatic message identical to one sent in the last few hours is skipped (no nagging)."""
    if to:
        with channel(to):
            return send(text, buttons)
    if not buttons and _is_repeat(text):
        log.info("Skipped a repeat message")
        return {}
    _remember_sent(text)
    html = isinstance(text, Html)
    parts = split(text) if html else [str(text)[i:i + LIMIT] for i in range(0, max(len(str(text)), 1), LIMIT)]
    out: dict = {}
    for n, part in enumerate(parts):
        data = {"chat_id": env("TELEGRAM_CHAT_ID"), "text": part, "disable_web_page_preview": "true"}
        if buttons and n == len(parts) - 1:
            data["reply_markup"] = _keyboard(buttons)
        out = _send_one("sendMessage", data, "text", html)
    return out


def send_video(path: str, caption: str, buttons=None) -> str:
    """Send a video and return its Telegram file_id (used later to fetch it for posting)."""
    html = isinstance(caption, Html)
    data = {"chat_id": env("TELEGRAM_CHAT_ID"), "caption": clip(caption, 1000) if html else caption[:1000],
            "supports_streaming": "true"}
    if buttons:
        data["reply_markup"] = _keyboard(buttons)
    with open(path, "rb") as f:
        def files():
            f.seek(0)
            return {"video": (Path(path).name, f, "video/mp4")}

        msg = _send_one("sendVideo", data, "caption", html, files)
    return (msg.get("video") or msg.get("document") or {}).get("file_id", "")


def send_document(path: str, caption: str = "") -> dict:
    """A file (PDF report, CSV) as a Telegram document."""
    with open(path, "rb") as f:
        return _call("sendDocument", {"chat_id": env("TELEGRAM_CHAT_ID"), "caption": caption[:1000]},
                     files={"document": (Path(path).name, f)})


def send_photos(paths: list[str], caption: str = "") -> None:
    media, files = [], {}
    for i, p in enumerate(paths[:10]):
        media.append({"type": "photo", "media": f"attach://p{i}", **({"caption": caption[:1000]} if i == 0 and caption else {})})
        files[f"p{i}"] = open(p, "rb")
    try:
        _call("sendMediaGroup", {"chat_id": env("TELEGRAM_CHAT_ID"), "media": json.dumps(media)}, files=files)
    finally:
        for f in files.values():
            f.close()


def download(file_id: str, dest: Path) -> Path:
    """A file id only works with the bot that sent or received the file: try the current bot, then the others."""
    order = [current()] + [b for b in live_bots() if b != current()]
    for n, bot in enumerate(order):
        try:
            with channel(bot):
                info = _call("getFile", {"file_id": file_id})
            break
        except RuntimeError:
            if n == len(order) - 1:
                raise
    r = requests.get(f"https://api.telegram.org/file/bot{env(BOTS[bot])}/{info['file_path']}", timeout=300)
    r.raise_for_status()
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(r.content)
    return dest


def _offset_key(bot: str) -> str:
    return "telegram_offset" if bot == "main" else f"telegram_offset:{bot}"


def _pending_updates(offset: int, wait: int, bot: str = "main") -> list[dict]:
    """New updates for one bot, oldest first: from the instant-tap relay when it's set up (Telegram then can't be
    polled), plus the one the tap workflow was started with (env TAP_UPDATE). Each bot counts its own update ids."""
    import time

    from . import relay

    got: list[dict] = []
    extra = os.environ.get("TAP_UPDATE", "").strip() if bot == "main" else ""
    if extra:
        try:  # the relay now only sends the update number (the repo is public); the update itself comes below
            u = json.loads(extra)
            if isinstance(u, dict) and (u.get("message") or u.get("callback_query")):
                got.append(u)
        except ValueError:
            pass
    if relay.url():
        if wait:  # the listen loop: pace it instead of long-polling Telegram
            time.sleep(min(wait, 15))
        got += relay.fetch(offset) if bot == "main" else relay.fetch(offset, bot)
    else:
        with channel(bot):
            got += _call("getUpdates", {"offset": offset, "timeout": wait,
                                        "allowed_updates": json.dumps(["message", "callback_query"])})
    seen, out = set(), []
    fresh_cut = time.time() - 180 if os.environ.get("GITHUB_WORKFLOW") == "Diablo hourly" and relay.url() else 0
    for u in sorted(got, key=lambda x: x.get("update_id", 0)):
        uid = u.get("update_id", 0)
        if fresh_cut and int((u.get("message") or {}).get("date") or 0) > fresh_cut:
            break  # a tap run is handling this one right now; the 30-minute check is only the safety net
        if uid >= offset and uid not in seen:
            seen.add(uid)
            out.append(u)
    return out


def poll(wait: int = 0) -> list[dict]:
    """Read new taps and messages from the owner, from every bot. Returns actions for Diablo to run; each
    action carries the bot it came through ("bot"), so the answer goes back to that chat."""
    actions: list[dict] = []
    for n, bot in enumerate(live_bots()):
        with channel(bot):
            actions += _poll_bot(bot, wait if n == 0 else 0)
    return actions


def _poll_bot(bot: str, wait: int) -> list[dict]:
    owner = str(env("TELEGRAM_CHAT_ID"))
    with connect() as db:
        offset = int(kv_get(db, _offset_key(bot), "0"))
    try:
        updates = _pending_updates(offset, wait) if bot == "main" else _pending_updates(offset, wait, bot)
    except RuntimeError as e:  # a bad Studio/Sales token must not stop the main chat
        if bot == "main":
            raise
        log.warning("Could not read the %s bot: %s", bot, str(e)[:120])
        return []
    actions, albums, taps = [], {}, set()
    for u in updates:
        offset = max(offset, u["update_id"] + 1)
        if "callback_query" in u:
            cq = u["callback_query"]
            if str(cq["from"]["id"]) != owner:
                continue
            kind, _, reel_id = (cq.get("data") or "").partition(":")
            tap = (cq.get("data"), (cq.get("message") or {}).get("message_id"))
            if tap in taps:  # the same button tapped twice while the first was waiting
                continue
            taps.add(tap)
            actions.append({"type": kind, "reel_id": int(reel_id) if reel_id.isdigit() else None, "arg": reel_id})
            try:
                _call("answerCallbackQuery", {"callback_query_id": cq["id"], "text": "Got it"})
            except RuntimeError:
                pass
        elif "message" in u:
            m = u["message"]
            if str(m.get("chat", {}).get("id")) != owner:
                continue
            from . import reel_lab

            shared = reel_lab.from_message(m)
            if shared:
                actions.append(shared)
                continue
            from .agents import countach

            if countach.is_music(m):  # a music file for the library, not a voice note to transcribe
                try:
                    send(countach.intake(m))
                except Exception as e:  # noqa: BLE001 - a bad file must never break the run
                    log.warning("Music intake failed: %s", type(e).__name__)
                    send("🎵 I couldn't read that music file. Send it again as an mp3.")
                continue
            from . import connections

            if connections.is_file(m):  # his LinkedIn Connections.csv
                send(connections.intake(m))
                continue
            voice = m.get("voice") or m.get("audio")
            if voice and voice.get("file_id"):
                heard = hear(voice)
                if heard:
                    send(Html(f"🎙 Heard: <i>{esc(heard)}</i>"))
                    act = text_action(heard, spoken=True)
                    actions.append({**act, "spoken": True} if act["type"] == "chat" else act)
                else:
                    send("🎙 Sorry, I couldn't make that out. Try again or type it.")
                continue
            pic = _picture(m)
            if pic:  # 13 Dec: photos were dropped without a word. An album = one action with every picture.
                key = m.get("media_group_id") or f"one:{u['update_id']}"
                if key not in albums:
                    albums[key] = {"type": "chat", "pics": [], "caption": ""}
                    actions.append(albums[key])
                albums[key]["pics"].append(pic)
                albums[key]["caption"] = albums[key]["caption"] or (m.get("caption") or "").strip()
                continue
            text = (m.get("text") or "").strip()
            if text:
                actions.append(text_action(text))
    for a in albums.values():
        a["arg"] = seen_text(a.pop("pics"), a.pop("caption"))
    with connect() as db:
        kv_set(db, _offset_key(bot), str(offset))
    if bot != "main":
        for a in actions:
            a["bot"] = bot
    return actions


def _picture(m: dict) -> str:
    """file_id of a photo (biggest size) or an image sent as a file; '' otherwise."""
    if m.get("photo"):
        return m["photo"][-1].get("file_id", "")
    doc = m.get("document") or {}
    return doc.get("file_id", "") if str(doc.get("mime_type", "")).startswith("image/") else ""


SEE = ("The owner (Sanjay) sent you {n} image(s) on Telegram{cap}. Describe what each shows, copying any text, "
       "numbers, names and error messages exactly, and say what he most likely wants done with it. A chat screenshot "
       "(LinkedIn, WhatsApp, email): name the app and copy every message with who sent it. Plain text, under 250 words.")


def seen_text(file_ids: list[str], caption: str = "") -> str:
    """Owner's pictures -> words the PA brain can act on: his caption + what Gemini sees in them."""
    import base64
    import tempfile

    from . import llm
    from .watch import IMAGE_MODELS

    send(f"🖼 Got your {'picture' if len(file_ids) == 1 else f'{len(file_ids)} pictures'}, looking now...")
    seen = ""
    try:
        with tempfile.TemporaryDirectory() as tmp:
            parts = [{"mime_type": "image/jpeg",
                      "data": base64.b64encode(download(f, Path(tmp) / f"p{i}.jpg").read_bytes()).decode()}
                     for i, f in enumerate(file_ids[:10])]
            seen = llm._gemini(SEE.format(n=len(parts), cap=f' with the words "{caption}"' if caption else ""),
                               "You look at images carefully and report them faithfully.", IMAGE_MODELS[0], 900,
                               False, image=parts, chain=IMAGE_MODELS).strip()
    except Exception as e:  # noqa: BLE001 - still answer him, from the caption alone
        log.warning("Couldn't look at the owner's pictures: %s", type(e).__name__)
    if not seen:
        return (caption or "I sent you a picture.") + "\n[You could not open the picture: tell him and ask him to " \
               "say in words what he needs.]"
    return f"{caption or '(no words, just the picture)'}\n[What his picture shows: {seen}]"


def text_action(text: str, spoken: bool = False) -> dict:
    """Owner text (typed, a keyboard tap, or a transcribed voice note) -> one action for Diablo."""
    text = original = text.strip()
    label = re.sub(r"[^\w\s]", "", text).strip().lower()  # "📅 Calendar" -> "calendar"
    if label in MENU_MAP and not text.startswith("/"):
        text = MENU_MAP[label]
    elif spoken and not text.startswith("/"):
        words = re.sub(r"[^\w\s'-]", " ", text).lower().split()
        if words and words[0] in ("make", "create") and len(words) > 1:
            topic = re.sub(r"^(?:make|create)\s+(?:me\s+)?(?:an?\s+)?(?:new\s+)?(?:reel|video|short)?\s*(?:about|on|for)?\s*",
                           "", text.strip().rstrip(".!?"), flags=re.I).strip()
            text = f"/make {topic}" if topic else "/help"
        else:
            hit = next((SPOKEN[w] for w in words[:5] if w in SPOKEN), None)
            text = hit or text
    cmd, _, arg = text.partition(" ")
    cmd = cmd.split("@")[0].lower()
    if cmd in DIABLO_COMMANDS:
        return {"type": cmd.lstrip("/"), "arg": arg.strip()}
    if cmd in TEAM_COMMANDS:
        return {"type": "team", "cmd": cmd.lstrip("/"), "arg": arg.strip()}
    if not text.startswith("/"):  # plain words: Diablo the PA answers them
        return {"type": "chat", "arg": original}
    return {"type": "help"}


# ---------------------------------------------------------------- voice notes

_WHISPER = None


def transcribe(path: Path) -> str:
    """Speech -> text with faster-whisper on CPU (free, local). Reuses the production audio loader."""
    global _WHISPER
    from faster_whisper import WhisperModel

    from .production.voice import load_16k

    if _WHISPER is None:
        _WHISPER = WhisperModel(_cfg().get("whisper_model", "base.en"), device="cpu", compute_type="int8")
    segments, _ = _WHISPER.transcribe(load_16k(path), language="en", vad_filter=True)
    return " ".join(s.text.strip() for s in segments).strip()


def hear(voice: dict) -> str:
    """Download an owner voice note and transcribe it ('' if that fails)."""
    try:
        dest = DATA_DIR / "voice" / f"{voice.get('file_unique_id') or voice['file_id'][-16:]}.ogg"
        path = download(voice["file_id"], dest)
        try:
            return transcribe(path)
        finally:
            path.unlink(missing_ok=True)
    except Exception as e:  # noqa: BLE001 - a voice note must never break the hourly run
        log.warning("Voice note failed: %s", e)
        return ""


_EMOJI = re.compile("[\U0001F000-\U0001FFFF\u2600-\u27BF\u2B00-\u2BFF\uFE0F\u200D]")


def speakable(text: str) -> str:
    """Message text -> words for TTS (no tags, emoji or bullets)."""
    t = _EMOJI.sub("", strip_tags(text))
    t = t.replace("·", ",").replace("•", "").replace("₹", " rupees ").replace("/", " of ")
    return re.sub(r"[ \t]+", " ", re.sub(r"\n+", ". ", t)).strip(" .") + "."


def send_voice(text: str, caption: str = "", voice: str | None = None, buttons=None, audio=None) -> dict:
    """Kokoro TTS (already used for reels) -> OGG/Opus via ffmpeg -> Telegram voice note."""
    import subprocess
    import tempfile

    import soundfile as sf

    from .production.voice import synthesize

    audio, sr = audio or synthesize(speakable(text), voice=voice)  # audio: (samples, rate) made elsewhere
    with tempfile.TemporaryDirectory() as tmp:
        wav, ogg = Path(tmp) / "v.wav", Path(tmp) / "v.ogg"
        sf.write(wav, audio, sr)
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(wav), "-ac", "1", "-c:a", "libopus",
                        "-b:a", "32k", str(ogg)], check=True)
        data = {"chat_id": env("TELEGRAM_CHAT_ID")}
        if caption:
            data["caption"] = caption[:1000]
        if buttons:
            data["reply_markup"] = _keyboard(buttons)
        with open(ogg, "rb") as f:
            return _call("sendVoice", data, files={"voice": ("morning.ogg", f, "audio/ogg")})


def diagnose() -> dict:
    """Why aren't taps arriving? Shows webhook state and pending updates (never the token)."""
    me = _call("getMe")
    hook = _call("getWebhookInfo")
    url = hook.get("url") or ""
    return {"bot": "@" + me.get("username", "?"), "webhook_set": bool(url),
            "webhook_host": url.split("/")[2] if url.count("/") >= 2 else "",
            "pending_updates": hook.get("pending_update_count"), "last_error": hook.get("last_error_message")}
