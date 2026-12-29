"""Slimming the memory (owner's list no. 49): old working papers go, everything that matters stays, merges stay safe."""
import json
import shutil
import sqlite3
from datetime import datetime, timedelta, timezone

import pytest

from diablo import bus, db, dbmerge, slim
from diablo.money import ledger

NOW = datetime(2027, 3, 10, 5, 0, tzinfo=timezone.utc)


def _d(days):
    return (NOW - timedelta(days=days)).date().isoformat()


def _iso(days):
    return (NOW - timedelta(days=days)).isoformat()


def _put(**_):
    from diablo.agents import analytics, factory, planner
    from diablo.growth import chiron, huayra

    old, new = {}, {}
    old.update({f"cm:find:{_d(20)}": "1", f"cm:hot:{_d(20)}:11": "1", f"cm:card:offdefault:{_d(20)}": "1", f"co_props:stay:{_d(15)}": "[]",
                f"daily_done:{_d(40)}": "x", f"llm_calls_{_d(40)}": "{}", f"orch.sent.{_d(40)}": "{}", f"li:invday:{_d(40)}": "1",
                "spec_job:stay:1": json.dumps({"status": "done", "day": _d(20)}), "slot_tries:1": "2", "slot_failed_told:1": "1",
                "chiron:captions:1": "{}"})
    new.update({f"cm:find:{_d(3)}": "1", f"daily_done:{_d(5)}": "x", "spec_job:stay:2": json.dumps({"status": "done", "day": _d(3)}),
                "spec_job:stay:3": json.dumps({"status": "queued", "day": _d(50)}), "spec_job:stay:4": "broken", "slot_tries:2": "1",
                "slot_tries:99": "1", "chiron:captions:2": "{}", "chiron:captions:3": "{}",
                # never, however old
                f"cm:sent:offdefault:{_d(300)}": "9", "cm:seen:ab": "1", "cm:stop:a@example.com": "1", "cm:dom:example.com": "stay",
                "cm:pr:x": "{}", "agency_lead:1": "{}", "room_lead:stay:1": "{}", "leadlist:pune": "[]", "client_room_sent:stay": "[]",
                "chiron:queued:1": _iso(300), "elsewhere:1": _iso(300), "post_tries:1": "3", "orch.pushed.reel.1": _d(300),
                f"board_sent:stay:{_d(300)[:7]}": "1", "owner_notes": "[]", "company:stay": "{}", f"li:plan:{_d(300)}": "{}",
                "li:prospect:1": "{}", "eng_job:000001": "{}", f"paper:trade:ABC:{_d(300)}": "{}", f"offer:stay": "{}"})
    for i in range(8):  # one officer: 8 old pieces of work, 5 stay; another: 2 old ones, both stay
        (old if i < 3 else new)[f"co_work:stay:2026010{i}"] = json.dumps({"role": "cro", "at": _iso(90 - i)})
    new.update({f"co_work:stay:2025010{i}": json.dumps({"role": "cmo", "at": _iso(400)}) for i in range(2)})
    with db.connect() as conn:
        for mod in (analytics, factory, planner, chiron, huayra, bus, ledger):
            mod.ensure_tables(conn)
        for k, v in {**old, **new}.items():
            db.kv_set(conn, k, v)
        conn.executemany("INSERT INTO calendar (id, date, slot_time, format) VALUES (?,?,'10:00','reel')", [(1, _d(20)), (2, _d(0))])
        conn.executemany("INSERT INTO reels (id, status, posted_at) VALUES (?,'posted',?)", [(1, _iso(90)), (2, _iso(5)), (3, _iso(90))])
        conn.execute("INSERT INTO crossposts (reel_id, platform, status) VALUES (3,'threads','waiting')")
        conn.executemany("INSERT INTO messages (id, sender, recipient, subject, status, created_at, parent_id) VALUES (?,?,?,?,?,?,?)", [
            (1, "senna", "diablo", "old", "done", _iso(40), None), (6, "senna", "diablo", "old too", "done", _iso(39), None), (2, "owner", "senna", "his", "done", _iso(400), None),
            (3, "senna", "miura", "parent of an open one", "done", _iso(40), None), (4, "miura", "senna", "x", "open", _iso(40), 3),
            (5, "senna", "diablo", "new", "done", _iso(4), None)])
        conn.executemany("INSERT INTO competitor_posts (media_id, username, media_url, is_outlier, hook_done, fetched_at) VALUES (?,'u',?,?,?,?)", [
            ("gone", "u", 0, 0, _iso(50)), ("hit", "u", 1, 1, _iso(50)), ("todo", "u", 1, 0, _iso(50)), ("fresh", "u", 0, 0, _iso(1))])
        conn.executemany("INSERT INTO metrics_history (id, reel_id, platform, fetched_at, json) VALUES (?,1,'instagram',?,'{}')",
                         [(1, _iso(90)), (2, _iso(80))])
        conn.execute("INSERT INTO revenue (agent, kind, source, amount, at) VALUES ('x','sale','x',1,?)", (_iso(400),))
        conn.execute("INSERT INTO approvals (agent, action, title, status, created_at) VALUES ('x','x','x','rejected',?)", (_iso(400),))
        conn.execute("INSERT INTO leads (agent, kind, name, created_at) VALUES ('x','x','Blue Lagoon',?)", (_iso(400),))
    return old, new


