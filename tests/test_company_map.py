"""Company Map series data: rotation, trimming, built-in sample businesses only."""
import json

import pytest

from diablo import db as dbmod
from diablo.production import company_map as cm


@pytest.fixture(autouse=True)
def mem(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")


def test_rotation_moves_through_the_list():
    picks = [cm.pick() for _ in range(len(cm.PAIRS) + 1)]
    keys = [(p["company"], p["focus"]) for p in picks]
    assert len(set(keys[:-1])) == len(cm.PAIRS)  # every pair once
    assert keys[-1] == keys[0]  # then wraps
    assert keys[0][0] != keys[1][0]  # next week: a different business
    with dbmod.connect() as db:
        assert dbmod.kv_get(db, "map_turn") == str(len(cm.PAIRS) + 1)


def test_pick_is_a_built_in_sample_and_json_able():
    names = {b[0] for b in cm.BUSINESSES}
    for _ in range(len(cm.PAIRS)):
        m = cm.pick()
        json.dumps(m)
        assert m["company"] in names  # never a real business: only the built-in made-up list
        assert m["focus"] in [d["name"] for d in m["departments"]]
        assert 3 <= len(m["agents"]) <= 5 and m["total"]
        assert cm.extra(m) == m  # already within limits


def test_angle_walks_the_agents_in_order_and_says_sample():
    m = cm.pick()
    a = cm.angle(m)
    pos = [a.index(x["name"]) for x in m["agents"]]
    assert pos == sorted(pos) and "sample" in a and m["focus"] in a and "not results" in a


def test_extra_trims_and_never_crashes():
    big = {"company": "X" * 99, "kind": "k", "focus": "Zeta",
           "departments": [{"name": f"Dept{i}", "icon": "ops"} for i in range(9)] + ["junk"],
           "agents": [{"name": f"Agent {i}", "job": "j" * 200, "metric": "m" * 50} for i in range(8)] + [{"job": "no name"}],
           "total": "t" * 80}
    e = cm.extra(big)
    assert len(e["departments"]) == 6 and len(e["agents"]) == 5
    assert e["focus"] == "Zeta" and "Zeta" in [d["name"] for d in e["departments"]]
    assert len(e["company"]) == 40 and len(e["agents"][0]["job"]) == 60 and len(e["total"]) == 28
    assert cm.extra({}) == {"company": "", "kind": "", "departments": [], "focus": "", "agents": [], "total": ""}
    assert cm.extra(None)["agents"] == []
