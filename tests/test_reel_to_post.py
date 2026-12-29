"""A reel that did clearly better than usual -> one LinkedIn draft a week for his approval, never the same reel twice."""
import json
from datetime import datetime, timedelta

import pytest

from diablo import db as dbmod, linkedin as li
from diablo.agents import analytics

NOW = datetime(2026, 12, 28, 11, 0, tzinfo=li.IST)  # a Monday
SAID = "An agent reads every enquiry and answers in 30 seconds. " * 6
POST = "Most small teams lose enquiries because nobody answers fast. An agent can reply in 30 seconds. " * 4 + "What slows you down?"


def reels(monkeypatch, n=12, stars=(11,), ago=3):
    with dbmod.connect() as c:
        for i in range(1, n + 1):
            c.execute("INSERT INTO reels (id, status, script_json, created_at) VALUES (?,?,?,?)",
                      (i, "posted", json.dumps({"hook": "Stop losing enquiries", "scenes": [{"narration": SAID}]}), dbmod.now()))
    monkeypatch.setattr(analytics, "performance", lambda min_hours=0: [
        {"id": i, "ratio": 3.0 if i in stars else 1.0, "posted_at": (NOW - timedelta(days=ago + n - i)).isoformat()}
        for i in range(1, n + 1)])


@pytest.fixture(autouse=True)
def brains(monkeypatch):
    sent = []
    monkeypatch.setattr(li.telegram, "send", lambda text, buttons=None: sent.append((str(text), buttons)))
    monkeypatch.setattr(li, "brief", lambda: "# 02. FOUNDER\nSanjay Stephen builds software.")
    monkeypatch.setattr("diablo.pa.notes_text", lambda: "")
    monkeypatch.setattr("diablo.qc.check_text", lambda text, kind="post": (text, []))
    monkeypatch.setattr(li.llm, "ask_json", lambda *a, **k: {"hook": "Most small teams", "text": POST})
    return sent


def test_good_reel_becomes_one_draft_for_his_approval(monkeypatch, brains):
    reels(monkeypatch, stars=(3, 11))  # reel 3 had only 2 before it: too early to compare
    for d in range(5):  # Mon-Fri already hold a post on his profile
        day = (NOW + timedelta(days=d)).date()
        li.save_post({"id": f"{day:%m%d}o", "identity": "offdefault", "on_profile": True, "day": day.isoformat(), "time": "09:00",
                      "text": "x", "status": "approved", "hash": ""})
    assert "reel #11" in li.from_reel(NOW)
    p = li.get_post("0102r")  # Saturday, the first free day
    assert p["status"] == "draft" and p["reel"] == 11 and p["flags"] == [] and "3.0" not in p["text"]
    assert li.review(datetime(2027, 1, 1, 18, 5, tzinfo=li.IST)) == 1 and brains[-1][1][0][0][1] == "li:ok:0102r"
    assert li.publish(datetime(2027, 1, 2, 10, 5, tzinfo=li.IST)) == 0  # no tap, no post


def test_after_the_tap_only_the_post_itself_goes_out(monkeypatch, brains):
    reels(monkeypatch)
    li.from_reel(NOW)
    pid, out = li.posts()[0]["id"], []
    assert pid in li.command(f"show {pid}") and "from reel #11" in brains[-1][0]
    li.command(f"edit {pid}: {POST} Tell me.")
    assert li.get_post(pid)["text"].endswith("Tell me.")
    li.command(f"rewrite {pid}: shorter")
    assert li.get_post(pid)["status"] == "draft"
    li.command(f"ok:{pid}")
    monkeypatch.setattr(li, "_can_api", lambda p: True)
    monkeypatch.setattr(li, "_api_post", lambda text: out.append(text) or {"url": "https://example.com/p"})
    assert li.publish(datetime.fromisoformat(f"{li.get_post(pid)['day']}T10:05:00+05:30")) == 1
    assert out == [li.get_post(pid)["text"]] and "reel" not in out[0] and "3.0" not in out[0]


def test_once_a_week_and_never_the_same_reel(monkeypatch):
    reels(monkeypatch)
    li.from_reel(NOW)
    assert "already written" in li.from_reel(NOW + timedelta(days=1))
    assert "no new reel" in li.from_reel(NOW + timedelta(days=7)) and len(li.posts()) == 1


def test_a_hook_variant_counts_as_the_same_reel(monkeypatch):
    reels(monkeypatch, stars=(11, 12))
    with dbmod.connect() as c:
        c.execute("UPDATE reels SET parent_id=11 WHERE id=12")
    li.from_reel(NOW)
    assert "no new reel" in li.from_reel(NOW + timedelta(days=7))


def test_needs_enough_reels_and_a_recent_one(monkeypatch):
    reels(monkeypatch, n=8, stars=(8,))
    assert "not enough data yet" in li.from_reel(NOW) and "(8 of 9)" in li.from_reel(NOW)
    monkeypatch.setattr(analytics, "performance", lambda min_hours=0: [
        {"id": i, "ratio": 3.0, "posted_at": "2026-10-01T10:00:00+00:00"} for i in range(1, 9)] * 2)
    assert "no new reel" in li.from_reel(NOW)


def test_invented_numbers_never_reach_him_and_it_tries_again(monkeypatch):
    reels(monkeypatch)
    for extra in (" It saves 47% of the work.", " Replies come 5x faster.", " Set it up in 2 hours."):
        monkeypatch.setattr(li.llm, "ask_json", lambda *a, extra=extra, **k: {"text": POST + extra})
        assert "wasn't good enough" in li.from_reel(NOW) and not li.posts()
    monkeypatch.setattr(li.llm, "ask_json", lambda *a, **k: {"text": POST})
    assert "written from reel" in li.from_reel(NOW + timedelta(days=1))


def test_the_weekly_plan_leaves_it_alone(monkeypatch):
    reels(monkeypatch)
    li.from_reel(NOW)
    pid = li.posts()[0]["id"]
    monkeypatch.setattr(li, "make_creative", lambda p: p)
    li._plan_profile(NOW.date(), NOW.date() + timedelta(days=6), li.brief())
    assert li.get_post(pid)["status"] == "draft"
