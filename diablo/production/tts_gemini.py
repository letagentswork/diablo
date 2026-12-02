"""Emotional voiceover with Gemini's speech models (free tier, the same GEMINI_API_KEY): style is directed in plain
words per line ("excited, fast", "a hushed reveal"), which Kokoro can't do. Kokoro stays the fallback.

speak(text, style, voice) -> (float32 numpy audio, sample_rate). The API returns 24 kHz 16-bit mono PCM.
"""
from __future__ import annotations

import base64
import logging
import os

import numpy as np
import requests

log = logging.getLogger("diablo.tts_gemini")
API = "https://generativelanguage.googleapis.com/v1beta"
MODELS = ["gemini-2.5-flash-preview-tts", "gemini-flash-latest-tts", "gemini-2.5-pro-preview-tts"]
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


def speak(text: str, style: str = "", voice: str = "Puck", models: list[str] | None = None) -> tuple[np.ndarray, int]:
    prompt = f"{style.strip().rstrip('.')}: {text}" if style else text
    body = {"contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}}
    last = None
    for model in models or MODELS:
        try:
            r = requests.post(f"{API}/models/{model}:generateContent", headers={"x-goog-api-key": _key()}, json=body, timeout=120)
            if r.status_code != 200:
                last = f"{model}: {r.status_code} {r.text[:160]}"
                continue
            part = r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]
            pcm = np.frombuffer(base64.b64decode(part["data"]), dtype="<i2").astype(np.float32) / 32768.0
            rate = int((part.get("mimeType", "").split("rate=") + ["24000"])[1].split(";")[0] or 24000)
            return pcm, rate
        except (requests.RequestException, KeyError, IndexError, ValueError) as e:
            last = f"{model}: {e}"
    raise RuntimeError(f"Gemini speech unavailable ({last})")
