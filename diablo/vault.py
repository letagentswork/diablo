"""Diablo's memory, locked. The repo is public, so data/diablo.db is only ever committed encrypted, as
data/diablo.db.enc (Fernet: AES-128-CBC + HMAC), with the DIABLO_DB_KEY secret.

Workflows:  python -m diablo.vault open    (start of a run: .enc -> data/diablo.db)
            python -m diablo.vault seal    (end of a run: data/diablo.db -> .enc, only when it really changed)
Git merge driver (two runs saving at once):  python -m diablo.vault merge %O %A %B
    decrypts all three, merges row by row with diablo.dbmerge, encrypts the result into %A.
On the owner's PC the key lives in ~/.diablo/db.key (or the DIABLO_DB_KEY env var).
"""
from __future__ import annotations

import os
import sys
import tempfile
import zlib
from pathlib import Path

from cryptography.fernet import Fernet, InvalidToken

from .config import DATA_DIR

PLAIN = DATA_DIR / "diablo.db"
SEALED = DATA_DIR / "diablo.db.enc"
LOCAL_KEY = Path.home() / ".diablo" / "db.key"
PACKED = b"DZ1"  # memory compressed before encryption (about 4x smaller commits)


def _key() -> Fernet:
    key = os.environ.get("DIABLO_DB_KEY", "").strip()
    if not key and LOCAL_KEY.exists():
        key = LOCAL_KEY.read_text(encoding="utf-8").strip()
    if not key:
        raise SystemExit("DIABLO_DB_KEY is missing: Diablo's memory stays locked")
    return Fernet(key.encode())


def decrypt_bytes(data: bytes) -> bytes:
    plain = _key().decrypt(data) if data else b""
    return zlib.decompress(plain[len(PACKED):]) if plain.startswith(PACKED) else plain


def encrypt_bytes(plain: bytes) -> bytes:
    return _key().encrypt(PACKED + zlib.compress(plain, 9))


def open_(src: Path = SEALED, dst: Path = PLAIN) -> bool:
    if not src.exists():
        return False
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(decrypt_bytes(src.read_bytes()))
    return True


def seal(src: Path = PLAIN, dst: Path = SEALED) -> bool:
    """Encrypt the memory. Leaves the old file alone when nothing changed (so no empty commits)."""
    if not src.exists():
        return False
    plain = src.read_bytes()
    if dst.exists():
        try:
            if decrypt_bytes(dst.read_bytes()) == plain:
                return False
        except InvalidToken:
            pass
    dst.write_bytes(encrypt_bytes(plain))
    return True


def merge(base: str, cur: str, other: str) -> int:
    from . import dbmerge

    with tempfile.TemporaryDirectory() as tmp:
        paths = []
        for name, p in (("o", base), ("a", cur), ("b", other)):
            out = Path(tmp) / f"{name}.db"
            raw = Path(p).read_bytes() if Path(p).exists() else b""
            out.write_bytes(decrypt_bytes(raw) if raw else b"")
            paths.append(out)
        print("diablo.db merged:", dbmerge.merge(*map(str, paths)), file=sys.stderr)
        Path(cur).write_bytes(encrypt_bytes(paths[1].read_bytes()))
    return 0


def main(argv: list[str]) -> int:
    cmd = argv[0] if argv else ""
    if cmd == "open":
        print("memory opened" if open_() else "no sealed memory yet")
    elif cmd == "seal":
        print("memory sealed" if seal() else "memory unchanged")
    elif cmd == "merge" and len(argv) == 4:
        return merge(*argv[1:])
    elif cmd == "newkey":
        print(Fernet.generate_key().decode())
    else:
        print("usage: python -m diablo.vault open|seal|merge O A B|newkey", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
