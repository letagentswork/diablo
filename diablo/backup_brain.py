"""Backup brain: FreeLLMAPI (MIT, github.com/tashfeenahmed/freellmapi) running beside a GitHub Actions job.

FreeLLMAPI puts many providers' free tiers behind one OpenAI-style endpoint and switches models by itself when
one is rate-limited. Diablo's llm.ask() uses it for the team's agents first (so the Gemini quota stays free for
reels) and for everything when Gemini is rate-limited.

Owner setup: one secret, FREELLMAPI_KEYS, one provider key per line, e.g.
    groq=gsk_...
    cerebras=csk-...
    openrouter=sk-or-...
Your Gemini key is deliberately NOT added, so the backup never eats the reels' quota.
Nothing happens when the secret is empty. The container lives only as long as the job.
"""
from __future__ import annotations

import json
import logging
import os
import secrets
import subprocess
import tempfile
import time

import requests

log = logging.getLogger("diablo.backup_brain")

IMAGE = "ghcr.io/tashfeenahmed/freellmapi:latest"
PORT = 3001
BASE = f"http://127.0.0.1:{PORT}"
SKIP = {"google", "gemini"}  # keep the reels' Gemini quota out of the shared pool


def parse_keys(text: str) -> list[dict]:
    keys = []
    for n, line in enumerate((text or "").splitlines()):
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        platform, key = (p.strip() for p in line.split("=", 1))
        platform = platform.lower()
        if platform and key and platform not in SKIP:
            keys.append({"platform": platform, "key": key, "label": f"diablo-{n}"})
    return keys


def export_hf_token(keys: list[dict]) -> None:
    """Export Hugging Face token as HF_TOKEN for direct API calls and FreeLLMAPI."""
    for k in keys:
        if k["platform"] == "huggingface" and not os.environ.get("HF_TOKEN"):
            _github_env("HF_TOKEN", k["key"])
            break


def _github_env(name: str, value: str) -> None:
    print(f"::add-mask::{value}")
    path = os.environ.get("GITHUB_ENV")
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(f"{name}={value}\n")
    os.environ[name] = value


def cloudflare() -> dict:
    """No FreeLLMAPI keys yet: use Diablo's own Worker (Cloudflare Workers AI, free tier) as the backup brain."""
    from . import relay

    base = relay.url()
    if not base or not os.environ.get("TELEGRAM_BOT_TOKEN"):
        return {"backup_brain": "off (add the FREELLMAPI_KEYS secret, or switch the relay on)"}
    _github_env("LLM_FALLBACK_URL", f"{base}/v1")
    _github_env("LLM_FALLBACK_KEY", relay.secret())
    return {"backup_brain": "on (Cloudflare Workers AI via the relay; add FREELLMAPI_KEYS for more models)"}


def up(wait_s: int = 120) -> dict:
    keys = parse_keys(os.environ.get("FREELLMAPI_KEYS", ""))
    from .llm import DIRECT

    # Export HF_TOKEN for direct Hugging Face Inference API calls
    export_hf_token(keys)

    for k in keys:  # the same keys, also called directly (llm "direct:<provider>"): one router down != all down
        if k["platform"] in DIRECT and not os.environ.get(f"FREE_KEY_{k['platform'].upper()}"):
            _github_env(f"FREE_KEY_{k['platform'].upper()}", k["key"])
    if not keys:
        return cloudflare()
    email, password = "diablo@localhost.invalid", secrets.token_urlsafe(24)
    print(f"::add-mask::{password}")
    config = {"admin": {"email": email, "password": password}, "keys": keys, "routing": {"strategy": "balanced"}}
    with tempfile.NamedTemporaryFile("w", suffix=".env", delete=False) as f:
        f.write(f"ENCRYPTION_KEY={secrets.token_hex(32)}\nNODE_ENV=production\nPORT={PORT}\n"
                f"FREEAPI_CONFIG_JSON={json.dumps(config)}\n")
        env_file = f.name
    try:
        subprocess.run(["docker", "run", "-d", "--name", "freellmapi", "--env-file", env_file,
                        "-p", f"127.0.0.1:{PORT}:{PORT}", IMAGE], check=True, capture_output=True, timeout=300)
    finally:
        os.unlink(env_file)
    end = time.time() + wait_s
    while time.time() < end:
        try:
            if requests.get(f"{BASE}/api/ping", timeout=5).ok:
                break
        except requests.RequestException:
            pass
        time.sleep(3)
    else:
        return {"backup_brain": "failed: FreeLLMAPI did not start"}
    r = requests.post(f"{BASE}/api/auth/login", json={"email": email, "password": password}, timeout=20)
    token = (r.json() if r.ok else {}).get("token")
    if not token:
        return {"backup_brain": f"failed: login {r.status_code}"}
    r = requests.get(f"{BASE}/api/settings/api-key", headers={"Authorization": f"Bearer {token}"}, timeout=20)
    api_key = (r.json() if r.ok else {}).get("apiKey")
    if not api_key:
        return {"backup_brain": f"failed: unified key {r.status_code}"}
    warm = _warm_up(api_key)
    _github_env("LLM_FALLBACK_URL", f"{BASE}/v1")
    _github_env("LLM_FALLBACK_KEY", api_key)
    return {"backup_brain": "on" if warm else "on (models still loading)", "providers": sorted({k["platform"] for k in keys})}


def _warm_up(api_key: str, wait_s: int = 120) -> bool:
    """A fresh FreeLLMAPI needs a moment to load its model catalogue; until then 'auto' is 'not found'
    (that made the engineer's first coder call fail). Wait until both API formats answer."""
    end = time.time() + wait_s
    while time.time() < end:
        try:
            a = requests.post(f"{BASE}/v1/messages", timeout=60,
                              headers={"x-api-key": api_key, "Authorization": f"Bearer {api_key}",
                                       "anthropic-version": "2023-06-01"},
                              json={"model": "auto", "max_tokens": 5, "messages": [{"role": "user", "content": "ping"}]})
            if a.ok:
                return True
        except requests.RequestException:
            pass
        time.sleep(5)
    return False
