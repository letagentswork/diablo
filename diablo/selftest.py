"""Once a week Diablo walks a pretend client through his real code, from first card to won (owner's list no. 50).

run() starts a second Python with an empty memory in a temp folder, no keys and a guard (seal()) that Python itself
enforces: no network, no other programs, no file or database outside that folder. What normally leaves the house
(Telegram, email, Instagram, the brains) is replaced there by a notebook the steps read. Every name is invented.
tick(): one evening line when all is well; else a job for the engineer and a message naming the step."""
from __future__ import annotations

import json
import logging
import os
import site
import subprocess
import sys
import tempfile
import traceback
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import db
from .config import DATA_DIR, ROOT

log = logging.getLogger("diablo.selftest")
TIMEOUT = 180
KEEP_ENV = ("PATH", "SYSTEMROOT", "LANG", "LC_ALL", "LD_LIBRARY_PATH")  # everything else, every key too, stays outside
IST = timezone(timedelta(hours=5, minutes=30))


# ---------------------------------------------------------------- inside the sealed copy

class Sealed(PermissionError):
    """The test tried to reach something real."""


def seal(folder: Path) -> None:
    """From here on this Python can't go online, start programs, or open a database or write a file outside `folder`.
    An audit hook can't be removed again, so this only ever runs in the copy that run() starts."""
    folder = folder.resolve()

    def inside(path) -> bool:
        if isinstance(path, int) or str(path) in (os.devnull, ":memory:"):
            return True
        path = os.fsdecode(path)
        return not path.startswith("file:") and Path(os.path.realpath(path)).is_relative_to(folder)

    def guard(event: str, args: tuple) -> None:
        if event in ("socket.connect", "socket.getaddrinfo", "socket.gethostbyname", "socket.sendto", "subprocess.Popen",
                     "os.system", "os.exec", "os.posix_spawn", "os.startfile"):
            raise Sealed(event)
        if event in ("sqlite3.connect", "os.remove", "os.rmdir", "os.truncate") and not inside(args[0]):
            raise Sealed(event)
        if event == "os.rename" and not (inside(args[0]) and inside(args[1])):  # os.replace too
            raise Sealed(event)
        if event == "open":
            path, mode, how = args
            writes = any(c in mode for c in "wax+") if mode else bool((how or 0) & (os.O_WRONLY | os.O_RDWR | os.O_CREAT))
            if writes and not inside(path):
                raise Sealed("write")

    sys.dont_write_bytecode = True
    sys.addaudithook(guard)


class Phone:
    """The pretend phone, mailbox and Instagram: what Diablo sent, and the owner's taps on it."""

    def __init__(self):
        self.messages: list[dict] = []
        self.mails: list = []
        self.posts: list[str] = []
        self.updates: list[dict] = []
        self.n = 0

    def telegram(self, method, data=None, files=None, bot="main") -> dict | list:
        if method == "getUpdates":
            out, self.updates = self.updates, []
            return out
        if method.startswith("send"):
            self.messages.append(data or {})
        return {"message_id": len(self.messages)}

    def brain(self, prompt: str, **_) -> str:
        if '"declined"' in prompt:
            return json.dumps({"declined": False, "message": "Happy to help! We set up a simple page and a WhatsApp button "
                                                             "for you. Shall I show you a quick demo this week?"})
        if "answered a cold email" in prompt:
            return json.dumps({"text": "Thank you for writing back. Would tomorrow at 11 or Friday at 4 suit you for a "
                                       "15-minute call?"})
        raise RuntimeError("no brain in the self-test")

    def buttons(self) -> list[str]:
        return [b.get("callback_data") or "" for m in self.messages if m.get("reply_markup")
                for row in json.loads(m["reply_markup"]).get("inline_keyboard", []) for b in row]

    def act(self, update: dict) -> str:
        """His tap or message, through the same door as a real one. Returns what Diablo answered."""
        from . import ceo, telegram

        self.n += 1
        self.updates = [{"update_id": self.n, **update}]
        before = len(self.messages)
        for a in telegram.poll():
            ceo.handle_action(a, [])
        said = "\n".join(str(m.get("text") or m.get("caption") or "") for m in self.messages[before:])
        need("That didn't work" not in said and "didn’t work" not in said, "the tap failed")
        return said

    def tap(self, start: str) -> str:
        """Tap the newest button whose code starts with this; it must really have been shown."""
        code = next((c for c in reversed(self.buttons()) if c.startswith(start)), "")
        need(code, f"no {start} button was shown")
        return self.act({"callback_query": {"id": "1", "from": {"id": 1}, "data": code, "message": {"message_id": self.n}}})

    def write(self, text: str) -> str:
        return self.act({"message": {"chat": {"id": 1}, "text": text}})


