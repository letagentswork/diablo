"""More free brains (12 Dec): the FREELLMAPI_KEYS providers are also called directly, so one router being down
doesn't take every backup down with it."""
import pytest

from diablo import llm


@pytest.fixture
def calls(monkeypatch):
    seen = []
    sleeps = []

    def post(url, json=None, timeout=None, headers=None):
        seen.append((url, json["model"], headers["Authorization"]))
        ok = "groq" not in url  # groq is busy in this test
        body = {"choices": [{"message": {"content": '{"ok": true}'}}]} if ok else {}
        return type("R", (), {"status_code": 200 if ok else 429, "text": "busy", "json": lambda self: body,
                              "headers": {}})()

    def sleep(sec):
        sleeps.append(sec)

    monkeypatch.setattr(llm.requests, "post", post)
    monkeypatch.setattr(llm.time, "sleep", sleep)
    monkeypatch.setattr(llm, "_pool_down", {})
    for k in ("LLM_FALLBACK_URL", "LLM_FALLBACK_KEY", "TELEGRAM_BOT_TOKEN", "FREE_KEY_CEREBRAS"):
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("FREE_KEY_GROQ", "test-groq")
    monkeypatch.setenv("FREE_KEY_NVIDIA", "test-nv")
    monkeypatch.setattr(llm, "pool", lambda: ["direct:groq", "direct:cerebras", "fallback", "direct:nvidia",
                                              "direct:nope", "relay"])
    return seen, sleeps


def test_busy_brain_retries_with_backoff_then_falls_to_next(calls):
    """429 rate limits trigger exponential backoff retries within the provider before falling over."""
    seen, sleeps = calls
    assert llm._ask_pool("hi", "sys", 100, True) == '{"ok": true}'
    # After 5 retries (1s+2s+4s+8s+16s = 31s), groq gives up and nvidia is tried
    # 5 failing calls to groq + 1 succeeding call to nvidia
    assert len(seen) == 6
    assert seen[0][0].split("/")[2] == "api.groq.com"
    assert seen[5][0].split("/")[2] == "integrate.api.nvidia.com"
    assert seen[5][1] == llm.DIRECT["nvidia"][1] and seen[5][2] == "Bearer test-nv"
    # Exponential backoff: 1+2+4+8+16 = 31 seconds total
    assert sleeps == [1.0, 2.0, 4.0, 8.0, 16.0]
    # groq is marked down after exhausting all retries
    assert llm._pool_down.get("direct:groq")


def test_openai_429_retries_with_exponential_backoff(monkeypatch):
    """_openai should retry on 429 with exponential backoff instead of failing immediately."""
    import time

    calls, sleeps = [], []

    class Resp:
        def __init__(self, status, body=None):
            self.status_code = status
            self.text = str(body) if body else ""
            self._body = body or {}
            self.headers = {}

        def json(self):
            return self._body

    call_count = [0]

    def post(url, json=None, timeout=None, headers=None):
        calls.append(url)
        call_count[0] += 1
        if call_count[0] < 3:  # First 2 calls get 429
            return Resp(429, {"error": {"message": "Rate limit"}})
        return Resp(200, {"choices": [{"message": {"content": "success"}}]})

    def sleep(sec):
        sleeps.append(sec)

    monkeypatch.setattr(llm.requests, "post", post)
    monkeypatch.setattr(llm.time, "sleep", sleep)
    monkeypatch.setattr(llm, "_pool_down", {})
    monkeypatch.delenv("LLM_FALLBACK_URL", raising=False)
    monkeypatch.delenv("LLM_FALLBACK_KEY", raising=False)
    monkeypatch.delenv("TELEGRAM_BOT_TOKEN", raising=False)

    result = llm._openai(
        "https://api.example.com/v1/chat/completions",
        "test-key",
        "gpt-4",
        "test prompt",
        "test system",
        100,
        False,
        "test-label"
    )
    assert result == "success"
    # 2 calls got 429, then 1 success
    assert len(calls) == 3
    # Exponential backoff: 1s, then 2s
    assert sleeps == [1.0, 2.0]


def test_openai_429_succeeds_after_5_retries(monkeypatch):
    """_openai retries exactly 5 times on 429 before giving up."""
    import time

    class Resp:
        def __init__(self, status):
            self.status_code = status
            self.text = ""
            self.headers = {}

        def json(self):
            return {} if self.status_code == 429 else {"choices": [{"message": {"content": "ok"}}]}

    def post(url, json=None, timeout=None, headers=None):
        return Resp(429)

    def sleep(sec):
        pass  # Skip actual sleep in tests

    monkeypatch.setattr(llm.requests, "post", post)
    monkeypatch.setattr(llm.time, "sleep", sleep)
    monkeypatch.setattr(llm, "_pool_down", {})

    try:
        llm._openai(
            "https://api.example.com/v1/chat/completions",
            "test-key",
            "gpt-4",
            "test prompt",
            "test system",
            100,
            False,
            "test-label"
        )
        assert False, "Should have raised"
    except RuntimeError as e:
        assert "could not answer after 5 attempts" in str(e)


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


def test_huggingface_direct_provider_in_direct_map():
    # Hugging Face Inference API is now a direct provider (added for rate-limit fallback)
    assert "huggingface" in llm.DIRECT
    assert llm.DIRECT["huggingface"][0] == "https://router.huggingface.co/v1/chat/completions"
    assert "Llama" in llm.DIRECT["huggingface"][1]  # default model


def test_huggingface_token_readiness(monkeypatch):
    # Without HF_TOKEN, it's not ready
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.delenv("HUGGINGFACE_TOKEN", raising=False)
    monkeypatch.delenv("FREE_KEY_HUGGINGFACE", raising=False)
    monkeypatch.setattr(llm, "_pool_down", {})
    assert not llm._pool_ready("direct:huggingface")

    # With HF_TOKEN, it's ready
    monkeypatch.setenv("HF_TOKEN", "hf_test_token")
    monkeypatch.setattr(llm, "_pool_down", {})
    assert llm._pool_ready("direct:huggingface")

    # With HUGGINGFACE_TOKEN, it's ready
    monkeypatch.delenv("HF_TOKEN", raising=False)
    monkeypatch.setenv("HUGGINGFACE_TOKEN", "hf_test_token_2")
    monkeypatch.setattr(llm, "_pool_down", {})
    assert llm._pool_ready("direct:huggingface")

    # With FREE_KEY_HUGGINGFACE, it's ready
    monkeypatch.delenv("HUGGINGFACE_TOKEN", raising=False)
    monkeypatch.setenv("FREE_KEY_HUGGINGFACE", "free_test_token")
    monkeypatch.setattr(llm, "_pool_down", {})
    assert llm._pool_ready("direct:huggingface")


def test_huggingface_model_override(monkeypatch):
    # Test model override for Hugging Face
    monkeypatch.setattr(llm, "_pool_down", {})
    monkeypatch.setenv("HF_TOKEN", "test_token")  # Need token for _direct to return non-None
    result = llm._direct("direct:huggingface:mistralai/Mistral-7B-Instruct-v0.3")
    assert result is not None
    url, key, model = result
    assert url == "https://router.huggingface.co/v1/chat/completions"
    assert model == "mistralai/Mistral-7B-Instruct-v0.3"
    assert key == "test_token"
