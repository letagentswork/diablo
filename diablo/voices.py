"""Reel voice picker: /voices sends short samples of the free Kokoro voices as Telegram voice notes, each with a
"Use this voice" button; the tap saves the pick (kv reel_voice) and every reel after that uses it."""
from __future__ import annotations

import logging

from . import telegram
from .db import connect, kv_set
from .production.voice import current_voice

log = logging.getLogger("diablo.voices")

# Kokoro v1.0 voices worth hearing for faceless tech reels (id, how it sounds)
CHOICES = [
    ("am_michael", "US male, warm and steady"),
    ("am_fenrir", "US male, deep and punchy"),
    ("am_puck", "US male, young and upbeat"),
    ("am_onyx", "US male, low and calm"),
    ("am_eric", "US male, clear presenter"),
    ("bm_george", "British male, confident narrator"),
    ("bm_fable", "British male, friendly storyteller"),
    ("af_heart", "US female, bright and natural"),
    ("af_bella", "US female, energetic"),
    ("af_nicole", "US female, soft and close (ASMR-ish)"),
    ("bf_emma", "British female, polished"),
    # Gemini speech (free key): real emotion, directed per line. Kokoro covers if Gemini is busy.
    ("gemini:Puck", "Gemini male, upbeat with real emotion"),
    ("gemini:Fenrir", "Gemini male, excitable and punchy"),
    ("gemini:Charon", "Gemini male, deep, cinematic storyteller"),
    ("gemini:Orus", "Gemini male, firm and confident"),
    ("gemini:Zephyr", "Gemini female, bright and lively"),
    ("gemini:Kore", "Gemini female, firm and clear"),
]
IDS = {v for v, _ in CHOICES}

SAMPLE = ("Stop answering customer messages by hand. This free AI agent replies in seconds, books the call, "
          "and took me ten minutes to set up. Comment AGENT and I'll send you the steps.")


def send_samples(arg: str = "") -> str:
    """Send each voice as a voice note (or only the ones named in arg). Returns the closing line."""
    words = arg.replace(",", " ").split()
    want = [v for v in IDS if v.lower() in {w.lower() for w in words}] or (
        [v for v, _ in CHOICES if v.startswith("gemini:")] if "gemini" in arg.lower() else [])
    now = current_voice()
    sent = 0
    for vid, desc in CHOICES:
        if want and vid not in want:
            continue
        mark = " (in use now)" if vid == now else ""
        try:
            audio = None
            if vid.startswith("gemini:"):  # straight from Gemini: a busy Gemini must not pass Kokoro off as it
                from .production.tts_gemini import speak
                from .production.voice import DEFAULT_STYLE

                audio = speak(SAMPLE, DEFAULT_STYLE, vid.split(":", 1)[1])
            telegram.send_voice(SAMPLE, caption=f"{vid}: {desc}{mark}", voice=vid, audio=audio,
                                buttons=[[("✅ Use this voice", f"vo:{vid}")]])
            sent += 1
        except Exception as e:  # noqa: BLE001 - one bad voice shouldn't stop the rest
            log.warning("Voice sample %s failed: %s", vid, e)
    if not sent:
        return "I couldn't make the voice samples just now. I'll try again if you send /voices."
    return f"🎙 {sent} voices above, same line each. Tap ✅ under the one you like; new reels use it from then on."


def pick(vid: str) -> str:
    if vid not in IDS:
        return "I don't know that voice. Send /voices to hear the options."
    with connect() as db:
        kv_set(db, "reel_voice", vid)
    desc = dict(CHOICES)[vid]
    return f"✅ Done. New reels will use {vid} ({desc}). Reels already made keep their old voice."
