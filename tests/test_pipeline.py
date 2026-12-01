"""Offline tests: no API keys needed. Run with:  python -m pytest -q"""
import json

import pytest

from diablo import db as dbmod
from diablo import llm
from diablo.agents import hooks, research, script, strategy


@pytest.fixture(autouse=True)
def temp_db(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "test.db")
    monkeypatch.setattr(script, "GUIDES_DIR", tmp_path / "guides")
    monkeypatch.setattr(hooks, "transcribe_opening", lambda url, seconds=8: None)


def reel(i, views, likes=100):
    return {"id": str(i), "media_type": "VIDEO", "media_product_type": "REELS", "view_count": views,
            "like_count": likes, "comments_count": 5, "caption": f"caption {i}", "permalink": f"https://ig/{i}"}


def test_extract_json_handles_fences_and_prose():
    assert llm.extract_json('Sure!\n```json\n{"a": 1}\n```') == {"a": 1}
    assert llm.extract_json('here: [1, 2] done') == [1, 2]


def test_outlier_needs_10x_median_and_min_views():
    posts = [reel(i, 10_000) for i in range(9)] + [reel(99, 150_000)]
    scored = research.score_posts(posts, multiplier=10, min_views=20_000, min_reels=6)
    outliers = [p for p in scored if p["is_outlier"]]
    assert [p["id"] for p in outliers] == ["99"]
    assert outliers[0]["multiplier"] == 15.0


def test_small_accounts_are_not_outliers():
    posts = [reel(i, 100) for i in range(9)] + [reel(99, 5_000)]  # 50x but only 5k views
    assert not any(p["is_outlier"] for p in research.score_posts(posts, 10, 20_000, 6))


def test_falls_back_to_likes_without_views():
    posts = [{**reel(i, None, likes=200)} for i in range(9)] + [{**reel(99, None, likes=5_000)}]
    scored = research.score_posts(posts, 10, 20_000, 6)
    assert scored[-1]["metric"] == "like_count" and scored[-1]["is_outlier"]


def test_full_brain_pipeline_with_fakes(monkeypatch):
    from diablo.config import settings
    monkeypatch.setitem(settings()["content"], "keyword_pool", [])
    accounts = {"alpha": [reel(i, 8_000) for i in range(9)] + [reel(500, 200_000)]}
    monkeypatch.setattr(research, "fetch_account", lambda u, limit: {"media": {"data": accounts.get(u, [])}})

    calls = {"script": 0}

    def fake_ask_json(prompt, **kw):
        if "analyse viral short-form videos" in prompt:
            return [{"media_id": "500", "hook": "Steal my AI agent that books meetings while I sleep",
                     "hook_type": "result_first", "template": "Steal my AI agent that [result] while I [rest]",
                     "topic": "AI agent that books sales meetings", "summary": "Automates meeting booking"}]
        if "content strategist" in prompt:
            return {"idea_id": 1, "topic": "AI agent that books meetings", "angle": "Free n8n + Gmail build",
                    "keyword": "book it!", "preferred_hook_type": "result_first", "why": "15x outlier"}
        if "faceless short-form video script" in prompt:
            calls["script"] += 1
            per = 25 if calls["script"] == 1 else 14  # first draft too long (200 words), second 112 words
            return {"title": "AI agent books my meetings", "hook": "Steal my AI agent...",
                    "scenes": [{"narration": "word " * per, "visual": {"type": "orbit", "says": "hi"}, "on_screen_text": "Meet Max"}
                               for _ in range(8)],
                    "caption": "Comment BOOKIT", "hashtags": ["#ai"], "claims": ["n8n has a free self-hosted version"]}
        if "strict fact-checker" in prompt:
            return {"passed": True, "issues": [], "sources": []}
        raise AssertionError("unexpected prompt")

    monkeypatch.setattr(llm, "ask_json", fake_ask_json)
    monkeypatch.setattr(llm, "ask", lambda prompt, **kw: "# Guide\n1. Do the thing")

    out = research.run(["alpha"])
    assert len(out) == 1
    assert hooks.run() == 1
    reel_id = strategy.run()
    result = script.write(reel_id)

    assert result["status"] == "scripted"
    assert calls["script"] == 2, "too-long first draft should be rewritten"
    with dbmod.connect() as db:
        r = db.execute("SELECT * FROM reels WHERE id=?", (reel_id,)).fetchone()
        assert r["keyword"] == "BOOKIT"  # (fixed_keyword cleared in this test)
        assert json.loads(r["script_json"])["title"] == "AI agent books my meetings"
        assert db.execute("SELECT status FROM content_map WHERE id=1").fetchone()[0] == "made"


def test_keyword_pool_rotates(monkeypatch, tmp_path):
    from diablo import db as dbmod2
    from diablo.agents import strategy as strat
    from diablo.config import settings

    monkeypatch.setattr(dbmod2, "DB_PATH", tmp_path / "k.db")
    monkeypatch.setitem(settings()["content"], "keyword_pool", ["GUIDE", "LINK", "PROMPT"])
    picks = iter(["book it!", "LINK", "LINK", "PROMPT"])
    monkeypatch.setattr(strat.llm, "ask_json", lambda p, **k: {"idea_id": 0, "topic": "t", "angle": "a", "keyword": next(picks)})
    got = []
    for n in range(4):
        rid = strat.run(manual_topic=f"Topic {n}")
        with dbmod2.connect() as db:
            got.append(db.execute("SELECT keyword FROM reels WHERE id=?", (rid,)).fetchone()[0])
    assert all(k in ("GUIDE", "LINK", "PROMPT") for k in got)
    assert got[1] == "LINK" and got[2] != "LINK"  # never the same word twice in a row
