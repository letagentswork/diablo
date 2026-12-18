"""Music for the YouTube versions: YouTube Audio Library tracks ("Attribution not required") only, the owner's rule.

Instagram can't take licensed music through its posting API, so Instagram gets voice + sound effects only; the
YouTube copy (Shorts and Veyron's long videos) gets a music bed that dips under the voice.

Tracks never go in git (public repo). `add <folder>` encrypts each mp3 with the memory key and puts it on the media
release; the list (title + source, no audio) lives in kv `music_tracks`. At render time one track is fetched,
decrypted into a temp file and mixed in with ffmpeg.
"""
from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
import tempfile
from pathlib import Path

from ..config import ROOT
from ..db import connect, kv_get, kv_set

log = logging.getLogger("diablo.music")
STORE = ROOT / "renders" / "music"  # local path the encrypted copies map to on the media release
SOURCE = "YouTube Audio Library (attribution not required)"


def tracks() -> list[dict]:
    with connect() as db:
        return json.loads(kv_get(db, "music_tracks") or "[]")


def add(folder: str) -> list[str]:
    """Encrypt the owner's downloaded tracks and store them (run on his PC, where the memory key is)."""
    from .. import media, vault

    STORE.mkdir(parents=True, exist_ok=True)
    have = {t["file"] for t in tracks()}
    added = []
    for mp3 in sorted(Path(folder).glob("*.mp3")):
        enc = STORE / (mp3.stem.replace(" ", "_")[:60] + ".mp3.enc")
        enc.write_bytes(vault._key().encrypt(mp3.read_bytes()))
        if media.put(enc) and enc.name not in have:
            added.append(enc.name)
    with connect() as db:
        kv_set(db, "music_tracks", json.dumps(tracks() + [{"file": f, "title": f.split(".")[0].replace("_", " "),
                                                            "source": SOURCE} for f in added]))
    return added


def pick(seed: int) -> Path | None:
    """One track (rotating by seed), decrypted into a temp file. None when there are no tracks yet."""
    t = tracks()
    return _open(t[seed % len(t)]["file"]) if t else None


def _open(name: str) -> Path | None:
    from .. import media, vault

    enc = STORE / name
    if not media.restore(enc):
        log.warning("Music track %s not in the store", enc.name)
        return None
    out = Path(tempfile.mkdtemp(prefix="music-")) / "bed.mp3"
    out.write_bytes(vault.decrypt_bytes(enc.read_bytes()))
    return out


def add_bytes(data: bytes, title: str) -> int:
    """One track from the owner's Telegram (Countach's intake): encrypted onto the media release like `add`.
    Returns the library size (0 = the store refused it)."""
    from .. import media, vault

    STORE.mkdir(parents=True, exist_ok=True)
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", title).strip("_")[:60] or "track"
    enc = STORE / f"{stem}.mp3.enc"
    have = tracks()
    if any(t["file"] == enc.name for t in have):
        return len(have)
    enc.write_bytes(vault._key().encrypt(data))
    if not media.put(enc):
        return 0
    with connect() as db:
        kv_set(db, "music_tracks", json.dumps(have + [{"file": enc.name, "title": title[:80], "source": SOURCE}]))
    return len(have) + 1


