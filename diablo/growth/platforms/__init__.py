"""Chiron's platform adapters, one module per platform (see base.py for the adapter contract)."""
from __future__ import annotations

import importlib
from types import ModuleType

ALL = ["facebook", "threads", "bluesky", "linkedin", "x", "reddit"]


def get(name: str) -> ModuleType:
    if name not in ALL:
        raise KeyError(f"unknown platform {name}")
    return importlib.import_module(f"{__name__}.{name}")