def _keys(path=None):
    with db.connect(path) as conn:
        return {r[0] for r in conn.execute("SELECT key FROM kv")}


def _ids(table, col="id"):
    with db.connect() as conn:
        return [r[0] for r in conn.execute(f"SELECT {col} FROM {table} ORDER BY 1")]


def test_only_stale_working_papers_go():
    old, new = _put()
    dry = slim.slim(dry=True, now=NOW)
    assert set(old) | set(new) <= _keys() and len(_ids("messages")) == 6  # a dry run only counts
    got = slim.slim(now=NOW)
    assert got == dry and got["spec_job"] == 1 and got["co_work"] == 3 and got["total"] == sum(got.values()) - got["total"]
    assert not set(old) & _keys() and set(new) <= _keys()
    assert _ids("messages") == [1, 2, 3, 4, 5] and _ids("competitor_posts", "media_id") == ["fresh", "hit", "todo"]
    with db.connect() as conn:
        assert dict(conn.execute("SELECT media_id, media_url FROM competitor_posts").fetchall()) == {"fresh": "u", "hit": None, "todo": "u"}
    assert _ids("metrics_history") == [2] and _ids("reels") == [1, 2, 3]
    assert len(_ids("revenue")) == len(_ids("approvals")) == len(_ids("leads")) == 1
    assert slim.slim(now=NOW) == {"total": 0}


def test_two_runs_saving_at_once(tmp_path):
    """Run A slims while run B works from the same start: nothing comes back, nothing B did is lost, both ways round."""
    old, new = _put()
    base, a, b = (tmp_path / n for n in ("base.db", "a.db", "b.db"))
    for p in (base, b):
        shutil.copy(db.DB_PATH, p)
    slim.slim(now=NOW)
    slim.shrink()
    shutil.copy(db.DB_PATH, a)
    with db.connect(b) as conn:
        db.kv_set(conn, "room_lead:stay:2", '{"n": 2}')
        db.kv_set(conn, "agency_lead:1", '{"status": "won"}')
        conn.execute("INSERT INTO messages (sender, recipient, subject, status, created_at) VALUES ('x','y','from b','open',?)", (_iso(0),))
    for cur, other in ((a, b), (b, a)):
        out = tmp_path / f"{cur.stem}{other.stem}.db"
        shutil.copy(cur, out)
        dbmerge.merge(str(base), str(out), str(other))
        with db.connect(out) as conn:
            kv = dict(conn.execute("SELECT key, value FROM kv").fetchall())
            subjects = [r[0] for r in conn.execute("SELECT subject FROM messages ORDER BY id")]
        assert not set(old) & set(kv) and set(new) <= set(kv)
        assert kv["agency_lead:1"] == '{"status": "won"}' and "room_lead:stay:2" in kv
        assert subjects == ["old", "his", "parent of an open one", "x", "new", "from b"]


def test_shrink_gives_the_space_back_and_keeps_every_id():
    with db.connect() as conn:
        bus.ensure_tables(conn)
        conn.executemany("INSERT INTO messages (id, sender, recipient, subject, body, status, created_at) VALUES (?,'a','b','x',?,'done',?)",
                         [(i, "word " * 400, _iso(60 if i % 7 else 1)) for i in range(1, 400)])
    keep = [1] + [i for i in range(1, 400) if not i % 7]
    slim.slim(now=NOW)
    before, after = slim.shrink()
    assert after < before / 2 and _ids("messages") == keep


def test_how_long_an_agent_is_here_survives():
    from diablo import results

    with db.connect() as conn:
        bus.ensure_tables(conn)
        conn.executemany("INSERT INTO messages (sender, recipient, subject, status, created_at) VALUES ('diablo','enzo','x','done',?)",
                         [(_iso(d),) for d in (90, 80, 70)])
    assert results.known_days("enzo", NOW) == 90 and slim.slim(now=NOW)["messages"] == 2
    assert results.known_days("enzo", NOW) == 90


def test_every_real_table_has_a_key_and_one_without_stops_the_vacuum():
    _put()
    with db.connect() as conn:
        assert slim.no_key_tables(conn) == []
        conn.execute("CREATE TABLE loose (x TEXT)")
        assert slim.no_key_tables(conn) == ["loose"]
    before, after = slim.shrink()
    assert before == after


def test_no_create_table_in_the_code_lacks_a_key():
    import re

    from diablo.config import ROOT

    for f in (ROOT / "diablo").rglob("*.py"):
        for m in re.finditer(r"CREATE TABLE IF NOT EXISTS (\w+)(.*?)\)\s*(?:;|\"\"\"|\")", f.read_text(encoding="utf-8"), re.S):
            assert "PRIMARY KEY" in m.group(2).upper(), f"{f.name}: {m.group(1)}"


def test_weekly_and_on_an_empty_memory():
    assert slim.tick(NOW)[0].startswith("Memory slimmed: 0 old rows") and slim.tick(NOW + timedelta(days=1)) == []
    assert slim.tick(NOW + timedelta(days=7)) and slim.sizes()[0][2] >= 0
