"""Enzo: GitHub search filtering, LLM scoring, approval queue, install action (mocked HTTP)."""
from datetime import datetime, timedelta, timezone

import pytest

from diablo import db as dbmod
from diablo.agents import enzo
from diablo.money import ledger

NOW = datetime(2026, 11, 15, tzinfo=timezone.utc)


class Resp:
    def __init__(self, status=200, data=None):
        self.status_code, self._d, self.text = status, data or {}, ""

    def json(self):
        return self._d


def repo(name, lic="MIT", stars=100, pushed="2026-10-01T00:00:00Z", archived=False):
    return {"full_name": name, "html_url": f"https://github.com/{name}", "description": f"{name} desc",
            "license": {"spdx_id": lic} if lic else None, "stargazers_count": stars, "pushed_at": pushed,
            "archived": archived}


REPOS = [repo("a/remotion-3d", stars=500), repo("b/gpl-thing", lic="GPL-3.0"), repo("c/tiny", stars=5),
         repo("d/old", pushed="2024-01-01T00:00:00Z"), repo("e/archived", archived=True), repo("f/tts", lic="Apache-2.0")]


@pytest.fixture
def gh(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "DB_PATH", tmp_path / "t.db")
    monkeypatch.setenv("GITHUB_TOKEN", "tok")
    monkeypatch.setenv("GITHUB_REPOSITORY", "letagentswork/diablo")
    monkeypatch.setattr(enzo, "opts", lambda: {**enzo.DEFAULTS, "queries": ["remotion skill"],
                                               "code_queries": ["filename:SKILL.md remotion"]})
    calls = []

    def fake(method, path, **kw):
        calls.append((method, path, kw))
        if path == "search/repositories":
            assert "stars:>=20" in kw["params"]["q"]
            return Resp(200, {"items": REPOS})
        if path == "search/code":
            return Resp(200, {"items": [{"repository": {"full_name": "g/skill", "html_url": "https://github.com/g/skill"}}]})
        if path == "repos/g/skill":
            return Resp(200, repo("g/skill", lic="CC0-1.0", stars=40))
        if path.endswith("/issues"):
            return Resp(201, {"html_url": "https://github.com/letagentswork/diablo/issues/9"})
        return Resp(404)
    monkeypatch.setattr(enzo, "_gh", fake)
    return calls


def test_search_filters(gh):
    urls = [c["url"].rsplit("github.com/", 1)[1] for c in enzo.search_candidates(NOW)]
    assert urls == ["a/remotion-3d", "f/tts", "g/skill"]


def test_scout_scores_queues_and_install(gh, monkeypatch):
    from diablo import llm
    prompts = []

    def fake_json(prompt, **k):
        prompts.append(prompt)
        return [{"name": "remotion-3d", "url": "https://github.com/a/remotion-3d", "what_it_improves": "3D scenes",
                 "why": "Adds depth", "effort": "small", "risk": "low", "score": 9},
                {"name": "tts", "url": "https://github.com/f/tts", "what_it_improves": "voice", "why": "x",
                 "effort": "huge", "risk": "", "score": 5},
                {"name": "bogus", "url": "https://github.com/z/not-a-candidate", "score": 10}]
    monkeypatch.setattr(llm, "ask_json", fake_json)
    finds = enzo.scout(NOW)
    assert len(prompts) == 1 and [f["score"] for f in finds] == [9, 5]
    assert finds[1]["effort"] == "medium"
    pend = ledger.pending_approvals()
    assert len(pend) == 1 and pend[0]["action"] == "enzo.install" and pend[0]["title"].startswith("Install a/remotion-3d — 3D")
    assert enzo.morning() == "Enzo: 1 new skill to review"
    # Known finds are not proposed again.
    assert [c["url"] for c in enzo.search_candidates(NOW)] == ["https://github.com/g/skill"]
    assert ledger.decide(pend[0]["id"], True) == "done"
    post = [c for c in gh if c[0] == "POST"][0]
    assert post[1] == "repos/letagentswork/diablo/issues" and post[2]["json"]["labels"] == ["enzo"]
    assert post[2]["json"]["title"] == "Enzo: try a/remotion-3d"
    title, header, rows = enzo.sheet_tab()
    assert title == "Skills scout" and rows[0][7] == "approved_for_trial" and rows[0][8].endswith("/issues/9")
    assert enzo.morning() == ""


def test_tick_weekly_and_health(gh, monkeypatch):
    from diablo import llm
    monkeypatch.setattr(llm, "ask_json", lambda *a, **k: [])
    assert enzo.health()[0]["status"] == "green"
    assert enzo.tick(NOW)[0].startswith("Enzo: scouted")
    assert enzo.tick(NOW + timedelta(days=2)) == []
    monkeypatch.setattr(enzo, "scout", lambda now=None: 1 / 0)
    assert "failed" in enzo.tick(NOW + timedelta(days=8))[0]
    assert enzo.health()[0]["status"] == "amber"


def test_install_label_fallback(gh, monkeypatch):
    seen = []

    def fake(method, path, **kw):
        seen.append(dict(kw["json"]))
        return Resp(422) if "labels" in kw["json"] else Resp(201, {"html_url": "u"})
    monkeypatch.setattr(enzo, "_gh", fake)
    assert enzo.install({"name": "x", "url": "https://github.com/x/x"}) == "u" and len(seen) == 2
