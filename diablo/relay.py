"""Instant Telegram taps through a free Cloudflare Worker ("diablo-tg").

Without it, Diablo reads Telegram only on its 2-hour check. With it:
1. Telegram sends every tap/message to the Worker at once (webhook).
2. The Worker checks it's from the owner, answers "Got it" right away, keeps a copy in Cloudflare KV
   (7 days) and starts the short "Diablo tap" GitHub workflow with the update attached.
3. Every Diablo run (tap, hourly, daily) reads pending updates from the Worker, so nothing is lost even if
   GitHub skips a queued run.

Setup is one job: `python -m diablo relay-setup` (Actions -> Diablo manual -> relay-setup). It needs the
secrets CLOUDFLARE_ACCOUNT_ID, CLOUDFLARE_API_TOKEN (Workers Scripts + Workers KV: Edit) and RELAY_GH_TOKEN
(GitHub fine-grained token, this repo, Actions: Read and write). `relay-off` switches back to polling.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import socket
import time
from pathlib import Path

import requests

from . import db
from .config import env

log = logging.getLogger("diablo.relay")
NAME = "diablo-tg"
CF = "https://api.cloudflare.com/client/v4"
REPO = "letagentswork/diablo"

WORKER_DIR = Path(__file__).resolve().parent / "worker"


def worker_js() -> str:
    """The Worker's code (diablo/worker/worker.js) with the HQ page (diablo/worker/hq.html) baked in."""
    js = (WORKER_DIR / "worker.js").read_text(encoding="utf-8")
    html = (WORKER_DIR / "hq.html").read_text(encoding="utf-8")
    return js.replace('"__HQ_HTML__"', json.dumps(html))


def secret() -> str:
    """Shared secret for Telegram -> Worker and Diablo -> Worker, derived from the bot token (no extra secret)."""
    return hmac.new(env("TELEGRAM_BOT_TOKEN").encode(), b"diablo-relay", hashlib.sha256).hexdigest()[:48]


def url() -> str | None:
    """The Worker's address: saved by setup, else settings telegram.relay_url ('off' after relay-off)."""
    with db.connect() as conn:
        saved = db.kv_get(conn, "tg_relay_url") or ""
    if saved == "off":
        return None
    return saved or _settings_url()


def _settings_url() -> str | None:
    from .config import settings

    return ((settings().get("telegram") or {}).get("relay_url") or "").strip() or None


def fetch(after: int, bot: str = "main") -> list[dict]:
    """Updates the Worker is holding for that bot with update_id >= after. [] when the relay isn't set up or
    can't be reached."""
    base = url()
    if not base:
        return []
    try:
        r = requests.get(f"{base}/updates", params={"after": after, **({} if bot == "main" else {"bot": bot})}, timeout=20,
                         headers={"authorization": f"Bearer {secret()}"})
        r.raise_for_status()
        data = r.json()
        if data.get("last_error"):
            log.warning("Relay could not start the tap workflow: %s", data["last_error"][:200])
        return data.get("updates") or []
    except Exception as e:  # noqa: BLE001 - fall back to whatever Telegram/the dispatch gave us
        log.warning("Relay fetch failed: %s", e)
        return []


# ---------------------------------------------------------------- setup (runs on GitHub Actions)

def _cf(method: str, path: str, **kw):
    r = requests.request(method, CF + path, headers={"Authorization": f"Bearer {env('CLOUDFLARE_API_TOKEN')}"},
                         timeout=60, **kw)
    data = r.json() if r.content else {}
    if not data.get("success", r.ok):
        errs = "; ".join(f"{e.get('code')}: {e.get('message')}" for e in data.get("errors", [])) or r.text[:300]
        raise RuntimeError(f"Cloudflare {method} {path} failed: {errs}")
    return data.get("result")


def _upload(acc: str, meta: dict, files: dict) -> None:
    _cf("PUT", f"/accounts/{acc}/workers/scripts/{NAME}", files={
        "metadata": (None, json.dumps(meta), "application/json"), "worker.js": files["worker.js"]})


def _post(path: str, payload, timeout: int = 30, method: str = "POST", **kw) -> dict:
    base = url()
    if not base:
        raise RuntimeError("relay is off")
    r = requests.request(method, f"{base}{path}", timeout=timeout,
                         headers={"authorization": f"Bearer {secret()}", **kw.pop("headers", {})},
                         **({"json": payload} if payload is not None else {}), **kw)
    r.raise_for_status()
    return r.json()


