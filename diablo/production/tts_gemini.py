"""Emotional voiceover with Gemini's speech models (free tier, the same GEMINI_API_KEY): style is directed in plain
words per line ("excited, fast", "a hushed reveal"), which Kokoro can't do. Kokoro stays the fallback.

speak(text, style, voice) -> (float32 numpy audio, sample_rate). The API returns 24 kHz 16-bit mono PCM.
"""
from __future__ import annotations

import base64
import logging
import os
import re
import time
from datetime import datetime, timezone

import numpy as np
import requests

from ..db import connect, kv_get, kv_set

log = logging.getLogger("diablo.tts_gemini")
API = "https://generativelanguage.googleapis.com/v1beta"
MODELS = ["gemini-2.5-flash-preview-tts", "gemini-flash-latest-tts", "gemini-2.5-pro-preview-tts"]
_listed: list[str] | None = None
VOICES = ["Puck", "Charon", "Kore", "Fenrir", "Aoede", "Orus", "Zephyr", "Leda"]  # Gemini's prebuilt voices


def _key() -> str:
    return os.environ.get("GEMINI_API_KEY", "")


def available_models() -> list[str]:
    """Speech models this key can use (names containing 'tts')."""
    try:
        r = requests.get(f"{API}/models", headers={"x-goog-api-key": _key()}, params={"pageSize": 200}, timeout=30)
        return [m["name"].split("/", 1)[1] for m in r.json().get("models", []) if "tts" in m.get("name", "")]
    except (requests.RequestException, ValueError, KeyError):
        return []


_PER_DAY = re.compile(r"per\s*day", re.I)  # quotaId "...RequestsPerDay..." / "requests per day"; per-minute 429s don't match


def _spent_key() -> str:
    return f"tts_spent:{datetime.now(timezone.utc).date().isoformat()}"


def spent_today() -> bool:
    """True once today's (UTC) Gemini speech quota is used up: skip Gemini until tomorrow."""
    try:
        with connect() as db:
            return bool(kv_get(db, _spent_key()))
    except Exception:  # noqa: BLE001 - no memory (first run): assume not spent
        return False


def _mark_spent() -> None:
    log.warning("Gemini speech daily quota is used up; Kokoro voices the rest of today")
    with connect() as db:
        kv_set(db, _spent_key(), "1")


def speak(text: str, style: str = "", voice: str = "Puck", models: list[str] | None = None,
          mark_spent: bool = True) -> tuple[np.ndarray, int]:
    if spent_today():
        raise RuntimeError("Gemini speech daily quota used up today")
    prompt = f"{style.strip().rstrip('.')}: {text}" if style else text
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    global _listed
    last = None
    if models is None:
        if _listed is None:
            _listed = [m for m in available_models() if m not in MODELS]
        models = MODELS + _listed  # retired names hand over to whatever speech models the key really has
    daily_out, transient = 0, False  # transient = a model that may answer later today (per-minute limit, 5xx, network)
    for model in models:
        try:
            r = None
            for wait in (0, 20):  # one patient retry on a per-minute limit
                time.sleep(wait)
                r = requests.post(f"{API}/models/{model}:generateContent", headers={"x-goog-api-key": _key()},
                                  json=body, timeout=120)
                if r.status_code != 429 or _PER_DAY.search(r.text or ""):
                    break  # a spent daily quota won't come back in 20 s
            if r.status_code == 429 and _PER_DAY.search(r.text or ""):
                daily_out += 1
                last = f"{model}: daily quota used up"
                continue
            if r.status_code != 200:
                transient |= r.status_code == 429 or r.status_code >= 500
                last = f"{model}: {r.status_code} {r.text[:160]}"
                continue
            part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
            pcm = np.frombuffer(base64.b64decode(part["data"]), dtype="<i2").astype(np.float32) / 32768.0
            rate = int((part.get("mimeType", "").split("rate=") + ["24000"])[1].split(";")[0] or 24000)
            return pcm, rate
        except (requests.RequestException, KeyError, IndexError, ValueError) as e:
            transient = True
            last = f"{model}: {e}"
    if daily_out and not transient and mark_spent:  # the daily quota is spent and no other model is merely busy
        _mark_spent()
    raise RuntimeError(f"Gemini speech unavailable ({last})")
