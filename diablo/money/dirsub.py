"""Testarossa's directory submission tracker: fills free directories' submit forms with Offdefault's details
(Playwright, imported only when it runs; not in requirements, the workflow installs it) and logs a timestamp
per directory in kv `testarossa.dirsub.<slug>`. Public listings -> the owner taps first (ledger approval)."""
from __future__ import annotations

import json
import logging
import re

from .. import db
from ..config import settings
from . import ledger
from . import testarossa as T

log = logging.getLogger("diablo.dirsub")

# Overridable in settings `testarossa.directories` (list of name + url).
DIRECTORIES = [
    dict(name="BetaList", url="https://betalist.com/submit"),
    dict(name="Startup Stash", url="https://startupstash.com/add-listing/"),
]
OK_WORDS = re.compile(r"thank|submitted|received|pending review|success", re.I)
FIELDS = (  # input name/placeholder substring -> detail key (order matters)
    ("email", "email"), ("url", "url"), ("website", "url"), ("link", "url"), ("tagline", "tagline"),
    ("description", "description"), ("about", "description"), ("name", "name"), ("title", "name"),
)
SKIP_TYPES = ("hidden", "submit", "checkbox", "radio", "password")


def directories() -> list[dict]:
    return ((settings() or {}).get("testarossa") or {}).get("directories") or DIRECTORIES


def details() -> dict:
    cfg = T._cfg()
    lines = cfg.get("offer_lines") or []
    return dict(name="Offdefault", url=cfg.get("website") or "https://www.offdefault.in",
                email=cfg.get("contact_email") or "", tagline=lines[0] if lines else "AI agents and app development",
                description=". ".join(lines) or "AI agents and app development")


def slug(d: dict) -> str:
    return re.sub(r"[^a-z0-9]+", "-", d["name"].lower()).strip("-")


def value_for(hint: str, info: dict) -> str:
    h = hint.lower()
    return next((info[k] for needle, k in FIELDS if needle in h), "")


def log_result(d: dict, ok: bool, note: str = "") -> None:
    T._kv_set(f"dirsub.{slug(d)}", dict(name=d["name"], ok=ok, at=db.now(), note=note[:120]))


def submitted(d: dict) -> bool:
    try:
        return bool(json.loads(T._kv(f"dirsub.{slug(d)}") or "{}").get("ok"))
    except ValueError:
        return False


def pending() -> list[dict]:
    return [d for d in directories() if not submitted(d)]


def submit_one(page, d: dict, info: dict) -> bool:
    page.goto(d["url"], timeout=30000)
    for el in page.query_selector_all("input:visible, textarea:visible"):
        if (el.get_attribute("type") or "text") in SKIP_TYPES:
            continue
        hint = " ".join(filter(None, (el.get_attribute(a) for a in ("name", "placeholder", "id", "type"))))
        if v := value_for(hint, info):
            el.fill(v)
    btn = page.query_selector("button[type=submit], input[type=submit]")
    if not btn:
        return False
    btn.click()
    page.wait_for_timeout(3000)
    return bool(OK_WORDS.search(page.inner_text("body")))


def run(limit: int = 5) -> dict:
    """Submit to up to `limit` directories not yet done. One failure never stops the rest."""
    todo = pending()[:limit]
    if not todo:
        return dict(done=0, left=0)
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        return dict(done=0, left=len(todo), error="playwright not installed")
    info, done = details(), 0
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for d in todo:
            try:
                ok = submit_one(browser.new_page(), d, info)
                log_result(d, ok, "" if ok else "no confirmation seen")
            except Exception as e:  # noqa: BLE001 - a bad directory must not stop the others
                ok = False
                log_result(d, False, type(e).__name__)
            done += ok
        browser.close()
    return dict(done=done, left=len(pending()))


def queue() -> str:
    """Ask the owner once per batch of untouched directories."""
    todo = pending()
    names = ", ".join(d["name"] for d in todo)
    if not todo:
        return "nothing"
    if T._kv("dirsub.queued") == names:
        return "pending"
    ledger.queue_approval(T.AGENT, "testarossa.dirsub_run", f"Submit Offdefault to {len(todo)} free directories",
                          detail=names, payload={})
    T._kv_set("dirsub.queued", names)
    return "queued"


@ledger.register_action("testarossa.dirsub_run")
def _act_run(payload: dict) -> None:
    run()
