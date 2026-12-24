"""Countach: beat-matched music and the sound kit."""
import json

import numpy as np

from diablo.agents import countach
from diablo.db import connect, kv_set
from diablo.production import motion, music

SR = 11025


def _clicks(bpm: float, start: float, secs: float) -> np.ndarray:
    y = np.random.default_rng(1).normal(0, 0.01, int(SR * secs)).astype(np.float32)
    t = np.arange(int(0.03 * SR)) / SR
    for b in np.arange(start, secs - 0.1, 60 / bpm):
        i = int(b * SR)
        y[i:i + len(t)] += (np.sin(2 * np.pi * 1000 * t) * np.exp(-t * 80)).astype(np.float32)
    return y


def test_beats_are_found_within_half_a_frame():
    for bpm, start in [(120, 0.3), (96, 1.1), (140, 0.05)]:
        got = music.analyze(_clicks(bpm, start, 30), SR)
        assert abs(got["bpm"] - bpm) < 0.5
        truth = np.arange(start, 30, 60 / bpm)
        assert max(min(abs(truth - b)) for b in got["beats"][1:]) < 0.02


def test_alignment_puts_a_downbeat_first_and_cuts_on_beats():
    bm = {"beats": [0.3 + k * 0.5 for k in range(80)], "down": 1, "seconds": 40}
    offset, beats = music.align(bm, [0, 2.0, 4.0, 7.5], 10)
    assert offset in [0.3 + k * 0.5 for k in range(1, 80, 4)]
    assert beats[0] == 0 and all(0 <= b < 10 for b in beats)
    assert music.align({"beats": []}, [0], 10) == (0.0, [])


def test_no_tracks_means_no_plan_and_the_reel_is_made_as_before():
    assert music.plan_for({"durations": [2.0, 3.0], "total": 5.0}, 7) is None
    assert music.summary(None, None) is None


def test_beat_grid_rides_in_the_props(tmp_path):
    scenes = [{"section": "hook", "voiceover": "one two", "on_screen_text": "One", "visual": {"type": "title"}}]
    v = {"durations": [1.0], "total": 1.0, "words": [], "audio": str(tmp_path / "a.wav")}
    assert motion.build_props({"scenes": scenes, "music_beats": [0.0, 0.5]}, v, "K", "a.wav")["music_beats"] == [0.0, 0.5]
    assert motion.build_props({"scenes": scenes}, v, "K", "a.wav")["music_beats"] == []


def test_new_sounds_are_audible_and_never_clip():
    for name, wave in motion.sfx_extra().items():
        assert np.abs(wave).max() <= 0.86, name
        assert np.sqrt((wave ** 2).mean()) > 0.05, name


def test_music_files_are_told_apart_from_voice_notes():
    assert countach.is_music({"audio": {"file_id": "x", "mime_type": "audio/mpeg"}})
    assert countach.is_music({"document": {"file_id": "x", "file_name": "Lofi Beat.MP3"}})
    assert not countach.is_music({"voice": {"file_id": "x", "mime_type": "audio/ogg"}})
    assert not countach.is_music({"audio": {"file_id": "x", "mime_type": "audio/ogg"}})  # a recording: transcribe it
    assert not countach.is_music({"document": {"file_id": "x", "mime_type": "image/png"}})


def test_intake_stores_the_track_and_says_how_many(monkeypatch, tmp_path):
    from cryptography.fernet import Fernet

    from diablo import media, telegram

    monkeypatch.setenv("DIABLO_DB_KEY", Fernet.generate_key().decode())  # a throwaway key: never the real one
    monkeypatch.setattr(music, "STORE", tmp_path / "music")
    monkeypatch.setattr(media, "put", lambda p: True)
    monkeypatch.setattr(telegram, "download", lambda fid, dest: (dest.write_bytes(b"ID3fake"), dest)[1])
    out = countach.intake({"audio": {"file_id": "f", "mime_type": "audio/mpeg", "performer": "Artist", "title": "Song"}})
    assert "Artist - Song" in out and "1 track" in out
    assert [t["title"] for t in music.tracks()] == ["Artist - Song"]
    countach.intake({"audio": {"file_id": "f", "mime_type": "audio/mpeg", "performer": "Artist", "title": "Song"}})
    assert len(music.tracks()) == 1  # the same track twice is stored once
    assert "20 MB" in countach.intake({"audio": {"file_id": "g", "file_size": 30 * 2 ** 20}})


def test_empty_library_asks_at_most_every_three_days(monkeypatch):
    from diablo import telegram

    sent = []
    monkeypatch.setattr(telegram, "send", lambda t, **k: sent.append(t))
    assert countach.tick() and len(sent) == 1
    assert countach.tick() == [] and len(sent) == 1
    with connect() as db:
        kv_set(db, "music_tracks", json.dumps([{"file": "a.mp3.enc", "title": "A"}]))
    assert countach.tick() == []
    assert "1 music track" in countach.morning()
    assert {h["check"] for h in countach.health()} == {"Countach: ffmpeg", "Countach: music library"}


def test_countach_is_on_the_team():
    from diablo import team

    assert team.AGENTS["countach"] == "diablo.agents.countach"