def need(ok, why: str) -> None:
    if not ok:
        raise AssertionError(why)


# Each chain yields the name of the step that comes next; an error before the next yield is that step's.

def lead_chain(ph: Phone, folder: Path):
    from . import outreach
    from .client_room import NEGATIVE, PRICE

    def stage() -> str:
        with db.connect() as c:
            return c.execute("SELECT stage FROM leads WHERE agent=?", (outreach.AGENT,)).fetchone()[0]

    yield "a new lead reaches the queue"
    with db.connect() as c:
        db.kv_set(c, "agency_lead:selftest", json.dumps({
            "name": "Blue Kettle Test Cafe", "city": "Testpur", "phone": "+91 90000 00001", "category": "cafe", "score": 60,
            "website": "https://bluekettle.example.com", "link": "https://maps.example.com/1", "status": "new",
            "why": "invented for the self-test"}))
    need([x["name"] for x in outreach.pool()] == ["Blue Kettle Test Cafe"], "the lead is not in the queue")

    yield "its card with the WhatsApp message"
    card = ph.write("/lead")
    need("Blue Kettle" in card and "wa.me/919000000001" in str(ph.messages[-1].get("reply_markup")), "no card with a WhatsApp button")
    first = outreach.message(outreach.pool()[0])
    need(not PRICE.search(first.replace("share pricing", "")) and not NEGATIVE.search(first), "a price or a review in the first message")

    yield "tapping Sent"
    ph.tap("lead:sent:")
    need(stage() == "contacted" and not outreach.pool(), "Sent was not logged, or the lead came back")

    yield "the follow-up on day 3"
    later = (datetime.now(IST) + timedelta(days=4)).replace(hour=11, minute=0)
    need(not outreach.next_follow_up().startswith("🔁 Follow") and "lead:fu:" not in " ".join(ph.buttons()), "a follow-up came too early")
    outreach.tick(later.astimezone(timezone.utc))
    ph.tap("lead:fu:")

    yield "their reply gets an answer"
    ph.tap("lead:replied:")
    said = ph.write("/lead reply:Blue Kettle Test Cafe said: yes, tell me more")
    need("quick demo this week" in said and stage() == "replied", "no answer was drafted")

    yield "the client is won"
    ph.tap("lead:won:")
    need(stage() == "won", "the win was not logged")


def email_chain(ph: Phone, folder: Path):
    from email.message import EmailMessage

    from . import coldmail as cm

    monday = (datetime.now(IST) + timedelta(days=(7 - datetime.now(IST).weekday()))).replace(hour=11, minute=0)

    def send(when) -> int:
        return cm.send_due(when, sleep=lambda s: None)

    def person(n: str) -> dict:
        body = (f"Hi Test{n} Works team, we saw that you deliver tiles across the south. At Offdefault, we build ordering "
                "pages that save your team time. Would a 15-minute call next week be useful?")
        return cm.save({"id": f"selftest{n}", "co": "offdefault", "email": f"hello@test{n}.example.com", "dom": f"test{n}.example.com",
                        "site": f"https://test{n}.example.com", "name": "", "role": "", "business": f"Test{n} Works",
                        "why_them": "invented", "why_buy": "invented", "score": 8, "subject": "ordering pages for your tiles",
                        "body": body, "follow1": "Just following up on my note. Would a short call this week be useful to you?",
                        "follow2": "Last note from me. If this is useful later, just reply here any time. All the best!",
                        "status": "new", "found": monday.date().isoformat(), "sent": []})

    def reply(n: str, text: str) -> str:
        m = EmailMessage()
        m["From"], m["Subject"], m["Message-ID"] = f"hello@test{n}.example.com", "Re: ordering pages", f"<{n}@example.com>"
        m.set_content(text)
        return cm.handle_mail("offdefault", m)

    yield "a cold email waits for the owner"
    person("one")
    need(send(monday) == 0 and not ph.mails, "an email went out without approval")

    yield "approving the email"
    ph.write("/mail review offdefault")
    ph.tap("cm:ok:")
    need(cm.get("selftestone")["status"] == "approved", "the approval was not saved")

    yield "the approved email goes out once"
    need(send(monday - timedelta(days=1)) == 0, "an email went out on a Sunday")
    need(send(monday) == 1 and send(monday) == 0 and len(ph.mails) == 1, "it was not sent exactly once")
    need(ph.mails[0]["To"] == "hello@testone.example.com" and cm.OPT_OUT[:20] in ph.mails[0].get_content(), "wrong address or no way to say no")

    yield "the email follow-up on day 3"
    need(send(monday + timedelta(days=3)) == 1 and ph.mails[1]["Subject"].startswith("Re: "), "no follow-up")

    yield "their email reply gets a drafted answer"
    need(reply("one", "Yes, please tell me more.") == "reply" and "Friday at 4" in cm.get("selftestone")["draft"], "no draft")
    need(len(ph.mails) == 2, "an answer went out without a tap")

    yield "sending that answer"
    ph.tap("cm:send:")
    need(len(ph.mails) == 3 and send(monday + timedelta(days=7)) == 0, "the answer or the stop after a reply failed")

    yield "a no by email is respected"
    person("two")
    ph.write("/mail review offdefault")
    ph.tap("cm:ok:")
    need(send(monday + timedelta(days=7)) == 1 and reply("two", "Please unsubscribe me.") == "optout", "the no was not understood")
    need(cm.stopped("hello@testtwo.example.com") and send(monday + timedelta(days=10)) == 0, "they were emailed again")