# ---------------------------------------------------------------- beat sync (numpy only, no new dependency)
def analyze(y, sr: int) -> dict:
    """Tempo and beat times of a mono signal: spectral-flux onset envelope, then the comb (tempo + phase) that
    lines up with the most onsets. {"bpm", "beats" (s), "down" (index of the strongest of the first 4 beats)}."""
    import numpy as np

    hop, n = 256, 1024
    if len(y) < n * 4:
        return {"bpm": 0.0, "beats": [], "down": 0}
    frames = np.lib.stride_tricks.sliding_window_view(y, n)[::hop] * np.hanning(n)
    mag = np.log1p(np.abs(np.fft.rfft(frames, axis=1)))
    flux = np.maximum(0.0, np.diff(mag, axis=0))
    low = int(300 * n / sr) + 1  # kick + bass carry the beat; hi-hats sit between beats (tested: they won without this)

    def norm(e):
        return np.maximum((e - e.mean()) / (e.std() + 1e-9), 0.0)

    env = norm(flux[:, :low].sum(axis=1)) * 2 + norm(flux.sum(axis=1))
    fps = sr / hop
    best = (-1.0, 120.0, 0.0)
    for bpm in np.arange(70.0, 180.0, 0.25):
        period = fps * 60.0 / bpm
        k = np.arange(int((len(env) - 1) / period))
        if len(k) < 8:
            continue
        for ph in np.arange(0.0, period, 1.0):
            score = env[np.round(ph + k * period).astype(int)].mean() * (1 - 0.15 * abs(np.log2(bpm / 120.0)))
            if score > best[0]:
                best = (score, bpm, ph)
    _, bpm, ph = best
    period = fps * 60.0 / bpm
    idx = np.round(ph + np.arange(int((len(env) - 1) / period)) * period).astype(int)
    lag = n / sr - 0.007  # where a hit shows up in the flux, measured on click tracks (half a window was 40 ms early)
    beats = [round(float(i / fps + lag), 3) for i in idx]
    down = int(np.argmax([env[idx[m::4]].mean() for m in range(min(4, len(idx)))])) if len(idx) else 0
    return {"bpm": round(float(bpm), 2), "beats": beats, "down": down}


def beat_map(name: str, track: Path) -> dict:
    """analyze() of a stored track, cached in kv beatmap:<file> (a track never changes)."""
    import numpy as np

    with connect() as db:
        hit = kv_get(db, f"beatmap:{name}")
    if hit:
        return json.loads(hit)
    sr = 11025
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(track), "-t", "300", "-ac", "1", "-ar", str(sr),
                        "-f", "f32le", "-"], capture_output=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg could not decode {name}: {r.stderr[-200:]!r}")
    y = np.frombuffer(r.stdout, dtype=np.float32)
    out = {**analyze(y, sr), "seconds": round(len(y) / sr, 2)}
    with connect() as db:
        kv_set(db, f"beatmap:{name}", json.dumps(out))
    return out


def align(bm: dict, cuts: list[float], total: float) -> tuple[float, list[float]]:
    """Where in the track the reel starts: a downbeat on the first frame, and as many scene cuts as possible on a
    beat. Returns (offset seconds, beat times on the reel's clock)."""
    import numpy as np

    beats = np.array(bm.get("beats") or [])
    if not len(beats):
        return 0.0, []
    downs = beats[int(bm.get("down", 0))::4]
    fits = [d for d in downs if d + total <= bm.get("seconds", 0) + 0.05] or list(downs[:1])

    grid = np.sort(np.concatenate([beats, (beats[:-1] + beats[1:]) / 2]))  # cut sounds land on beats or half-beats

    def score(o: float) -> float:
        return float(sum(np.exp(-((np.abs(grid - (o + c)).min()) / 0.06) ** 2) for c in cuts[1:]))

    o = max(fits[:64], key=score)
    on_reel = [round(float(b - o), 3) for b in beats if o - 1e-6 <= b < o + total]
    return round(float(o), 3), on_reel


def plan(seed: int, cuts: list[float], total: float) -> dict | None:
    """Countach picks the bed BEFORE the render, so the picture can move on its beats. None = no tracks (or the
    track can't be read): the reel is made exactly as before."""
    t = tracks()
    if not t:
        return None
    name = t[seed % len(t)]["file"]
    track = _open(name)
    return _plan_track(name, track, t[seed % len(t)].get("title", name), cuts, total) if track else None


