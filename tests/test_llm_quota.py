"""Gemini free-tier 429s: switch to the lighter model instead of waiting, and stop on a spent daily quota."""
import pytest

from diablo import llm


class _Resp:
    def __init__(self, status, body):
        self.status_code, self._body, self.text = status, body, str(body)

    def json(self):
        return self._body

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(self.status_code)


def _limit(quota_id, delay="30s"):
    return _Resp(429, {"error": {"code": 429, "details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure", "violations": [{"quotaId": quota_id}]},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]}})


OK = _Resp(200, {"candidates": [{"content": {"parts": [{"text": "hi"}]}}]})


@pytest.fixture
def gemini(monkeypatch):
    calls, sleeps = [], []
    monkeypatch.setattr(llm, "_slow_models", set())
    monkeypatch.setattr(llm, "_cooldown_until", 0.0)
    monkeypatch.setattr(llm, "TEAM_MODE", False)
    monkeypatch.setattr(llm, "env", lambda *a, **k: "key")
    monkeypatch.setattr(llm, "settings", lambda: {"models": {"fast": "lite"}})
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)

    def run(*responses):
        queue = list(responses)
        monkeypatch.setattr(llm.requests, "post", lambda url, **kw: calls.append(url) or queue.pop(0))
        return llm._gemini("p", "", "flash", 100, False)
    return run, calls, sleeps


def test_quota_reason_reads_google_details():
    assert llm._quota_reason(_limit("GenerateRequestsPerDayPerProjectPerModel-FreeTier", "37s")) == (
        "GenerateRequestsPerDayPerProjectPerModel-FreeTier", 37.0)
    assert llm._quota_reason(_Resp(429, {})) == ("unknown", 0.0)


def test_per_minute_limit_switches_to_lite_with_backoff(gemini):
    run, calls, sleeps = gemini
    assert run(_limit("GenerateRequestsPerMinutePerProjectPerModel-FreeTier"), OK) == "hi"
    assert "flash:" in calls[0] and "lite:" in calls[1] and sleeps == [30.0]
    assert "flash" not in llm._slow_models  # next call tries the main model again


def test_daily_limit_skips_main_model_for_the_run(gemini):
    run, calls, sleeps = gemini
    run(_limit("GenerateRequestsPerDayPerProjectPerModel-FreeTier"), OK)
    assert "flash" in llm._slow_models and sleeps == []  # no waiting on a spent day


def test_both_daily_limits_spent_stops_at_once(gemini):
    run, calls, sleeps = gemini
    day = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
    with pytest.raises(RuntimeError, match="rate-limiting"):
        run(_limit(day), _limit(day))
    assert len(calls) == 2 and sleeps == []
    assert llm._cooldown_until > 0


def test_busy_model_hands_over_to_the_next_instead_of_waiting_minutes(gemini):
    run, calls, sleeps = gemini
    busy = _Resp(503, {"error": {"code": 503, "message": "The model is overloaded"}})
    assert run(busy, busy, OK) == "hi"
    assert "flash:" in calls[0] and "flash:" in calls[1] and "lite:" in calls[2]
    assert sum(sleeps) <= 15


def test_overload_is_reported_as_overload_not_rate_limit(gemini):
    run, calls, _ = gemini
    busy = _Resp(503, {})
    with pytest.raises(RuntimeError, match="overloaded"):
        run(*[busy] * 20)
    assert llm._cooldown_until == 0.0  # a busy Google is no reason to stop all AI work for 15 minutes