def reel_chain(ph: Phone, folder: Path):
    from . import ceo
    from .agents import planner

    today = datetime.now(IST).date()
    evening = datetime.now(IST).replace(hour=21, minute=0)  # reels go out between the post time and 23:00 (pick.may_post)
    ceo._local_now = lambda: evening  # this process only: run() starts the steps in a sealed one of their own

    def slot(day) -> None:
        with db.connect() as c:
            c.execute("UPDATE calendar SET date=? WHERE reel_id=1", (day.isoformat(),))

    yield "a reel waits for the owner"
    video = folder / "reel.mp4"
    video.write_bytes(b"not a real video")
    with db.connect() as c:
        planner.ensure_tables(c)
        c.execute("INSERT INTO reels (id, status, keyword, script_json, video_path, created_at, updated_at) VALUES "
                  "(1, 'rendered', 'TEST', ?, ?, ?, ?)", (json.dumps({"title": "Self-test", "hook": "Self-test", "caption": "Self-test",
                                                                      "hashtags": []}), str(video), db.now(), db.now()))
        c.execute("INSERT INTO calendar (date, slot_time, format, reel_id) VALUES (?, '10:00', 'reel', 1)", (today.isoformat(),))
    slot(today - timedelta(days=1))
    ceo.send_for_approval(1)
    need(ceo._post_due_reel() is None and not ph.posts, "a reel was posted without approval")

    yield "approving the reel"
    slot(today + timedelta(days=1))
    ph.tap("approve:")
    need(ceo._post_due_reel() is None and not ph.posts, "it was posted before its time")

    yield "the reel is posted once, on time"
    slot(today - timedelta(days=1))
    need(ceo._post_due_reel() == "selftest-post", "it was not posted")
    with db.connect() as c:
        c.execute("DELETE FROM kv WHERE key='last_post_at'")  # not the pause between reels: the reel itself must be done
        status = c.execute("SELECT status FROM reels WHERE id=1").fetchone()[0]
    need(status == "posted" and ceo._post_due_reel(force=True) is None and ph.posts == [str(video)], "it was posted twice")


CHAINS = (lead_chain, email_chain, reel_chain)


def sealed_off(folder: Path) -> None:
    """The guard really guards, before anything else runs. The paths don't exist, so even without it nothing is made."""
    import socket
    import sqlite3

    real = DATA_DIR / "no-such-folder"
    for what in (lambda: sqlite3.connect(real / "x.db"), lambda: sqlite3.connect(f"file:{real / 'x.db'}?mode=ro", uri=True),
                 lambda: open(real / "x.tmp", "w"), lambda: os.remove(real / "x.tmp"), lambda: os.rename(real / "x", real / "y"),
                 lambda: socket.create_connection(("192.0.2.1", 9), timeout=1), lambda: subprocess.run([sys.executable, "-V"])):
        try:
            what()
        except Sealed:
            continue
        except (OSError, sqlite3.Error):
            pass
        raise AssertionError("the self-test is not sealed off")
    need(db.DB_PATH.is_relative_to(folder), "the self-test has the wrong memory")


