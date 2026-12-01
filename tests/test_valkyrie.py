"""Valkyrie: every check with mocked HTTP / helpers, alert de-duplication, morning, sheet, commands."""
import json
import sys
import types
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo.agents import valkyrie as v

NOW = datetime(2026, 11, 15, 12, 0, tzinfo=timezone.utc)


class Resp:
    def __init__(self, status=200, data=None):
        self.status_code, self._d = status, data or {}

    def json(self):
        return self._d

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


@pytest.fixture(autouse=True)
def tmpdb(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    for k in ("GITHUB_TOKEN", "META_APP_ID", "META_APP_SECRET", "META_PAGE_TOKEN", "META_USER_TOKEN", "IG_USER_ID"):
        monkeypatch.setenv(k, "")
    monkeypatch.setattr(v, "opts", lambda: {**v.DEFAULTS, "agents": []})


def test_actions_billing_api(monkeypatch):
    monkeypatch.setattr(v, "_gh_get", lambda path, params=None: Resp(200, {"usageItems": [
        {"product": "Actions", "unitType": "minutes", "grossQuantity": 1500}]}))
    c = v.check_actions(NOW)
    assert c["status"] == "amber" and "1500/2000" in c["detail"] and "billing" in c["detail"]


def test_actions_runs_fallback(monkeypatch):
    def fake(path, params=None):
        if "billing" in path:
            return Resp(403)
        assert params["created"] == ">=2026-11-01"
        runs = [{"run_started_at": "2026-11-02T00:00:00Z", "updated_at": "2026-11-02T00:10:30Z"}] * 10
        return Resp(200, {"workflow_runs": runs})
    monkeypatch.setattr(v, "_gh_get", fake)
    c = v.check_actions(NOW)
    assert "110/2000" in c["detail"] and "estimated" in c["detail"] and c["status"] == "green"


def test_gemini_counter():
    for _ in range(7):
        v.note_llm_call("gemini-flash", ok=False, rate_limited=True)
    v.note_llm_call("gemini-flash", ok=True)
    c = v.check_gemini()
    assert c["status"] == "amber" and "8 calls" in c["detail"] and "7 rate-limited" in c["detail"]


def test_replykaro_proxy_and_manual(monkeypatch):
    monkeypatch.setattr(v, "_utcnow", lambda: NOW)
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (status, posted_at, insights_json) VALUES ('posted', '2026-11-03T10:00:00+00:00', ?)",
                     (json.dumps({"comments": 600}),))
        conn.execute("INSERT INTO reels (status, posted_at, insights_json) VALUES ('posted', '2026-10-03T10:00:00+00:00', ?)",
                     (json.dumps({"comments": 999}),))
    c = v.check_replykaro(NOW)
    assert "~600/1000" in c["detail"] and c["status"] == "amber"  # 60% now, on pace for ~1240
    v.set_manual("replykaro_dms_used", 950)
    c = v.check_replykaro(NOW)
    assert c["status"] == "red" and "owner /dms" in c["detail"]


def test_meta_token(monkeypatch):
    from diablo import meta
    monkeypatch.setenv("META_APP_ID", "1"); monkeypatch.setenv("META_APP_SECRET", "s"); monkeypatch.setenv("META_PAGE_TOKEN", "t")
    seen = {}

    def fake(path, params=None, token=None):
        seen.update(path=path, token=token, params=params)
        return {"data": {"is_valid": True, "expires_at": int((NOW + timedelta(days=5)).timestamp())}}
    monkeypatch.setattr(meta, "get", fake)
    c = v.check_meta_token(NOW)
    assert c["status"] == "amber" and seen["token"] == "1|s" and seen["params"]["input_token"] == "t"
    monkeypatch.setattr(meta, "get", lambda *a, **k: {"data": {"is_valid": False}})
    assert v.check_meta_token(NOW)["status"] == "red"
    monkeypatch.setattr(meta, "get", lambda *a, **k: {"data": {"is_valid": True, "expires_at": 0}})
    assert v.check_meta_token(NOW)["status"] == "green"


def test_meta_token_missing():
    assert v.check_meta_token(NOW)["status"] == "amber"


def test_youtube_token(monkeypatch):
    from diablo.publish import youtube

    def boom():
        raise RuntimeError("invalid_grant")
    monkeypatch.setattr(youtube, "access_token", boom)
    c = v.check_youtube_token()
    assert c["status"] == "red" and "youtube_auth.py" in c["fix"]
    monkeypatch.setattr(youtube, "access_token", lambda: "x")
    assert v.check_youtube_token()["status"] == "green"


def test_posting(monkeypatch):
    from diablo.production import carousel
    with dbmod.connect() as conn:
        conn.execute("INSERT INTO reels (status, updated_at) VALUES ('approved', '2026-11-14T10:00:00+00:00')")
        conn.execute("INSERT INTO reels (status, updated_at) VALUES ('approved', '2026-11-15T11:00:00+00:00')")
        carousel.ensure_tables(conn)
        conn.execute("INSERT INTO extras (reel_id, kind, status, updated_at) VALUES (1, 'carousel', 'failed', '2026-11-14T00:00:00+00:00')")
    reel, extras = v.check_posting(NOW)
    assert reel["status"] == "red" and "#1" in reel["detail"] and "#2" not in reel["detail"]
    assert extras["status"] == "amber" and "carousel #1" in extras["detail"]


