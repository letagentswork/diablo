"""More free brains (12 Dec): the FREELLMAPI_KEYS providers are also called directly, so one router being down
doesn't take every backup down with it."""
import pytest

from diablo import llm


@pytest.fixture
def calls(monkeypatch):
    seen = []

    def post(url, json=None, timeout=None, headers=None):
        seen.append((url, json["model"], headers["Authorization"]))
        ok = "groq" not in url  # groq is busy in this test
        body = {"choices": [{"message": {"content": '{"ok": true}'}}]} if ok else {}
        return type("R", (), {"status_code": 200 if ok else 429, "text": "busy", "json": lambda self: body,
                              "headers": {}})()

    monkeypatch.setattr(llm.requests, "post", post)
    monkeypatch.setattr(llm, "_pool_down", {})
    for k in ("LLM_FALLBACK_URL", "LLM_FALLBACK_KEY", "TELEGRAM_BOT_TOKEN", "FREE_KEY_CEREBRAS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FREE_KEY_GROQ", "test-groq")
    monkeypatch.setenv("FREE_KEY_NVIDIA", "test-nv")
    monkeypatch.setattr(llm, "pool", lambda: ["direct:groq", "direct:cerebras", "fallback", "direct:nvidia",
                                              "direct:nope", "relay"])
    return seen


def test_busy_brain_hands_over_to_the_next_direct_one(calls):
    assert llm._ask_pool("hi", "sys", 100, True) == '{"ok": true}'
    assert [c[0].split("/")[2] for c in calls] == ["api.groq.com", "integrate.api.nvidia.com"]
    assert calls[1][1] == llm.DIRECT["nvidia"][1] and calls[1][2] == "Bearer test-nv"
    assert llm._pool_down.get("direct:groq")  # rests 10 min; cerebras (no key) and unknown names are skipped


def test_model_override_and_readiness(calls, monkeypatch):
    assert llm._direct("direct:groq:llama-3.3-70b-versatile")[2] == "llama-3.3-70b-versatile"
    assert not llm._pool_ready("direct:cerebras") and not llm._pool_ready("relay")
    monkeypatch.setattr(llm, "pool", lambda: ["direct:cerebras"])
    with pytest.raises(RuntimeError, match="No free brain"):
        llm._ask_pool("hi", "sys", 100, False)


def test_backup_brain_exports_direct_keys(monkeypatch, tmp_path):
    from diablo import backup_brain

    env_file = tmp_path / "env"
    monkeypatch.setenv("GITHUB_ENV", str(env_file))
    monkeypatch.delenv("FREE_KEY_GROQ", raising=False)
    monkeypatch.setenv("FREELLMAPI_KEYS", "groq=gsk_test\nunknownco=x1\ngemini=skip")
    monkeypatch.setattr(backup_brain.subprocess, "run", lambda *a, **k: (_ for _ in ()).throw(OSError("no docker")))
    try:
        backup_brain.up(wait_s=0)
    except Exception:  # noqa: BLE001 - docker isn't here; the keys are exported before it starts
        pass
    text = env_file.read_text()
    assert "FREE_KEY_GROQ=gsk_test" in text and "UNKNOWNCO" not in text and "GEMINI" not in text


def test_failing_brains_not_in_configured_pool():
    # pa-test 13 Dec: the router "fallback" and direct:nvidia (default model) failed
    pool = llm.pool()
    assert "fallback" not in pool and "direct:nvidia" not in pool