def demo_plan(cuts: list[float], total: float) -> dict:
    """PREVIEW ONLY (style-test topic word `beat`): a 104 BPM loop drawn by code, so the owner can hear the beat sync
    before the library has tracks. Never stored in the library, never in a posted reel."""
    import numpy as np
    import soundfile as sf

    sr, bpm = 44100, 104.0
    secs = total + 20
    y = np.zeros(int(sr * secs))
    beat = 60 / bpm

    def add(at, wave):
        i = int(at * sr)
        y[i:i + len(wave)] += wave[: max(0, len(y) - i)]

    k = np.arange(int(0.25 * sr)) / sr
    kick = np.sin(2 * np.pi * np.cumsum(50 + 100 * np.exp(-k * 30)) / sr) * np.exp(-k * 9)
    h = np.arange(int(0.05 * sr)) / sr
    hat = np.random.default_rng(3).standard_normal(len(h)) * np.exp(-h * 90) * 0.25
    for n, b in enumerate(np.arange(0.35, secs - 1, beat)):
        add(b, kick * (1.0 if n % 4 == 0 else 0.7))
        add(b + beat / 2, hat)
        if n % 4 == 0:
            f = (220, 174.6, 261.6, 196)[(n // 4) % 4]
            p = np.arange(int(beat * 4 * sr)) / sr
            add(b, 0.12 * (np.sin(2 * np.pi * f * p) + np.sin(2 * np.pi * f * 1.5 * p)) * np.exp(-p * 0.6))
    out = Path(tempfile.mkdtemp(prefix="music-")) / "demo.wav"
    sf.write(out, (y / np.abs(y).max() * 0.8).astype(np.float32), sr)
    return _plan_track(f"demo-beat-{int(secs)}", out, "test beat made by code (preview only)", cuts, total)


def _plan_track(name: str, track: Path, title: str, cuts: list[float], total: float) -> dict:
    try:
        bm = beat_map(name, track)
        offset, beats = align(bm, cuts, total)
    except Exception as e:  # noqa: BLE001 - beat sync is a bonus: the bed still plays from the top
        log.warning("Beat map of %s failed (%s): music without beat sync", name, e)
        offset, beats, bm = 0.0, [], {"bpm": 0}
    return {"file": name, "track": str(track), "offset": offset, "beats": beats, "bpm": bm.get("bpm", 0), "title": title}


def _seconds(video: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def plan_for(voiced: dict, seed: int, demo: bool = False) -> dict | None:
    """plan() from the voice timings (scene cuts = where each voiced scene starts). Never raises: no bed = as before."""
    cuts, t = [], 0.0
    for d in voiced.get("durations") or []:
        cuts.append(round(t, 3))
        t += d
    try:
        total = float(voiced.get("total") or t)
        return plan(seed, cuts or [0.0], total) or (demo_plan(cuts or [0.0], total) if demo else None)
    except Exception as e:  # noqa: BLE001
        log.warning("Music plan failed (%s): no bed", e)
        return None


def summary(bed: dict | None, mixed) -> dict | None:
    """What production_json keeps about the bed (Countach's weekly count reads it)."""
    if not bed:
        return None
    return {"title": bed.get("title"), "bpm": bed.get("bpm"), "beats": len(bed.get("beats") or []), "mixed": bool(mixed)}


def with_bed(video: Path, seed: int, level: float = 0.32, bed: dict | None = None) -> Path | None:
    """video.mp4 -> video-yt.mp4: the track loops under the sound, ducks while the voice speaks, fades out at the end,
    mastered to -14 LUFS. `bed` (from plan()) starts the track at its beat-matched offset. None (no YouTube copy;
    post the plain one) when there's no track or ffmpeg fails."""
    track = Path(bed["track"]) if bed and Path(bed["track"]).exists() else pick(seed)
    if not track:
        return None
    seek = ["-ss", f"{bed['offset']:.3f}"] if bed and bed.get("offset") else []
    out = video.with_name(video.stem + "-yt.mp4")
    end = max(1.0, _seconds(video) - 1.5)
    graph = (f"[1:a]volume={level},afade=t=in:d=0.8,afade=t=out:st={end:.2f}:d=1.5[m];"
             "[0:a]asplit=2[v][key];"
             "[m][key]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[ducked];"
             "[v][ducked]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
             "loudnorm=I=-14:TP=-1.0:LRA=11[a]")
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-stream_loop", "-1", *seek, "-i", str(track),
                        "-filter_complex", graph, "-map", "0:v", "-map", "[a]", "-c:v", "copy", "-c:a", "aac",
                        "-ar", "48000", "-b:a", "192k", "-shortest", str(out)], capture_output=True, text=True)
    track.unlink(missing_ok=True)
    if r.returncode or not out.exists():
        log.warning("Music mix failed: %s", (r.stderr or "")[-300:])
        return None
    return out


if __name__ == "__main__":  # python -m diablo.production.music add <folder>
    if len(sys.argv) == 3 and sys.argv[1] == "add":
        print("added:", add(sys.argv[2]))
    else:
        print("usage: python -m diablo.production.music add <folder with mp3s>")
