"""FreeLLMAPI backup brain, Strix security check and Agent Reach wrappers."""
import pytest

from diablo import backup_brain, llm, reach, security


class _R:
    def __init__(self, status, data=None, text=""):
        self.status_code, self._data, self.text, self.headers = status, data or {}, text, {}

    def json(self):
        return self._data


def test_parse_keys_skips_gemini_and_junk(monkeypatch):
    from diablo import relay
    monkeypatch.delenv("FREELLMAPI_KEYS", raising=False)
    monkeypatch.setattr(relay, "url", lambda: None)  # no keys and no relay: the backup brain stays off
    keys = backup_brain.parse_keys("groq=gsk_1\n# note\ngoogle=AIza\nbad line\ncerebras = csk-2\n")
    assert [k["platform"] for k in keys] == ["groq", "cerebras"] and keys[1]["key"] == "csk-2"
    assert backup_brain.up()["backup_brain"].startswith("off")


def test_backup_used_when_gemini_rate_limited(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_URL", "http://127.0.0.1:3001/v1")
    monkeypatch.setenv("LLM_FALLBACK_KEY", "freellmapi-x")
    monkeypatch.setattr(llm, "_backup_down_until", 0.0)
    monkeypatch.setattr(llm, "settings", lambda: {"models": {"smart": "g", "fast": "f"}})
    monkeypatch.setattr(llm, "_gemini", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("rate-limiting")))
    sent = {}

    def post(url, json=None, headers=None, timeout=None):
        sent.update(url=url, body=json, auth=headers["Authorization"])
        return _R(200, {"choices": [{"message": {"content": "hi"}}]})
    monkeypatch.setattr(llm.requests, "post", post)
    assert llm.ask("q") == "hi"
    assert sent["url"].endswith("/v1/chat/completions") and sent["body"]["model"] == "auto"
    assert sent["auth"] == "Bearer freellmapi-x"


def test_team_uses_backup_first(monkeypatch):
    monkeypatch.setenv("LLM_FALLBACK_URL", "http://x/v1")
    monkeypatch.setenv("LLM_FALLBACK_KEY", "k")
    monkeypatch.setattr(llm, "_backup_down_until", 0.0)
    monkeypatch.setattr(llm, "TEAM_MODE", True)
    monkeypatch.setattr(llm, "settings", lambda: {"models": {"smart": "g"}})
    monkeypatch.setattr(llm, "_gemini", lambda *a, **k: pytest.fail("Gemini quota is for reels"))
    monkeypatch.setattr(llm.requests, "post", lambda *a, **k: _R(200, {"choices": [{"message": {"content": "ok"}}]}))
    assert llm.ask("q") == "ok"


def test_no_backup_means_gemini_errors_surface(monkeypatch):
    monkeypatch.delenv("LLM_FALLBACK_URL", raising=False)
    monkeypatch.setattr(llm, "settings", lambda: {"models": {"smart": "g"}})
    monkeypatch.setattr(llm, "_gemini", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("rate-limiting")))
    with pytest.raises(RuntimeError):
        llm.ask("q")


def test_security_targets_only_own_sites(monkeypatch):
    monkeypatch.setattr(security, "settings", lambda: {"security": {"sites": ["https://www.offdefault.in"]}})
    assert security.resolve_target("repo") == "./"
    assert security.resolve_target("https://www.offdefault.in/") == "https://www.offdefault.in/"
    with pytest.raises(ValueError):
        security.resolve_target("https://someone-else.com")


def test_security_env_prefers_backup(monkeypatch):
    monkeypatch.setattr(security, "settings", lambda: {"security": {"model": "gemini-2.5-flash"}})
    monkeypatch.setenv("GEMINI_API_KEY", "AIza")
    monkeypatch.delenv("LLM_FALLBACK_URL", raising=False)
    e = security.strix_env()
    assert e["STRIX_LLM"] == "openai/gemini-2.5-flash" and "generativelanguage" in e["LLM_API_BASE"]
    assert e["STRIX_TELEMETRY"] == "0"
    monkeypatch.setenv("LLM_FALLBACK_URL", "http://127.0.0.1:3001/v1")
    monkeypatch.setenv("LLM_FALLBACK_KEY", "k")
    e = security.strix_env()
    assert e["STRIX_LLM"] == "openai/auto" and e["LLM_API_BASE"] == "http://127.0.0.1:3001/v1"


def test_security_findings(tmp_path):
    (tmp_path / "vulns").mkdir()
    (tmp_path / "vulns" / "a.md").write_text("# HIGH: SQL injection in /login\nbody\n## Notes\n### low - verbose errors\n")
    assert security.findings(tmp_path) == ["HIGH: SQL injection in /login", "low - verbose errors"]


def test_reach_is_safe_without_install(monkeypatch):
    monkeypatch.setattr(reach.shutil, "which", lambda name: None)
    assert reach.search("ai agents") == [] and reach.read("https://example.com") == ""
    assert reach._items({"ok": True, "items": [{"title": "t", "url": "u"}]}) == [{"title": "t", "url": "u"}]
    assert reach._items({"ok": False, "error": "x"}) == []
    assert reach.title_url({"title": " A  b ", "link": "https://x"}) == ("A b", "https://x")
