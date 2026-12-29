"""His LinkedIn Connections.csv: parsed safely, no emails kept, the best few a weekday as messages, never as invites.
Invented people only."""
import json
from datetime import datetime

import pytest

from diablo import connections as con, db as dbmod, digest, linkedin as li, outreach

NOTES = '\ufeffNotes:\n"When exporting your connection data, you may notice, that some of the email addresses are missing."\n\n'
HEAD = "First Name,Last Name,URL,Email Address,Company,Position,Connected On\n"
ROWS = [("Asha", "Testhost", "asha-testhost", "asha@example.in", "Hill Test Homestay", "Owner", "15 Dec 2026"),
        ("Ravi", "Example", "ravi-example", "", '"Example Logistics, Chennai"', "Managing Director", "14 Dec 2026"),
        ("Dr. Meena", "Sample", "meena-sample", "", "Sample Pet Clinic", "Founder & Vet", "10 Jan 2026"),
        ("Tara", "Pupil", "tara-pupil", "", "Hotel School", "Student", "1 Jan 2026"),
        ("Omar", "Coder", "omar-coder", "", "Testsoft Software", "Founder", "1 Jan 2026"),
        ("Nila", "Clerk", "nila-clerk", "", "Example Retail", "Accountant", "1 Jan 2026"),
        ("", "", "", "", "", "", "3 Jan 2026")]
CSV = NOTES + HEAD + "".join(",".join((a, b, f"https://www.linkedin.com/in/{s}" if s else "", *rest)) + "\n" for a, b, s, *rest in ROWS)
MON = datetime(2026, 12, 28, 11, 0, tzinfo=li.IST)
FILE = {"document": {"file_name": "Connections (1).csv", "file_id": "f", "file_size": 900}}


@pytest.fixture(autouse=True)
def sent(monkeypatch):
    out = []
    monkeypatch.setattr(con.telegram, "send", lambda text, buttons=None: out.append((str(text), buttons)))
    monkeypatch.setattr(li, "brief", lambda: "")

    def busy(*a, **k):
        raise RuntimeError("busy")

    monkeypatch.setattr(con.llm, "ask_json", busy)
    return out


def load(monkeypatch, raw=CSV.encode()):
    monkeypatch.setattr(con.telegram, "download", lambda fid, dest: (dest.write_bytes(raw), dest)[1])
    return con.intake(FILE)


def test_only_that_file_name():
    assert con.is_file(FILE) and con.is_file({"document": {"file_name": "connections.csv"}})
    for name in ("leads.csv", "Connections.csv.exe", "my Connections.csv", None):
        assert not con.is_file({"document": {"file_name": name}})
    assert not con.is_file({"text": "Connections.csv"})


def test_file_is_read_and_no_email_is_kept(monkeypatch, caplog):
    assert "6 connections, 6 new" in load(monkeypatch)
    p = con.people()
    assert p["ravi-example"] == {"n": "Ravi Example", "c": "Example Logistics, Chennai", "p": "Managing Director", "d": "2026-12-14"}
    with dbmod.connect() as c:
        assert "asha@example.in" not in str([tuple(r) for r in c.execute("SELECT * FROM kv")])
    assert "Asha" not in caplog.text


def test_big_or_broken_files_are_refused(monkeypatch):
    monkeypatch.setattr(con.telegram, "download", lambda *a: pytest.fail("a big file must not be fetched"))
    assert "over 5 MB" in con.intake({"document": {"file_size": 6 * 1024 * 1024, "file_id": "f"}})
    assert "no connections" in load(monkeypatch, b"\x00\xff\x00junk\n" * 50)
    assert "no connections" in load(monkeypatch, CSV.encode() + b"x" * con.MAX_BYTES)
    assert "couldn't read" in load(monkeypatch, HEAD.encode() + b'"' + b"a" * 200_000)
    assert not con.people()


def test_rules_pick_the_right_company():
    cos = li.PROSPECT_DEFAULT.split(",")
    f = lambda p, c: con.fit({"p": p, "c": c}, cos)[1]  # noqa: E731
    assert [f("Owner", "Hill Test Homestay"), f("Founder & Vet", "Sample Pet Clinic"), f("MD & CEO", "Example Logistics"),
            f("Founder", "Test Skincare"), f("Angel Investor", ""), f("Founder", "Example Group")] == [
        "stay", "snout", "offdefault", "socialhouse", "sol", "offdefault"]
    assert not any((f("Student", "Hotel School"), f("Founder", "Testsoft Software"), f("Accountant", "Example Retail"),
                    f("Talent Acquisition Partner", "Test Hotels"), f("CTO", "Offdefault"), f("", "Test Hotel")))
    assert con.fit({"p": "Owner", "c": "Test Hotel"}, ["snout"]) == (0, "")


