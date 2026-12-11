#!/usr/bin/env python3
"""Generate SFX kit for the hyperframes project (pop.wav + whoosh.wav)."""
import numpy as np
import soundfile as sf
from pathlib import Path

def generate_sfx(output_dir: Path):
    output_dir.mkdir(parents=True, exist_ok=True)
    sr = 44100

    # Pop sound - short, percussive
    t = np.linspace(0, 0.09, int(sr * 0.09), endpoint=False)
    freq = 950 * np.exp(-t * 18) + 220
    pop = np.sin(2 * np.pi * np.cumsum(freq) / sr) * np.exp(-t * 38)
    sf.write(output_dir / "pop.wav", (pop * 0.8).astype(np.float32), sr)

    # Whoosh sound - longer, airy
    n = int(sr * 0.42)
    rng = np.random.default_rng(7)
    noise = rng.standard_normal(n)
    k = 60
    smooth = np.convolve(noise, np.ones(k) / k, mode="same")  # low-passed noise
    env = np.sin(np.linspace(0, np.pi, n)) ** 2
    whoosh = (smooth * env * 2.2).clip(-1, 1).astype(np.float32)
    sf.write(output_dir / "whoosh.wav", whoosh, sr)

    print(f"Generated SFX in {output_dir}")
    print(f"  pop.wav: {(output_dir / 'pop.wav').stat().st_size} bytes")
    print(f"  whoosh.wav: {(output_dir / 'whoosh.wav').stat().st_size} bytes")

if __name__ == "__main__":
    generate_sfx(Path(__file__).parent / "assets" / "audio")