"""Shared reels never fail on a busy Gemini: heard-only first take, then a silent second look later."""
import json

from diablo import db, llm, reel_lab


def _setup(monkeypatch, tmp_path, analyse):
    monkeypatch.setattr(db, "DB_PATH", tmp_path / "t.db")
    sent = []
    monkeypatch.setattr(reel_lab.telegram, "send", lambda m, **k: sent.append(str(m)))
    monkeypatch.setattr(reel_lab, "WORK", tmp_path / "work")

    def fake_fetch(url, dest):
        dest.mkdir(parents=True, exist_ok=True)
        (dest / "reel.info.json").write_text(json.dumps({"title": "AI receptionist demo", "description": "books calls"}))
        v = dest / "reel.mp4"
        v.write_bytes(b"x")
        return v
    monkeypatch.setattr(reel_lab, "fetch_link", fake_fetch)
    monkeypatch.setattr(reel_lab, "analyse", analyse)
    monkeypatch.setattr(reel_lab, "_companies", lambda: "- Sol Ventures")
    return sent


def _busy(*a, **k):
    raise RuntimeError("Gemini is overloaded right now (503)")


LAB = {"summary": "s", "hook": "h", "why_it_works": ["w"], "ideas": [], "recommendation": "r", "questions": ["q?"]}


def test_busy_gemini_gives_heard_take_and_queues_retry(monkeypatch, tmp_path):
    sent = _setup(monkeypatch, tmp_path, _busy)
    monkeypatch.setattr(reel_lab.telegram, "transcribe", lambda p: "we built an AI receptionist")
    seen = {}
    monkeypatch.setattr(llm, "backup_ready", lambda: True)
    monkeypatch.setattr(llm, "_backup", lambda prompt, *a: seen.setdefault("p", prompt) and json.dumps(LAB))
    assert reel_lab.start(url="https://www.instagram.com/reel/X/") == "asked"
    assert "AI receptionist" in seen["p"] and "books calls" in seen["p"]
    assert "overloaded" in sent[-1] and "Reel dissected" in sent[-1]
    with db.connect() as conn:
        job = json.loads(db.kv_get(conn, reel_lab.RETRY))
    assert job["url"].endswith("/reel/X/")
    assert reel_lab.current()["watched"] is False


def test_nothing_to_go_on_promises_later_never_asks_to_resend(monkeypatch, tmp_path):
    sent = _setup(monkeypatch, tmp_path, _busy)
    monkeypatch.setattr(reel_lab, "_post_text", lambda w: "")
    monkeypatch.setattr(reel_lab.telegram, "transcribe", lambda p: "")
    assert reel_lab.start(url="https://www.instagram.com/reel/Y/") == "later"
    assert "No need to send it again" in sent[-1] and "Try sending" not in sent[-1]


def test_second_look_is_silent_when_still_busy_and_sends_when_it_works(monkeypatch, tmp_path):
    sent = _setup(monkeypatch, tmp_path, _busy)
    reel_lab._queue_retry("https://www.instagram.com/reel/Z/", None, "")
    assert reel_lab.retry_pending() is False and sent == []
    monkeypatch.setattr(reel_lab, "analyse", lambda *a, **k: dict(LAB))
    assert reel_lab.retry_pending() is True
    assert "watched it properly" in sent[-1]
    with db.connect() as conn:
        assert not db.kv_get(conn, reel_lab.RETRY)
    assert reel_lab.current()["watched"] is True