def test_best_ones_become_messages_he_sends_not_invites(monkeypatch, sent):
    load(monkeypatch)
    monkeypatch.setattr(con.llm, "ask_json", lambda prompt, **k: {"people": [
        {"n": 1, "fit": 9, "why": "owns a homestay", "msg": "Hi Asha, at StayEdge we help homestays with their listings and "
         "direct bookings. Is that something on your list right now?"},
        {"n": 2, "fit": 8, "why": "runs a clinic", "msg": "Hi Meena, great meeting you last time! Rs 500 only."},
        {"n": 3, "fit": 2, "why": "no", "msg": ""}]})
    assert con.tick(MON) == "2 connections picked" and con.tick(MON) == ""
    t = digest.take("task")[0]
    assert "Asha Testhost" in t["text"] and "Ravi" not in t["text"] and all(len(b[1]) <= 64 for b in t["buttons"])
    lid = int(t["buttons"][0][1].split(":")[2])
    outreach.command(f"hello:{lid}")
    text, buttons = sent[-1]
    assert "direct bookings" in text and ("✅ Sent", f"lead:sent:{lid}") in buttons[1]
    outreach.command(f"sent:{lid}")
    assert li._invites(MON) == {"client": 0, "growth": 0, "days": {}}  # no invite was used
    meena = json.loads(outreach._get(int(t["buttons"][1][1].split(":")[2]))["detail"])["msg"]
    assert "last time" not in meena and "500" not in meena and "Meena" in meena
    assert con.tick(MON.replace(day=29)) == ""  # Ravi was a no, Asha is written to: only Meena still waits
    assert "Asha" not in digest.take("task")[0]["text"]


def test_brains_busy_still_gives_plain_messages(monkeypatch):
    load(monkeypatch)
    assert con.tick(MON) == "3 connections picked"
    with dbmod.connect() as c:
        msgs = [json.loads(r[0])["msg"] for r in c.execute("SELECT detail FROM leads")]
    assert all(con._ok(m, m.split()[1].strip(",")) for m in msgs) and any("not launched" in m for m in msgs)


def test_half_an_answer_turns_nobody_down(monkeypatch):
    load(monkeypatch)
    monkeypatch.setattr(con.llm, "ask_json", lambda *a, **k: {"people": [{"n": 1, "fit": "8/10", "why": "x", "msg": ""}]})
    assert con.tick(MON) == "1 connections picked"
    assert not [x for x in con.people().values() if x.get("s") == "no"] and len(con.ranked()) == 2
    monkeypatch.setattr(con.llm, "ask_json", lambda *a, **k: {"people": [{"n": 1, "fit": 7.0}, {"n": 2, "fit": 3.5}]})
    assert con.tick(MON.replace(day=29)) == "1 connections picked" and con.ranked() == []


def test_never_says_whether_they_talked_before():
    x = {"n": "Asha Testhost"}
    tail = " I'm working on StayEdge for homestays. Is that something on your list this year?"
    for claim in ("we haven't talked yet.", "we've never properly met.", "great meeting you last time.", "we have not spoken."):
        assert not con._ok(f"Hi Asha, {claim}{tail}", "Asha")
    assert all(con._ok(con._plain(x, co), "Asha") for co in con.SECTOR)
    assert all(li.IDENTITIES[co]["icp"] and li.IDENTITIES[co]["label"] for co in con.SECTOR)


def test_known_leads_stay_as_they_are_and_new_export_keeps_history(monkeypatch):
    outreach.ledger.upsert_lead("outreach", "stay", "https://www.linkedin.com/in/asha-testhost/", name="Asha T", stage="won")
    load(monkeypatch)
    con.tick(MON)
    with dbmod.connect() as c:
        assert c.execute("SELECT stage FROM leads WHERE name='Asha T'").fetchone()[0] == "won"
        assert c.execute("SELECT COUNT(*) FROM leads WHERE name LIKE 'Asha%'").fetchone()[0] == 1
    assert "0 new" in load(monkeypatch, CSV.replace("Managing Director", "CEO").encode())
    assert con.people()["ravi-example"]["p"] == "CEO" and con.people()["ravi-example"]["s"] == "picked"


def test_ignored_cards_make_room_after_a_few_days(monkeypatch):
    monkeypatch.setattr(con, "PER_DAY", 1)
    load(monkeypatch)
    assert con.tick(MON) and con.tick(MON.replace(day=29)) == ""
    assert con.tick(datetime(2027, 1, 4, 11, 0, tzinfo=li.IST)) == "1 connections picked" and len(con._open()) == 1
    assert con.tick(datetime(2027, 1, 9, 11, 0, tzinfo=li.IST)) == ""  # a Saturday


def test_no_invite_for_someone_he_knows(monkeypatch):
    for s in ("asha-testhost", "someone-else"):
        li._put(f"li:prospect:{s}", {"id": s, "name": "X", "for": "stay", "status": "new",
                                     "profile": f"https://www.linkedin.com/in/{s}", "found": "2026-12-01"})
    load(monkeypatch)
    assert [p["id"] for p in li._queue(MON)] == ["someone-else"]


def test_status_and_delete_all_need_a_tap(monkeypatch, sent):
    assert "Get a copy of your data" in con.command("")
    load(monkeypatch)
    assert "connections: 6" in con.command("") and con.command("delete") == ""
    assert sent[-1][1][0][0][1] == "conn:wipe" and len(con.people()) == 6
    assert "Deleted all 6" in con.command("wipe") and not con.people()
