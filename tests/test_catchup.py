"""Daily catch-up never calls the real gh: the clock and the gh runner are injected."""
import json
from datetime import datetime, timezone

import pytest

from diablo import catchup, db


@pytest.fixture
def mem(tmp_path, monkeypatch):
    path = tmp_path / "d.db"
    real = db.connect
    monkeypatch.setattr(catchup.db, "connect", lambda p=None: real(path))
    return lambda: real(path)


def utc(h, m=0, day=2):
    return datetime(2026, 12, day, h, m, tzinfo=timezone.utc)


class GH:
    def __init__(self, runs=(), fail=False):
        self.runs, self.fail, self.calls = list(runs), fail, []

    def __call__(self, args):
        self.calls.append(args)
        if self.fail:
            raise RuntimeError("gh down")
        return json.dumps(self.runs) if args[0] == "run" else ""

    @property
    def dispatched(self):
        return [c for c in self.calls if c[:2] == ["workflow", "run"]]


def run(id_, created, status="completed", conclusion="success"):
    return {"databaseId": id_, "createdAt": created, "status": status, "conclusion": conclusion}


def test_before_seven_ist_does_nothing(mem):
    gh = GH()
    assert "window" in catchup.check(utc(1, 20), gh)  # 06:50 IST
    assert gh.calls == []


def test_missed_daily_is_started_once(mem):
    gh = GH()
    assert catchup.check(utc(2, 0), gh) == "started the missed daily run"  # 07:30 IST
    assert gh.dispatched == [["workflow", "run", "daily.yml", "--ref", "main"]]
    gh2 = GH()
    assert "already" in catchup.check(utc(3, 0), gh2)
    assert gh2.calls == []
    with mem() as c:
        assert db.kv_get(c, "daily_catchup:2026-12-02")


def test_done_marker_skips(mem):
    with mem() as c:
        db.kv_set(c, "daily_done:2026-12-02", "1")
    gh = GH()
    assert "done" in catchup.check(utc(2, 0), gh)
    assert gh.calls == []


@pytest.mark.parametrize("r", [run(5, "2026-12-02T00:40:00Z", "in_progress", ""),
                               run(5, "2026-12-02T00:40:00Z", "queued", ""),
                               run(5, "2026-12-02T00:40:00Z")])
def test_busy_or_successful_run_today_skips(mem, r):
    gh = GH([r])
    assert "going or went fine" in catchup.check(utc(2, 0), gh)
    assert gh.dispatched == []


def test_failed_run_today_gets_one_catchup(mem):
    gh = GH([run(5, "2026-12-02T00:40:00Z", conclusion="failure")])
    assert catchup.check(utc(2, 0), gh) == "started the missed daily run"


def test_gh_error_never_dispatches(mem):
    gh = GH(fail=True)
    assert "couldn't list" in catchup.check(utc(2, 0), gh)
    assert gh.dispatched == []
    with mem() as c:
        assert db.kv_get(c, "daily_catchup:2026-12-02") is None


def test_ist_day_boundary(mem):
    # yesterday's run at 18:00 UTC is 23:30 IST on 1 Dec: not today's; 18:45 UTC on 1 Dec is 00:15 IST on 2 Dec
    assert catchup.runs_today("2026-12-02", GH([run(1, "2026-12-01T18:00:00Z")])) == []
    assert len(catchup.runs_today("2026-12-02", GH([run(2, "2026-12-01T18:45:00Z")]))) == 1
    # 19:00 UTC on 2 Dec = 00:30 IST on 3 Dec: before 07:00, nothing happens
    gh = GH()
    assert "window" in catchup.check(utc(19, 0), gh)
    assert gh.calls == []


def test_guard_skips_late_cron_after_catchup(mem):
    gh = GH([run(10, "2026-12-02T01:35:00Z", "in_progress", ""), run(11, "2026-12-02T01:50:00Z", "in_progress", "")])
    assert catchup.guard(utc(2, 0), gh, run_id=11) is True   # the later one stands down
    assert catchup.guard(utc(2, 0), gh, run_id=10) is False  # the earlier one goes ahead


def test_guard_goes_on_normal_day_and_on_gh_error(mem):
    assert catchup.guard(utc(0, 40), GH([run(10, "2026-12-02T00:31:00Z", "in_progress", "")]), run_id=10) is False
    assert catchup.guard(utc(0, 40), GH(fail=True), run_id=10) is False


def test_guard_respects_done_marker(mem):
    with mem() as c:
        db.kv_set(c, "daily_done:2026-12-02", "1")
    assert catchup.guard(utc(2, 0), GH(), run_id=10) is True


def test_guard_writes_github_output(mem, tmp_path, monkeypatch):
    out = tmp_path / "out"
    monkeypatch.setenv("GITHUB_OUTPUT", str(out))
    monkeypatch.setattr(catchup, "guard", lambda: True)
    assert catchup.main(["guard"]) == 0
    assert out.read_text() == "skip=true\n"
