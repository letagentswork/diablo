"""Is this email real before anyone writes to it? reacherhq/check-if-email-exists (MIT) when it can run, else a free
shallow check.

Reacher's full check talks to the mail server over SMTP port 25, which most clouds (GitHub's runners included) block;
then only syntax, mail servers (MX, via DNS over HTTPS) and throwaway domains are checked: "risky" means "don't know".
"""
from __future__ import annotations

import json
import logging
import re
import shutil
import subprocess

import requests

log = logging.getLogger("diablo.emailcheck")
IMAGE = "reacherhq/backend:latest"
SYNTAX = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
THROWAWAY = {"mailinator.com", "10minutemail.com", "guerrillamail.com", "tempmail.com", "yopmail.com", "trashmail.com",
             "getnada.com", "dispostable.com", "sharklasers.com", "temp-mail.org"}


def _mx(domain: str) -> list[str]:
    try:
        r = requests.get("https://dns.google/resolve", params={"name": domain, "type": "MX"}, timeout=15)
        return [a["data"] for a in r.json().get("Answer", []) if a.get("type") == 15]
    except (requests.RequestException, ValueError):
        return []


def _reacher(email: str) -> dict | None:
    if not shutil.which("docker"):
        return None
    try:
        r = subprocess.run(["docker", "run", "--rm", "--entrypoint", "/check_if_email_exists", IMAGE, email],
                           capture_output=True, text=True, timeout=90)
        out = json.loads(r.stdout or "{}")
        return out if out.get("is_reachable") else None
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None


def check(email: str) -> dict:
    """{"email", "verdict": safe|risky|invalid, "why"}."""
    email = (email or "").strip()
    if not SYNTAX.match(email):
        return {"email": email, "verdict": "invalid", "why": "not an email address"}
    domain = email.split("@", 1)[1].lower()
    if domain in THROWAWAY:
        return {"email": email, "verdict": "invalid", "why": "throwaway mailbox"}
    full = _reacher(email)
    if full and full.get("is_reachable") in ("safe", "invalid"):
        return {"email": email, "verdict": full["is_reachable"], "why": "checked with the mail server"}
    if not _mx(domain):
        return {"email": email, "verdict": "invalid", "why": f"{domain} has no mail server"}
    return {"email": email, "verdict": "risky", "why": "the domain takes mail; the mailbox itself couldn't be checked"}
