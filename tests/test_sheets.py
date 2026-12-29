"""The live Google Sheet mirrors Diablo's database (HTTP mocked, real SQL against a copy of the DB)."""
import json
import shutil

from diablo import db as dbmod
from diablo.config import ROOT
from diablo.publish import sheets


def test_sync_writes_every_tab(tmp_path, monkeypatch):
    src = ROOT / "data" / "diablo.db"
    if src.exists():
        shutil.copy(src, tmp_path / "t.db")
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("GOOGLE_SA_JSON", json.dumps({"client_email": "x", "token_uri": "t", "private_key": "k"}))
    monkeypatch.setenv("SHEET_ID", "SID")
    monkeypatch.setattr(sheets, "access_token", lambda: "tok")
    calls = []

    def fake_req(method, url, **kw):
        calls.append((method, url, kw))
        return {"sheets": [{"properties": {"title": "Reels", "sheetId": 1}}, {"properties": {"title": "Sheet1", "sheetId": 0}}]} if method == "GET" else {}

    monkeypatch.setattr(sheets, "_req", fake_req)
    from diablo.agents import planner
    from diablo.publish import guides

    with dbmod.connect() as conn:
        guides.ensure_tables(conn)
        planner.ensure_tables(conn)  # a fresh copy of the repo has no memory file
    counts = sheets.sync()
    assert "Dashboard" in counts and "Reels" in counts and "Calendar" in counts
    added = [r["addSheet"]["properties"]["title"] for m, u, kw in calls if u.endswith("SID:batchUpdate") for r in kw["json"]["requests"] if "addSheet" in r]
    assert "Reels" not in added and "Dashboard" in added
    data = next(kw["json"]["data"] for m, u, kw in calls if u.endswith("values:batchUpdate"))
    reels = next(d for d in data if d["range"].startswith("'Reels'"))
    assert reels["values"][0][:3] == ["Reel", "Created", "Status"]


def test_disabled_without_secrets(monkeypatch):
    monkeypatch.delenv("GOOGLE_SA_JSON", raising=False)
    monkeypatch.delenv("SHEET_ID", raising=False)
    assert sheets.sync() == {}
