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
    from .. import media, vault

    t = tracks()
    if not t:
        return None
    enc = STORE / t[seed % len(t)]["file"]
    if not media.restore(enc):
        log.warning("Music track %s not in the store", enc.name)
        return None
    out = Path(tempfile.mkdtemp(prefix="music-")) / "bed.mp3"
    out.write_bytes(vault.decrypt_bytes(enc.read_bytes()))
    return out


def _seconds(video: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(video)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def with_bed(video: Path, seed: int, level: float = 0.32) -> Path | None:
    """video.mp4 -> video-yt.mp4: the track loops under the sound, ducks while the voice speaks, fades out at the end,
    mastered to -14 LUFS. None (no YouTube copy; post the plain one) when there's no track or ffmpeg fails."""
    track = pick(seed)
    if not track:
        return None
    out = video.with_name(video.stem + "-yt.mp4")
    end = max(1.0, _seconds(video) - 1.5)
    graph = (f"[1:a]volume={level},afade=t=in:d=0.8,afade=t=out:st={end:.2f}:d=1.5[m];"
             "[0:a]asplit=2[v][key];"
             "[m][key]sidechaincompress=threshold=0.02:ratio=10:attack=15:release=350[ducked];"
             "[v][ducked]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,"
             "loudnorm=I=-14:TP=-1.0:LRA=11[a]")
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-i", str(video), "-stream_loop", "-1", "-i", str(track),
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
