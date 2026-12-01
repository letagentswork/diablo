"""X (Twitter) API v2 text post (phase 2, off by default, NOT free).

Since Feb 2026 the X API is pay-per-use only (docs.x.com/x-api/getting-started/pricing): about $0.015 per
post and $0.20 per post that contains a URL; no free tier. That breaks the $0 rule, so this adapter stays
disabled and never puts a link in the text. Auth: OAuth 2.0 user token with tweet.write (X_ACCESS_TOKEN).
"""
from __future__ import annotations

import re
from pathlib import Path

from ...config import env
from .base import clip, request

NAME = "x"
LIMIT = 280
SECRETS = ["X_ACCESS_TOKEN"]
PAID = True


def missing() -> list[str]:
    return [] if env("X_ACCESS_TOKEN", required=False) else ["X_ACCESS_TOKEN"]


def post(video: Path | None, text: str, ctx: dict) -> dict:
    text = clip(re.sub(r"https?://\S+", "", text).strip(), LIMIT)   # a URL makes a post ~13x dearer
    data = request(NAME, "POST", "https://api.x.com/2/tweets", json={"text": text},
                   headers={"Authorization": f"Bearer {env('X_ACCESS_TOKEN')}"})["data"]
    return {"remote_id": data["id"], "url": f"https://x.com/i/web/status/{data['id']}", "kind": "text"}


def metrics(remote_id: str) -> dict:
    return {}   # reads are billed per post too; not worth it