def test_quotas(monkeypatch):
    from diablo import meta
    monkeypatch.setenv("IG_USER_ID", "17")
    monkeypatch.setattr(meta, "get", lambda path, params=None, token=None:
                        {"data": [{"quota_usage": 45, "config": {"quota_total": 50}}]})
    assert v.check_ig_quota()["status"] == "amber"
    with dbmod.connect() as conn:
        for i in range(5):
            conn.execute("INSERT INTO reels (status, yt_video_id, posted_at) VALUES ('posted', ?, ?)",
                         (f"y{i}", NOW.isoformat()))
    c = v.check_yt_quota(NOW)
    assert c["status"] == "amber" and "8000/10000" in c["detail"]


def test_agents_health(monkeypatch):
    good = types.ModuleType("fake_good"); good.NAME = "Good"
    good.health = lambda: [{"check": "x", "status": "red", "detail": "bad", "fix": "do y"}]
    broken = types.ModuleType("fake_broken"); broken.health = lambda: 1 / 0
    monkeypatch.setitem(sys.modules, "fake_good", good)
    monkeypatch.setitem(sys.modules, "fake_broken", broken)
    monkeypatch.setattr(v, "opts", lambda: {**v.DEFAULTS, "agents": ["fake_good", "fake_broken", "no.such.module"]})
    out = v.check_agents()
    assert out[0]["check"] == "Good: x" and out[0]["status"] == "red"
    assert out[1]["status"] == "amber" and len(out) == 2


def test_outside_weekly(monkeypatch):
    from diablo import llm
    calls = []

    def fake(prompt, **k):
        calls.append(prompt)
        return '[{"area": "Instagram Graph API", "change": "limit cut to 25", "date": "2026-11-10", "fix": "post less"}]'
    monkeypatch.setattr(llm, "grounded", fake)
    a = v.check_outside(NOW)
    b = v.check_outside(NOW + timedelta(days=1))
    assert len(calls) == 1 and a == b and a[0]["status"] == "amber" and "25" in a[0]["detail"]
    monkeypatch.setattr(llm, "grounded", lambda *a, **k: 1 / 0)
    assert v.check_outside(NOW + timedelta(days=8)) == []


def _patch_checks(monkeypatch, checks):
    monkeypatch.setattr(v, "run_checks", lambda now=None: [dict(c) for c in checks])


def test_tick_alerts_once(monkeypatch):
    from diablo import telegram
    sent = []
    monkeypatch.setattr(telegram, "send", lambda text, buttons=None: sent.append(text))
    checks = [v._chk("A", "amber", "slow", "fix a"), v._chk("B", "green", "ok")]
    _patch_checks(monkeypatch, checks)
    lines = v.tick(NOW)
    assert lines == ["⚠️ A: slow"] and len(sent) == 1 and "Fix: fix a" in sent[0]
    v.tick(NOW + timedelta(hours=2))
    assert len(sent) == 1  # within 24 h
    checks[0]["status"] = "red"
    _patch_checks(monkeypatch, checks)
    v.tick(NOW + timedelta(hours=4))
    assert len(sent) == 2 and "🔴 <b>A</b>" in sent[1]  # escalation alerts again
    v.tick(NOW + timedelta(hours=29))
    assert len(sent) == 3


def test_morning_sheet_command(monkeypatch):
    from diablo import telegram
    monkeypatch.setattr(telegram, "send", lambda *a, **k: None)
    _patch_checks(monkeypatch, [v._chk("A", "green", "ok")])
    v.tick(datetime.now(timezone.utc))
    assert v.morning() == "Valkyrie: All green ✅"
    _patch_checks(monkeypatch, [v._chk("A", "amber", "x"), v._chk("B", "amber", "y"), v._chk("C", "red", "z")])
    v.tick(datetime.now(timezone.utc))
    assert v.morning() == "Valkyrie: 1 urgent, 2 to watch — C, A, B"
    title, header, rows = v.sheet_tab()
    assert title == "Health" and header[-1] == "Checked at" and len(rows) == 3
    assert "Saved replykaro_dms_used = 870" in v.command("dms", "870")
    assert "Usage" in v.command("dms", "lots")
    assert "🔴 <b>C</b>\nz" in v.command("health", "")


def test_run_checks_survives_crash(monkeypatch):
    monkeypatch.setattr(v, "check_gemini", lambda: 1 / 0)
    monkeypatch.setattr(v, "_gh_get", lambda *a, **k: Resp(500))
    from diablo.publish import youtube
    monkeypatch.setattr(youtube, "access_token", lambda: "x")
    out = v.run_checks(NOW)
    assert any("crashed" in c["detail"] for c in out) and len(out) >= 8
