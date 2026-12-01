"""Loads settings.yaml and .env into one place."""
from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
GUIDES_DIR = ROOT / "guides"
ENV_FILE = ROOT / ".env"


@lru_cache(maxsize=1)
def settings() -> dict:
    load_dotenv(ENV_FILE)
    with open(ROOT / "config" / "settings.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


def env(name: str, required: bool = True) -> str | None:
    load_dotenv(ENV_FILE)
    # Strip stray spaces, newlines and quotes picked up when pasting secrets.
    value = (os.getenv(name) or "").strip().strip('"').strip("'") or None
    if required and not value:
        raise RuntimeError(
            f"{name} is not set. Add it to {ENV_FILE} (see .env.example)."
        )
    return value


def set_env_values(values: dict[str, str]) -> None:
    """Write or update keys in .env without touching the others."""
    lines = ENV_FILE.read_text(encoding="utf-8").splitlines() if ENV_FILE.exists() else []
    remaining = dict(values)
    out = []
    for line in lines:
        key = line.split("=", 1)[0].strip()
        if key in remaining:
            out.append(f"{key}={remaining.pop(key)}")
        else:
            out.append(line)
    out.extend(f"{k}={v}" for k, v in remaining.items())
    ENV_FILE.write_text("\n".join(out) + "\n", encoding="utf-8")
    for k, v in values.items():
        os.environ[k] = v
