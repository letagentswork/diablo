"""Voiceover with Kokoro (open-source TTS, runs on CPU, free) and word timings.

Word timings come from Whisper (faster-whisper) when it is installed; otherwise each scene's
words are spread over that scene's audio by length, which is close enough for captions.
"""
from __future__ import annotations

import logging
import re
from pathlib import Path

import numpy as np

from ..config import ROOT, settings

log = logging.getLogger("diablo.voice")

MODEL_URLS = {
    "kokoro-v1.0.int8.onnx": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/kokoro-v1.0.int8.onnx",
    "voices-v1.0.bin": "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/voices-v1.0.bin",
}
MODELS_DIR = ROOT / "models"
_kokoro = None
DEFAULT_STYLE = "Say this like a high-energy short-form creator: punchy, warm, real emotion, natural pauses"


def _ensure_models() -> tuple[Path, Path]:
    import requests

    p = settings()["production"]
    paths = []
    for name in (p["kokoro_model"], p["kokoro_voices"]):
        path = MODELS_DIR / name
        if not path.exists():
            log.info("Downloading %s (one time)", name)
            MODELS_DIR.mkdir(exist_ok=True)
            with requests.get(MODEL_URLS[name], stream=True, timeout=600) as r:
                r.raise_for_status()
                with open(path, "wb") as f:
                    for chunk in r.iter_content(1 << 20):
                        f.write(chunk)
        paths.append(path)
    return paths[0], paths[1]


def current_voice() -> str:
    """The reel voice: the owner's pick from /voices (kv reel_voice), else settings production.voice."""
    try:
        from ..db import connect, kv_get

        with connect() as db:
            picked = kv_get(db, "reel_voice")
        if picked:
            return picked
    except Exception:  # noqa: BLE001 - no memory (tests, first run): use the default
        pass
    return settings()["production"]["voice"]


def synthesize(text: str, voice: str | None = None, style: str = "") -> tuple[np.ndarray, int]:
    """voice "gemini:<Name>" = Gemini's expressive speech (style = how to say it, e.g. "excited, fast");
    anything else, or Gemini being down, = Kokoro."""
    global _kokoro
    voice = voice or current_voice()
    if voice.startswith("gemini:"):
        try:
            from .tts_gemini import speak

            return speak(text, style or DEFAULT_STYLE, voice.split(":", 1)[1])
        except Exception as e:  # noqa: BLE001 - never lose a reel to a busy speech model
            log.warning("Gemini voice failed (%s); using Kokoro", e)
            voice = settings()["production"]["voice"]
    if _kokoro is None:
        from kokoro_onnx import Kokoro

        model, voices = _ensure_models()
        _kokoro = Kokoro(str(model), str(voices))
    p = settings()["production"]
    lang = "en-gb" if (voice or current_voice())[:1] == "b" else "en-us"
    return _kokoro.create(text, voice=voice or current_voice(), speed=p["voice_speed"], lang=lang)


def words_of(text: str) -> list[str]:
    return re.findall(r"[\w'’$%.,!?:;-]+", text)


def spread_words(words: list[str], start: float, end: float) -> list[dict]:
    """Even-ish timing by word length (fallback when Whisper isn't available)."""
    weights = [max(2, len(re.sub(r"\W", "", w))) + 1 for w in words]
    total, t, out = sum(weights), start, []
    for w, wt in zip(words, weights):
        d = (end - start) * wt / total
        out.append({"word": w, "start": round(t, 3), "end": round(t + d, 3)})
        t += d
    return out


def load_16k(path) -> "np.ndarray":
    """Decode any audio/video file to 16 kHz mono float32 with ffmpeg, for faster-whisper."""
    import subprocess

    import numpy as np

    raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-ac", "1", "-ar", "16000",
                          "-f", "f32le", "-"], check=True, capture_output=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


_WHISPER = None


def whisper_words(wav_path: Path, offset: float) -> list[dict] | None:
    global _WHISPER
    try:
        from faster_whisper import WhisperModel
    except ImportError:
        return None
    try:
        if _WHISPER is None:  # load once per run, not once per scene
            _WHISPER = WhisperModel("base.en", device="cpu", compute_type="int8")
        model = _WHISPER
        segments, _ = model.transcribe(load_16k(wav_path), word_timestamps=True, language="en")
        return [{"word": w.word.strip(), "start": round(w.start + offset, 3), "end": round(w.end + offset, 3)}
                for s in segments for w in (s.words or []) if w.word.strip()]
    except Exception as e:
        log.info("Whisper timing failed (%s); using even spread", e)
        return None


def voice_scenes(scenes: list[dict], out_dir: Path, voice: str | None = None) -> dict:
    """Voice each scene, join them, return durations and word timings for the whole reel. One voice per reel:
    if Gemini drops out on any scene, the whole reel is redone in Kokoro (never a voice change halfway)."""
    import soundfile as sf

    voice = voice or current_voice()
    if voice.startswith("gemini:"):
        from .tts_gemini import speak, spent_today

        if spent_today():  # today's Gemini speech quota is gone: don't spend minutes on 429s, use Kokoro
            log.info("Gemini speech quota used up today; this reel uses Kokoro")
            return voice_scenes(scenes, out_dir, settings()["production"]["voice"])
        try:
            lines = [speak(s["narration"], s.get("delivery") or DEFAULT_STYLE, voice.split(":", 1)[1]) for s in scenes]
        except Exception as e:  # noqa: BLE001
            log.warning("Gemini voice failed (%s); this reel uses Kokoro", e)
            return voice_scenes(scenes, out_dir, settings()["production"]["voice"])
    else:
        lines = None

    out_dir.mkdir(parents=True, exist_ok=True)
    chunks, durations, words, t, sr = [], [], [], 0.0, 24000
    for i, scene in enumerate(scenes):
        audio, sr = lines[i] if lines else synthesize(scene["narration"], voice=voice)
        audio = np.concatenate([audio, np.zeros(int(sr * 0.12), dtype=audio.dtype)])  # breath between lines
        dur = len(audio) / sr
        part = out_dir / f"scene-{i:02d}.wav"
        sf.write(part, audio, sr)
        timed = whisper_words(part, t) or spread_words(words_of(scene["narration"]), t + 0.05, t + dur - 0.12)
        for w in timed:
            w["scene"] = i
        words += timed
        chunks.append(audio)
        durations.append(round(dur, 3))
        t += dur
    pad = np.zeros(int(sr * settings()["production"]["end_pad_seconds"]), dtype=chunks[0].dtype)
    full = out_dir / "voice.wav"
    sf.write(full, np.concatenate(chunks + [pad]), sr)
    return {"path": str(full), "durations": durations, "words": words, "total": round(t + len(pad) / sr, 3), "voice": voice}
