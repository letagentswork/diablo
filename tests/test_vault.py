"""Diablo's memory is only committed encrypted; merges still keep both runs' rows."""
import sqlite3

import pytest
from cryptography.fernet import Fernet

from diablo import vault


@pytest.fixture(autouse=True)
def key(monkeypatch):
    monkeypatch.setenv("DIABLO_DB_KEY", Fernet.generate_key().decode())


def _db(path, rows):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT)")
    c.executemany("INSERT OR REPLACE INTO kv VALUES (?, ?)", rows)
    c.commit()
    c.close()


def test_seal_open_roundtrip_and_no_change_no_rewrite(tmp_path):
    plain, sealed = tmp_path / "d.db", tmp_path / "d.db.enc"
    _db(plain, [("a", "secret lead")])
    assert vault.seal(plain, sealed)
    assert b"secret lead" not in sealed.read_bytes()
    before = sealed.read_bytes()
    assert not vault.seal(plain, sealed) and sealed.read_bytes() == before  # unchanged: no new commit
    out = tmp_path / "o.db"
    assert vault.open_(sealed, out) and out.read_bytes() == plain.read_bytes()


def test_merge_driver_keeps_both_sides(tmp_path):
    files = {}
    for name, rows in (("base", [("x", "1")]), ("cur", [("x", "1"), ("a", "A")]), ("other", [("x", "1"), ("b", "B")])):
        _db(tmp_path / f"{name}.db", rows)
        vault.seal(tmp_path / f"{name}.db", tmp_path / f"{name}.enc")
        files[name] = str(tmp_path / f"{name}.enc")
    assert vault.merge(files["base"], files["cur"], files["other"]) == 0
    vault.open_(tmp_path / "cur.enc", tmp_path / "merged.db")
    got = dict(sqlite3.connect(tmp_path / "merged.db").execute("SELECT key, value FROM kv").fetchall())
    assert got == {"x": "1", "a": "A", "b": "B"}


def test_missing_key_refuses(monkeypatch, tmp_path):
    monkeypatch.delenv("DIABLO_DB_KEY")
    monkeypatch.setattr(vault, "LOCAL_KEY", tmp_path / "nope")
    with pytest.raises(SystemExit):
        vault._key()


def test_new_saves_are_packed_and_old_ones_still_merge(tmp_path):
    big = [(f"k{i}", "the same words again " * 20) for i in range(300)]
    _db(tmp_path / "a.db", big)
    vault.seal(tmp_path / "a.db", tmp_path / "a.enc")
    raw = (tmp_path / "a.db").read_bytes()
    assert (tmp_path / "a.enc").stat().st_size < len(raw) / 4
    (tmp_path / "old.enc").write_bytes(vault._key().encrypt(raw))  # saved before packing existed
    _db(tmp_path / "b.db", [*big, ("new", "1")])
    vault.seal(tmp_path / "b.db", tmp_path / "b.enc")
    assert vault.merge(str(tmp_path / "old.enc"), str(tmp_path / "old.enc"), str(tmp_path / "b.enc")) == 0
    vault.open_(tmp_path / "old.enc", tmp_path / "m.db")
    assert sqlite3.connect(tmp_path / "m.db").execute("SELECT COUNT(*) FROM kv").fetchone()[0] == 301
