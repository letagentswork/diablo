"""Git merge driver for data/diablo.db, so two runs that save at the same time both keep their changes.

Git calls:  python -m diablo.dbmerge %O %A %B   (base, current, other; the result is written to %A).
Row-level three-way merge: every row the other side added, changed or deleted since the base is applied onto
the current file; when both sides changed the same row, the other side wins. During `git pull --rebase` the
"other side" is this run's own commit, so this run's fresh changes win over older ones.
If both sides added a different row with the same number id, the other side's row gets the next free id.
"""
from __future__ import annotations

import sqlite3
import sys


def _tables(conn) -> dict[str, str]:
    return {n: sql for n, sql in conn.execute(
        "SELECT name, sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}


def _info(conn, table: str) -> list[tuple]:
    return conn.execute(f'PRAGMA table_info("{table}")').fetchall()


def _rows(conn, table: str, cols: list[str], key: list[str]) -> dict:
    sel = ", ".join(f'"{c}"' for c in key + cols)
    out = {}
    for r in conn.execute(f'SELECT {sel} FROM "{table}"'):
        out[tuple(r[:len(key)])] = tuple(r[len(key):])
    return out


def merge(base_path: str, cur_path: str, other_path: str) -> dict:
    stats = {"upserted": 0, "deleted": 0, "renumbered": 0, "tables_added": 0}
    a = sqlite3.connect(cur_path)
    b = sqlite3.connect(other_path)
    o = sqlite3.connect(base_path)
    try:
        ta, tb, to = _tables(a), _tables(b), _tables(o)
        for table, sql in tb.items():
            if table not in ta:
                a.execute(sql)
                stats["tables_added"] += 1
            have = {r[1] for r in _info(a, table)}
            for _, name, typ, *_rest in _info(b, table):
                if name not in have:
                    a.execute(f'ALTER TABLE "{table}" ADD COLUMN "{name}" {typ or ""}')
            info_b = _info(b, table)
            pk = [r[1] for r in sorted((r for r in info_b if r[5] > 0), key=lambda r: r[5])]
            int_pk = len(pk) == 1 and (next(r[2] for r in info_b if r[1] == pk[0]) or "").upper() == "INTEGER"
            key = pk or ["rowid"]
            cols = [r[1] for r in info_b]
            rows_b = _rows(b, table, cols, key)
            base_cols = {r[1] for r in _info(o, table)} if table in to else set()
            rows_o = _rows(o, table, [c for c in cols if c in base_cols], key) if table in to else {}
            rows_a = _rows(a, table, cols, key)
            col_sql = ", ".join(f'"{c}"' for c in cols)
            marks = ", ".join("?" for _ in cols)
            for k, row in rows_b.items():
                old = rows_o.get(k)
                if old is not None and tuple(old) == tuple(row[:len(old)]) and len(old) == len(row):
                    continue  # unchanged on the other side
                if old is None and k in rows_a and rows_a[k] != row and int_pk:
                    # both sides added a row with this id: keep theirs, give ours the next id
                    new_id = (a.execute(f'SELECT COALESCE(MAX("{pk[0]}"), 0) + 1 FROM "{table}"').fetchone()[0])
                    vals = [new_id if c == pk[0] else v for c, v in zip(cols, row)]
                    try:
                        a.execute(f'INSERT INTO "{table}" ({col_sql}) VALUES ({marks})', vals)
                        stats["renumbered"] += 1
                    except sqlite3.IntegrityError:  # the same thing recorded on both sides (e.g. one cross-post per
                        # reel and platform): theirs replaces ours instead of crashing the save
                        a.execute(f'INSERT OR REPLACE INTO "{table}" ({col_sql}) VALUES ({marks})', row)
                        stats["upserted"] += 1
                    continue
                if key == ["rowid"]:
                    a.execute(f'INSERT OR REPLACE INTO "{table}" ({col_sql}) VALUES ({marks})', row)
                else:
                    a.execute(f'INSERT OR REPLACE INTO "{table}" ({col_sql}) VALUES ({marks})', row)
                stats["upserted"] += 1
            if table == "kv":  # the Telegram read positions (one per bot) only move forward, or old messages repeat
                for ok in {k for k in (*rows_a, *rows_b) if str(k[0]).startswith("telegram_offset")}:
                    offs = [int(r[cols.index("value")] or 0) for r in (rows_a.get(ok), rows_b.get(ok)) if r]
                    if offs:
                        a.execute("UPDATE kv SET value=? WHERE key=?", (str(max(offs)), ok[0]))
            if key != ["rowid"]:
                for k in rows_o:
                    if k not in rows_b and k in rows_a:
                        where = " AND ".join(f'"{c}"=?' for c in key)
                        a.execute(f'DELETE FROM "{table}" WHERE {where}', k)
                        stats["deleted"] += 1
        a.commit()
    finally:
        a.close()
        b.close()
        o.close()
    return stats


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print("usage: python -m diablo.dbmerge BASE CURRENT OTHER", file=sys.stderr)
        return 2
    try:
        print("diablo.db merged:", merge(*argv), file=sys.stderr)
        return 0
    except sqlite3.Error as e:
        print(f"diablo.db merge failed: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
