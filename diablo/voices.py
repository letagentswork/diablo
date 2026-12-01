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
]
IDS = {v for v, _ in CHOICES}

SAMPLE = ("Stop answering customer messages by hand. This free AI agent replies in seconds, books the call, "
          "and took me ten minutes to set up. Comment AGENT and I'll send you the steps.")


def send_samples(arg: str = "") -> str:
    """Send each voice as a voice note (or only the ones named in arg). Returns the closing line."""
    want = [w for w in arg.lower().replace(",", " ").split() if w in IDS]
    now = current_voice()
    sent = 0
    for vid, desc in CHOICES:
        if want and vid not in want:
            continue
        mark = " (in use now)" if vid == now else ""
        try:
            telegram.send_voice(SAMPLE, caption=f"{vid}: {desc}{mark}", voice=vid,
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