def child() -> dict:
    """Everything, in the sealed copy. Returns {"ok": [step], "failed": [{"step", "why", "at"}]}."""
    folder = Path(tempfile.gettempdir()).resolve()  # run() points it at a folder of its own
    need(os.environ.get("DIABLO_SELFTEST") == "1", "only run() may start this")
    from . import coldmail, config, emailcheck, llm, relay, telegram
    from .publish import guides, instagram

    config.ENV_FILE = folder / "none.env"
    db.DB_PATH = folder / "selftest.db"
    seal(folder)
    ph, ok, failed = Phone(), [], []
    telegram._call_bot = ph.telegram
    relay._settings_url = lambda: None
    llm.ask = ph.brain
    coldmail._send_smtp = lambda box, msg: ph.mails.append(msg)
    emailcheck._mx = lambda dom: ["mx.google.com"]
    guides.url_for = lambda reel_id: "https://guides.example.com/1"
    instagram.recent_post = lambda *a, **k: None
    instagram.publish_reel = lambda path, *a, **k: ph.posts.append(path) or "selftest-post"
    os.environ.update(TELEGRAM_BOT_TOKEN="0:selftest", TELEGRAM_CHAT_ID="1", COLD_MAIL_OFFDEFAULT="diablo@example.com|none")

    def sealing(ph, folder):
        yield "the test is sealed off"
        sealed_off(folder)

    for chain in (sealing, *CHAINS):
        steps, step = chain(ph, folder), ""
        try:
            for step in steps:
                ok.append(step)
        except Exception as e:  # noqa: BLE001 - that is what we are here for
            ok = [s for s in ok if s != step]
            here = [f for f in traceback.extract_tb(e.__traceback__) if Path(f.filename).is_relative_to(ROOT)]
            failed.append({"step": step or f"starting {chain.__name__}", "why": f"{type(e).__name__}: {e}"[:200],
                           "at": ", ".join(f"{Path(f.filename).name}:{f.lineno}" for f in here[-3:])})
            if chain is sealing:
                break
    return {"ok": ok, "failed": failed}


# ---------------------------------------------------------------- outside

def run(code: str = "from diablo import selftest; selftest.main()") -> dict:
    """Run the whole test in its sealed copy. Touches nothing of ours."""
    with tempfile.TemporaryDirectory(prefix="diablo-selftest-", ignore_cleanup_errors=True) as tmp:
        env = {k: os.environ[k] for k in KEEP_ENV if k in os.environ}
        env.update(DIABLO_SELFTEST="1", TMPDIR=tmp, TEMP=tmp, TMP=tmp, HOME=tmp, USERPROFILE=tmp, PYTHONPATH=str(ROOT), PYTHONUTF8="1",
                   PYTHONDONTWRITEBYTECODE="1", PYTHONUSERBASE=site.getuserbase())
        try:
            p = subprocess.run([sys.executable, "-c", code], cwd=tmp, env=env, capture_output=True, text=True,
                               encoding="utf-8", timeout=TIMEOUT)
            return json.loads(p.stdout.strip().splitlines()[-1])
        except subprocess.TimeoutExpired:
            why = f"not finished after {TIMEOUT} seconds"
        except (ValueError, IndexError):  # it never got to its last line
            why = (p.stderr.strip().splitlines() or ["no result"])[-1][:200]
    return {"ok": [], "failed": [{"step": "starting the self-test", "why": why, "at": "selftest.py"}]}


def main() -> None:
    print(json.dumps(child()))


def tick(now: datetime | None = None) -> list[str]:
    """Once a week."""
    from . import digest, engineer, fmt, telegram

    week = (now or datetime.now(timezone.utc)).strftime("%G-W%V")
    with db.connect() as conn:
        if db.kv_get(conn, "selftest_week") == week:
            return []
        db.kv_set(conn, "selftest_week", week)
    out = run()
    if not out["failed"]:
        digest.note("evening", f"🧪 Self-test: all {len(out['ok'])} steps work", key="selftest")
        return [f"Self-test: all {len(out['ok'])} steps work"]
    engineer.queue("The weekly self-test fails: " + "; ".join(f["step"] for f in out["failed"]), "selftest",
                   "\n".join(f"{f['step']}: {f['why']} (at {f['at']})" for f in out["failed"])
                   + "\nReproduce: python -m diablo.selftest. The steps are in diablo/selftest.py; fix the real code, and change "
                   "the test only if the behaviour was changed on purpose.")
    names = "\n".join(f"• {fmt.esc(f['step'])}" for f in out["failed"])
    telegram.send(fmt.Html(f"🧪 <b>My weekly self-test found a problem</b>\nThis step doesn't work:\n{names}\n"
                           f"{len(out['ok'])} other steps work. My engineer is on it, you don't need to do anything."))
    return [f"Self-test: {len(out['failed'])} failed, {len(out['ok'])} work"]


if __name__ == "__main__":
    print(json.dumps(run(), indent=1))