def test_chain_walks_every_video_model(monkeypatch):
    monkeypatch.setattr(llm, "_slow_models", set())
    monkeypatch.setattr(llm, "_cooldown_until", 0.0)
    monkeypatch.setattr(llm, "TEAM_MODE", False)
    monkeypatch.setattr(llm, "env", lambda *a, **k: "key")
    monkeypatch.setattr(llm, "settings", lambda: {"models": {"fast": "lite"}})
    monkeypatch.setattr(llm.time, "sleep", lambda s: None)
    day = _limit("GenerateRequestsPerDayPerProjectPerModel-FreeTier")
    queue, calls = [day, _Resp(404, {}), day, OK], []
    monkeypatch.setattr(llm.requests, "post", lambda url, **kw: calls.append(url) or queue.pop(0))
    assert llm._gemini("p", "", "a", 100, True, chain=["b", "c", "d"]) == "hi"
    assert [u.split("/models/")[1].split(":")[0] for u in calls] == ["a", "b", "c", "d"]


def test_same_question_is_answered_from_memory_even_while_rate_limited(gemini, monkeypatch):
    run, calls, _ = gemini
    assert run(OK) == "hi"
    monkeypatch.setattr(llm, "_cooldown_until", llm.time.time() + 60)
    assert run() == "hi" and len(calls) == 1
    with pytest.raises(RuntimeError, match="rate-limiting"):  # a new question still waits
        llm._gemini("another", "", "flash", 100, False)


def test_bad_json_is_not_remembered(gemini, monkeypatch):
    replies = [_Resp(200, {"candidates": [{"content": {"parts": [{"text": t}]}}]}) for t in ("[1,", "[1]")]
    monkeypatch.setattr(llm.requests, "post", lambda url, **kw: replies.pop(0))
    assert [llm._gemini("p", "", "flash", 100, True) for _ in range(3)] == ["[1,", "[1]", "[1]"]


def test_json_with_raw_newlines_inside_strings_is_accepted():
    assert llm.extract_json('{"title": "line one\nline two"}') == {"title": "line one\nline two"}


def _gemini_no_fallback(monkeypatch, delay):
    calls, sleeps = [], []
    monkeypatch.setattr(llm, "_slow_models", set())
    monkeypatch.setattr(llm, "_cooldown_until", 0.0)
    monkeypatch.setattr(llm, "TEAM_MODE", False)
    monkeypatch.setattr(llm, "env", lambda *a, **k: "key")
    monkeypatch.setattr(llm, "settings", lambda: {"models": {}})  # no fallback model
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)

    def run(*responses):
        queue = list(responses)
        monkeypatch.setattr(llm.requests, "post", lambda url, **kw: calls.append(url) or queue.pop(0))
        return llm._gemini("p", "", "flash", 100, False)

    return run, calls, sleeps


def test_per_minute_429_retries_the_same_model_with_exponential_backoff(gemini, monkeypatch):
    run, calls, sleeps = _gemini_no_fallback(monkeypatch, "1s")
    limit = _limit("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "1s")
    OK = _Resp(200, {"candidates": [{"content": {"parts": [{"text": "hi"}]}}]})
    assert run(limit, limit, OK) == "hi"
    # stayed on flash (no fallback to lite): 3 tries, all on the same model
    assert [u.split("/models/")[1].split(":")[0] for u in calls] == ["flash"] * 3
    # 1s, then 2s: exponential backoff that clears the queue instead of failing fast
    assert sleeps == [1.0, 2.0]


def test_per_minute_429_honors_the_server_retry_delay(gemini, monkeypatch):
    run, calls, sleeps = _gemini_no_fallback(monkeypatch, "40s")
    limit = _limit("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "40s")
    OK = _Resp(200, {"candidates": [{"content": {"parts": [{"text": "hi"}]}}]})
    assert run(limit, limit, OK) == "hi"
    assert [u.split("/models/")[1].split(":")[0] for u in calls] == ["flash"] * 3
    # Google's retryDelay wins over the exponential when it's larger
    assert sleeps == [40.0, 40.0]


def test_per_minute_429_capped_at_60_seconds(gemini, monkeypatch):
    run, calls, sleeps = _gemini_no_fallback(monkeypatch, "1s")
    limit = _limit("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "1s")
    # never succeeds: backoff grows but never exceeds 60 s
    with pytest.raises(RuntimeError, match="rate-limiting"):
        run(*([limit] * 10))
    assert all(s <= 60 for s in sleeps)
