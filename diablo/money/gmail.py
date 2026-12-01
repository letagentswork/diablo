"""Send plain-text email from the owner's Gmail (Gmail API, free). Shared by Testarossa and Carrera.

Auth reuses the owner's Google OAuth token from diablo.publish.youtube.google_access_token(); it needs the
https://www.googleapis.com/auth/gmail.send scope (owner re-runs `python youtube_auth.py` once).
"""
from __future__ import annotations

import base64
import re
from email.message import EmailMessage

import requests

SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"
SCOPE = "https://www.googleapis.com/auth/gmail.send"
_EMAIL = re.compile(r"^[^@\s<>,;]+@[^@\s<>,;]+\.[^@\s<>,;]+$")


class GmailError(RuntimeError):
    def __init__(self, status: int, message: str):
        super().__init__(f"Gmail {status}: {message}")
        self.status = status
        self.scope_missing = status == 403 and ("scope" in message.lower() or "insufficient" in message.lower())


def valid_email(addr: str | None) -> bool:
    return bool(addr) and bool(_EMAIL.match(addr.strip()))


def build_raw(to: str, subject: str, body: str, reply_to: str | None = None) -> str:
    """RFC 822 message -> base64url string for the Gmail API `raw` field (Gmail fills From)."""
    if not valid_email(to):
        raise ValueError(f"not an email address: {to!r}")
    msg = EmailMessage()
    msg["To"] = to.strip()
    msg["Subject"] = " ".join((subject or "").split())  # no header injection via newlines
    if reply_to and valid_email(reply_to):
        msg["Reply-To"] = reply_to.strip()
    msg.set_content(body or "")
    return base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")


def send_gmail(to: str, subject: str, body: str, reply_to: str | None = None,
               thread_id: str | None = None) -> dict:
    """Send one email. Returns {"id", "threadId"}. Raises GmailError on API errors."""
    from ..publish import youtube

    payload = {"raw": build_raw(to, subject, body, reply_to=reply_to)}
    if thread_id:
        payload["threadId"] = thread_id
    r = requests.post(SEND_URL, json=payload, timeout=30,
                      headers={"Authorization": f"Bearer {youtube.google_access_token()}"})
    if r.status_code >= 400:
        try:
            message = (r.json().get("error") or {}).get("message") or r.text
        except ValueError:
            message = r.text
        raise GmailError(r.status_code, str(message)[:300])
    data = r.json()
    return {"id": data.get("id"), "threadId": data.get("threadId")}


# ---------------------------------------------------------------- reading (needs gmail.readonly)

LIST_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages"
READ_SCOPE = "https://www.googleapis.com/auth/gmail.readonly"


def _get(url: str, params: dict | None = None) -> dict:
    from ..publish import youtube

    r = requests.get(url, params=params or {}, timeout=30,
                     headers={"Authorization": f"Bearer {youtube.google_access_token()}"})
    if r.status_code >= 400:
        try:
            message = (r.json().get("error") or {}).get("message") or r.text
        except ValueError:
            message = r.text
        raise GmailError(r.status_code, str(message)[:300])
    return r.json()


def search(query: str, limit: int = 25) -> list[str]:
    """Message ids matching a Gmail search, newest first."""
    data = _get(LIST_URL, {"q": query, "maxResults": max(1, min(limit, 100))})
    return [m["id"] for m in data.get("messages", [])]


def _walk_text(part: dict) -> list[str]:
    out = []
    mime = part.get("mimeType", "")
    body = (part.get("body") or {}).get("data")
    if body and mime in ("text/plain", "text/html"):
        try:
            txt = base64.urlsafe_b64decode(body + "=" * (-len(body) % 4)).decode("utf-8", "replace")
        except (ValueError, TypeError):
            txt = ""
        if mime == "text/html":
            # keep hrefs as plain URLs, drop the rest of the markup
            txt = re.sub(r"(?is)<(script|style).*?</\1>", " ", txt)
            txt = re.sub(r'(?i)href\s*=\s*["\']([^"\']+)["\']', r" \1 ", txt)
            txt = re.sub(r"<[^>]+>", " ", txt).replace("&amp;", "&")
        out.append(txt)
    for p in part.get("parts") or []:
        out += _walk_text(p)
    return out


def read(msg_id: str) -> dict:
    """{id, from, subject, date, snippet, text} for one message."""
    m = _get(f"{LIST_URL}/{msg_id}", {"format": "full"})
    headers = {h.get("name", "").lower(): h.get("value", "") for h in (m.get("payload") or {}).get("headers", [])}
    return {"id": m.get("id", msg_id), "from": headers.get("from", ""), "subject": headers.get("subject", ""),
            "date": headers.get("date", ""), "snippet": m.get("snippet", ""),
            "text": "\n".join(_walk_text(m.get("payload") or {}))[:20000]}