def push_brief() -> bool:
    """End of every run: give the Worker (Diablo's chat brain + HQ page) the latest company picture."""
    if not url():
        return False
    try:
        from . import pa, website_agency

        data = _post("/brief", {"brief": pa.brief(), "office": pa.office(), "demos": website_agency.demo_ids()})
        with db.connect() as conn:
            db.kv_set(conn, "hq_link", data.get("link", ""))
            if data.get("title"):  # he renamed himself in chat; keep GitHub-side messages in step
                db.kv_set(conn, "owner_title", data["title"])
            if isinstance(data.get("notes"), list):  # what he told Diablo to remember: every brain follows it
                db.kv_set(conn, "owner_notes", json.dumps(data["notes"][-30:]))
            if isinstance(data.get("key"), dict):  # the instant-tap key's health (keys.tick warns before it ends)
                db.kv_set(conn, "relay_key", json.dumps(data["key"]))
            if isinstance(data.get("chat"), list):  # the chat so far: agents and the variety check can see it
                db.kv_set(conn, "owner_chat", json.dumps(data["chat"][-40:], ensure_ascii=False))
        if isinstance(data.get("seen"), dict):  # leads who opened their demo site (outside the block above: own connection)
            website_agency.opened(data["seen"])
        return True
    except Exception as e:  # noqa: BLE001 - never break a run over this
        log.warning("Brief push failed: %s", e)
        return False


def chat(text: str) -> dict | None:
    """Free text that reached a GitHub run (e.g. a transcribed voice note): the Worker's brain answers.
    Returns its decision ({"reply", "action"}), or None when the Worker can't be reached."""
    try:
        return _post("/chat", {"text": text}, timeout=100)
    except Exception as e:  # noqa: BLE001
        log.warning("Relay chat failed: %s", e)
        return None


def push_world() -> bool:
    """Upload the 3D Tempest world (hq-world/built/index.html) for /hq/world."""
    from .config import ROOT

    page = ROOT / "hq-world" / "built" / "index.html"
    if not page.exists() or not url():
        return False
    try:
        _post("/asset", None, timeout=120, method="PUT", params={"name": "world"},
              data=page.read_bytes(), headers={"content-type": "text/html"})
        return True
    except Exception as e:  # noqa: BLE001
        log.warning("World upload failed: %s", e)
        return False


def setup() -> dict:
    acc = env("CLOUDFLARE_ACCOUNT_ID")
    gh = env("RELAY_GH_TOKEN", required=False)
    # 1. KV namespace for pending updates (also proves the Cloudflare key can do this)
    spaces = _cf("GET", f"/accounts/{acc}/storage/kv/namespaces", params={"per_page": 100}) or []
    ns = next((s["id"] for s in spaces if s.get("title") == NAME), None)
    if not ns:
        ns = _cf("POST", f"/accounts/{acc}/storage/kv/namespaces", json={"title": NAME})["id"]
    if not gh:
        raise RuntimeError("Cloudflare key works. Now add the GitHub secret RELAY_GH_TOKEN (see the setup guide).")
    # 2. the Worker with its bindings
    meta = {"main_module": "worker.js", "compatibility_date": "2026-11-01", "bindings": [
        {"type": "kv_namespace", "name": "TG", "namespace_id": ns},
        {"type": "secret_text", "name": "BOT_TOKEN", "text": env("TELEGRAM_BOT_TOKEN")},
        {"type": "secret_text", "name": "RELAY_SECRET", "text": secret()},
        {"type": "secret_text", "name": "GH_TOKEN", "text": gh},
        {"type": "plain_text", "name": "CHAT_ID", "text": str(env("TELEGRAM_CHAT_ID"))},
        {"type": "plain_text", "name": "REPO", "text": REPO},
    ]}
    for bot in ("studio", "sales"):  # the Studio and Sales chats (owner, 21 Dec): webhooks at /tg/<bot>
        tok = env(f"TELEGRAM_{bot.upper()}_TOKEN", required=False)
        if tok:
            meta["bindings"].append({"type": "secret_text", "name": f"BOT_TOKEN_{bot.upper()}", "text": tok})
    if env("GEMINI_API_KEY", required=False):  # the PA's brain (Flash-Lite); Workers AI is its backup
        meta["bindings"].append({"type": "secret_text", "name": "GEMINI_KEY", "text": env("GEMINI_API_KEY")})
    files = {"metadata": None, "worker.js": ("worker.js", worker_js(), "application/javascript+module")}
    try:
        _upload(acc, {**meta, "bindings": meta["bindings"] + [{"type": "ai", "name": "AI"}]}, files)
    except RuntimeError as e:  # older Cloudflare keys can't bind Workers AI: run without the backup brain
        log.warning("Workers AI binding refused (%s); deploying without it", e)
        _upload(acc, meta, files)
    # heartbeat: every 30 min the Worker checks that GitHub runs are still reporting
    _cf("PUT", f"/accounts/{acc}/workers/scripts/{NAME}/schedules", json=[{"cron": "*/30 * * * *"}])
    # 3. public workers.dev address
    try:
        sub = (_cf("GET", f"/accounts/{acc}/workers/subdomain") or {}).get("subdomain")
    except RuntimeError:
        sub = None
    if not sub:
        sub = _cf("PUT", f"/accounts/{acc}/workers/subdomain", json={"subdomain": "letagentswork"})["subdomain"]
    _cf("POST", f"/accounts/{acc}/workers/scripts/{NAME}/subdomain", json={"enabled": True})
    base = f"https://{NAME}.{sub}.workers.dev"
    log.info("Relay address: %s", base)
    with db.connect() as conn:
        db.kv_set(conn, "tg_relay_pending", base)
    # 4. point Telegram at it. A brand-new workers.dev address can take minutes to go live, so wait for it;
    #    if it still isn't live, the 2-hourly run finishes the job (ensure()) with no action from the owner.
    if not _connect(base, wait_s=300):
        return {"relay": base, "status": "waiting: the Cloudflare address isn't live yet; the next run finishes it"}
    return {"relay": base, "status": "on", "bots": hook_bots(base), **finish_pa(base)}


