"""Two runs saving diablo.db at once: both runs' changes survive."""
import shutil
import sqlite3

from diablo import dbmerge


def _db(path, rows_kv, rows_ap):
    c = sqlite3.connect(path)
    c.execute("CREATE TABLE IF NOT EXISTS kv (key TEXT PRIMARY KEY, value TEXT)")
    c.execute("CREATE TABLE IF NOT EXISTS approvals (id INTEGER PRIMARY KEY AUTOINCREMENT, title TEXT, status TEXT)")
    c.executemany("INSERT OR REPLACE INTO kv VALUES (?,?)", rows_kv)
    c.executemany("INSERT OR REPLACE INTO approvals (id, title, status) VALUES (?,?,?)", rows_ap)
    c.commit()
    c.close()


def test_row_merge(tmp_path):
    base, cur, other = (tmp_path / n for n in ("o.db", "a.db", "b.db"))
    _db(base, [("offset", "10"), ("old", "x")], [(1, "reel 7", "pending")])
    shutil.copy(base, cur)
    shutil.copy(base, other)
    # upstream (another run): new kv, approves #1, adds approval #2
    _db(cur, [("hourly", "done")], [(1, "reel 7", "approved"), (2, "carrera form", "pending")])
    # this run: saves the relay url, moves the offset, deletes 'old', adds its own approval #2
    _db(other, [("tg_relay_url", "https://r"), ("offset", "13")], [(2, "testarossa reply", "pending")])
    c = sqlite3.connect(other)
    c.execute("DELETE FROM kv WHERE key='old'")
    c.commit()
    c.close()
    stats = dbmerge.merge(str(base), str(cur), str(other))
    c = sqlite3.connect(cur)
    kv = dict(c.execute("SELECT key, value FROM kv"))
    ap = {r[1]: r[2] for r in c.execute("SELECT id, title, status FROM approvals")}
    assert kv == {"offset": "13", "hourly": "done", "tg_relay_url": "https://r"}
    assert ap == {"reel 7": "approved", "carrera form": "pending", "testarossa reply": "pending"}
    assert stats["renumbered"] == 1


def test_new_table_and_column(tmp_path):
    base, cur, other = (tmp_path / n for n in ("o.db", "a.db", "b.db"))
    _db(base, [], [])
    shutil.copy(base, cur)
    shutil.copy(base, other)
    c = sqlite3.connect(other)
    c.execute("CREATE TABLE aff_mail (id TEXT PRIMARY KEY, kind TEXT)")
    c.execute("INSERT INTO aff_mail VALUES ('m1', 'payout')")
    c.execute("ALTER TABLE kv ADD COLUMN note TEXT")
    c.execute("INSERT INTO kv VALUES ('k', 'v', 'n')")
    c.commit()
    c.close()
    dbmerge.merge(str(base), str(cur), str(other))
    c = sqlite3.connect(cur)
    assert c.execute("SELECT kind FROM aff_mail").fetchone()[0] == "payout"
    assert c.execute("SELECT note FROM kv WHERE key='k'").fetchone()[0] == "n"
