"""Directory submission tracker (Testarossa): logging, approval queue, Playwright missing."""
import json
import sys

import pytest

from diablo import db as dbmod
from diablo.money import dirsub
from diablo.money import testarossa as T


@pytest.fixture(autouse=True)
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")


def test_dirsub_logs_and_queues(monkeypatch):
    ds = [dict(name="A Dir", url="https://a.test/submit"), dict(name="B Dir", url="https://b.test")]
    monkeypatch.setattr(dirsub, "directories", lambda: ds)
    assert dirsub.value_for("user_email", dict(email="x@y.z")) == "x@y.z"
    assert dirsub.queue() == "queued" and dirsub.queue() == "pending"
    dirsub.log_result(ds[0], True)
    assert [d["name"] for d in dirsub.pending()] == ["B Dir"]
    assert "at" in json.loads(T._kv("dirsub.a-dir"))
    monkeypatch.setitem(sys.modules, "playwright.sync_api", None)
    assert dirsub.run()["error"] == "playwright not installed"
