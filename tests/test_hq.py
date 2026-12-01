"""HQ office snapshot: works on an empty DB, never leaks secrets or personal data."""
import json

from diablo import bus, hq
from diablo import db as dbmod
from diablo.money import ledger


def _db(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")


def test_empty_db(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    s = hq.snapshot()
    keys = [a["key"] for a in s["agents"]]
    assert keys[0] == "diablo" and "senna" in keys and "valkyrie" in keys
    assert {"veyron", "zonda", "huayra", "monza"} <= set(keys)
    assert s["company"]["approvals_pending"] == 0 and s["company"]["health"]["state"] == "unknown"
    assert s["calendar"] == [] and s["posts"] == [] and s["links"] == []
    for a in s["agents"]:
        assert a["status"] in ("working", "idle", "waiting-setup", "problem") and a["task"]
    out = hq.write(tmp_path / "office.json")
    assert json.loads(out.read_text())["version"] == hq.VERSION


def test_no_secrets_or_pii(tmp_path, monkeypatch):
    _db(tmp_path, monkeypatch)
    email, phone, token = "jane.doe@example.com", "+91 98765 43210", "ghp_" + "a1B2" * 10
    ledger.upsert_lead("testarossa", "offdefault", "r1", name="Jane Doe", contact=email, company="Acme", stage="new")
    ledger.queue_approval("carrera", "carrera.send_pitch", f"Pitch {email}", detail=f"call {phone} key {token}",
                          payload={"to": email, "token": token})
    mid = bus.post("testarossa", "senna", f"lead from {email}", body=f"phone {phone} token {token}",
                   payload={"contact": email})
    bus.finish(mid, "senna", {"text": f"noted {email}"})
    bus.set_goal(hq._week(__import__("datetime").datetime.now(__import__("datetime").timezone.utc)),
                 "senna", "Track revenue", "inr", 1000)
    with dbmod.connect() as conn:
        dbmod.kv_set(conn, "valkyrie_last", json.dumps({"at": dbmod.now(), "checks": [
            {"check": "Chiron: Threads token", "status": "red", "detail": f"bad {token}", "fix": "renew"},
            {"check": "Meta token", "status": "green", "detail": "ok", "fix": ""}]}))
    hq.record_ticks([f"Senna: emailed {email}"])
    text = json.dumps(hq.snapshot())
    for leak in (email, phone, token, "Jane Doe", "Acme"):
        assert leak not in text
    s = json.loads(text)
    by = {a["key"]: a for a in s["agents"]}
    assert by["chiron"]["status"] == "problem" and s["company"]["health"]["state"] == "red"
    assert by["testarossa"]["counts"]["leads"] == {"new": 1}
    assert by["senna"]["messages"] and by["senna"]["status"] == "working" and by["senna"]["goals"][0]["target"] == 1000
    assert by["carrera"]["approvals"][0]["title"].startswith("Pitch [email]")
    assert by["senna"]["task"].startswith("emailed [email]")
    assert by["valkyrie"]["checks"][0]["check"] == "Meta token"


def test_scrub():
    assert hq.scrub("mail a@b.co now") == "mail [email] now"
    assert "[phone]" in hq.scrub("call 9876543210")
    assert hq.scrub("2026-11-30 reel 12") == "2026-11-30 reel 12"
    assert len(hq.scrub("word " * 100, 50)) == 50 and "[hidden]" in hq.scrub("z" * 60)