def hook_bots(base: str) -> dict:
    """Point the Studio and Sales bots (when their secrets exist) at the Worker too."""
    out = {}
    for bot in ("studio", "sales"):
        tok = env(f"TELEGRAM_{bot.upper()}_TOKEN", required=False)
        if not tok:
            continue
        try:
            r = requests.post(f"https://api.telegram.org/bot{tok}/setWebhook", timeout=30,
                              json={"url": f"{base}/tg/{bot}", "secret_token": secret(),
                                    "allowed_updates": ["message", "callback_query"], "drop_pending_updates": False})
            out[bot] = bool((r.json() if r.content else {}).get("ok"))
        except requests.RequestException:
            out[bot] = False
    return out


def finish_pa(base: str) -> dict:
    """PA extras once the Worker is live: brief + 3D world uploaded, HQ as the chat's menu button."""
    out = {"brief": push_brief(), "world": push_world()}
    r = requests.post(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/setChatMenuButton", timeout=30,
                      json={"chat_id": int(env("TELEGRAM_CHAT_ID")),
                            "menu_button": {"type": "web_app", "text": "Tempest HQ", "web_app": {"url": f"{base}/hq"}}})
    out["menu_button"] = bool((r.json() if r.content else {}).get("ok"))
    return out


def _host_live(base: str) -> bool:
    try:
        socket.getaddrinfo(base.split("//", 1)[1].split("/", 1)[0], 443)
        return True
    except OSError:
        return False


def _connect(base: str, wait_s: int = 0) -> bool:
    """Set Telegram's webhook to the Worker once its address resolves. True when it's on."""
    end = time.time() + wait_s
    while True:
        if _host_live(base):
            try:
                r = requests.post(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/setWebhook", timeout=30,
                                  json={"url": f"{base}/tg", "secret_token": secret(),
                                        "allowed_updates": ["message", "callback_query"], "drop_pending_updates": False})
                body = r.json() if r.content else {}
            except requests.RequestException as e:  # a dropped connection: try again on the next loop
                body = {"description": str(e)}
            if body.get("ok"):
                with db.connect() as conn:
                    db.kv_set(conn, "tg_relay_url", base)
                    db.kv_set(conn, "tg_relay_pending", "")
                return True
            log.warning("Telegram setWebhook not accepted yet: %s", str(body.get("description"))[:200])
        if time.time() >= end:
            return False
        time.sleep(20)


def ensure() -> bool:
    """Finish a relay setup that was waiting for Cloudflare's address. Cheap no-op otherwise.
    Returns True only when it just switched instant taps on."""
    with db.connect() as conn:
        pending = db.kv_get(conn, "tg_relay_pending") or ""
    if not pending or url():
        return False
    try:
        return _connect(pending)
    except Exception as e:  # noqa: BLE001 - never break the run over this
        log.warning("Relay finish failed: %s", e)
        return False


def off() -> dict:
    requests.post(f"https://api.telegram.org/bot{env('TELEGRAM_BOT_TOKEN')}/deleteWebhook", timeout=30)
    with db.connect() as conn:
        db.kv_set(conn, "tg_relay_url", "off")
    return {"relay": "off (back to polling)"}
