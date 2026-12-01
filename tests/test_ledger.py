from diablo import db as dbmod
from diablo.money import ledger


def test_ledger_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    assert ledger.record_revenue("ultima", "gumroad", "sale", 12, ref="o1")
    assert not ledger.record_revenue("ultima", "gumroad", "sale", 12, ref="o1")
    lid = ledger.upsert_lead("testarossa", "offdefault", "f1", name="Clinic", score=8)
    assert ledger.upsert_lead("testarossa", "offdefault", "f1", stage="call") == lid
    ran = []
    ledger.register_action("x.do")(lambda p: ran.append(p))
    aid = ledger.queue_approval("carrera", "x.do", "Send pitch", payload={"a": 1})
    assert [a["id"] for a in ledger.pending_approvals()] == [aid]
    assert ledger.decide(aid, True) == "done" and ran == [{"a": 1}]
    assert ledger.decide(aid, True) == "done"
    bid = ledger.queue_approval("carrera", "missing.action", "x")
    assert ledger.decide(bid, True) == "failed"
