"""One interface over the model provider; returns text or parsed JSON.

Default is Google's Gemini API free tier ($0). Claude is kept as an optional paid upgrade:
set models.provider: claude in settings.yaml and ANTHROPIC_API_KEY in .env.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time

import requests

from .config import env, settings

log = logging.getLogger("diablo.llm")
GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
_claude = None
_slow_models: set[str] = set()  # models that timed out or ran out of free quota this run; use the lighter one
_cache: dict[str, str] = {}  # this run's Gemini answers: the same question again costs no free quota
CACHE_SIZE = 100


def _quota_reason(r) -> tuple[str, float]:
    """Which free-tier limit a Gemini 429 hit (per minute or per day) and how long Google says to wait."""
    try:
        details = r.json().get("error", {}).get("details", [])
    except ValueError:
        return "unknown", 0.0
    quota, wait = "unknown", 0.0
    for d in details:
        for v in d.get("violations", []) or []:
            quota = v.get("quotaId") or v.get("quotaMetric") or quota
        delay = d.get("retryDelay")
        if isinstance(delay, str) and delay.endswith("s"):
            try:
                wait = float(delay[:-1])
            except ValueError:
                pass
    return quota, wait


def extract_json(text: str):
    """Pull the first JSON object or array out of a model reply."""
    fence = re.search(r"```(?:json)?\s*(.*?)```", text, re.S)
    if fence:
        text = fence.group(1)
    start = min((i for i in (text.find("{"), text.find("[")) if i != -1), default=-1)
    if start == -1:
        raise ValueError(f"No JSON found in model reply: {text[:200]!r}")
    obj, _ = json.JSONDecoder(strict=False).raw_decode(text[start:])  # free models put raw newlines in strings
    return obj


def _note(model: str, status: int) -> None:
    """Tell Valkyrie (the doctor) about every Gemini call, so free-quota trouble shows early."""
    try:
        from .agents import valkyrie

        valkyrie.note_llm_call(model, ok=status < 400, rate_limited=status == 429)
    except Exception:  # noqa: BLE001 - never let bookkeeping break a call
        pass


_cooldown_until = 0.0  # set after Gemini keeps rate-limiting; calls fail fast until then


def _backoff(attempt: int, wait: float) -> float:
    """How long to sleep before retrying the same model after a per-minute 429.

    Honors Google's retryDelay first, then doubles with each retry, capped at 60 s,
    so a rate-limited Gemini call clears the queue instead of hammering the API."""
    return min(60, max(wait, 2 ** attempt))


TEAM_MODE = False  # True while the business/growth agents run (team.tick_all); reels never count


def _check_cooldown() -> None:
    if time.time() < _cooldown_until:
        raise RuntimeError("Gemini free tier is rate-limiting; try again in a few minutes.")
    if TEAM_MODE:
        _team_budget()


def _team_budget() -> None:
    """The team shares a small daily allowance of the free Gemini quota so reels always come first."""
    from datetime import datetime, timezone

    from . import db
    from .config import settings

    cap = int(settings().get("team", {}).get("llm_calls_per_day", 20))
    key = "team_llm_calls:" + datetime.now(timezone.utc).date().isoformat()
    with db.connect() as conn:
        used = int(db.kv_get(conn, key, "0") or 0)
        if used >= cap:
            raise RuntimeError(f"Team AI allowance used for today ({cap} calls); trying again tomorrow.")
        db.kv_set(conn, key, str(used + 1))


def _gemini(prompt: str, system: str, model: str, max_tokens: int, want_json: bool, image: dict | list | None = None,
            tools: list | None = None, chain: list[str] | None = None) -> str:
    """Ask Gemini. `chain` lists models to move on to (each has its own free allowance and its own load);
    default: the "fast" model. Busy (5xx), timed-out, missing or rate-limited models hand over to the next one."""
    parts = [{"text": prompt}]
    for img in reversed(image if isinstance(image, list) else [image] if image else []):  # one image or several
        parts.insert(0, {"inline_data": img})
    body = {
        "contents": [{"role": "user", "parts": parts}],
        "systemInstruction": {"parts": [{"text": system}]},
        # Gemini's thinking counts against this limit, so keep plenty of room or long JSON gets cut off.
        "generationConfig": {"maxOutputTokens": max(max_tokens, 8192), "temperature": 0.7},
    }
    if want_json:
        body["generationConfig"]["responseMimeType"] = "application/json"
    if tools:
        body["tools"] = tools
    # Cap thinking so the stronger model answers in seconds instead of timing out.
    body["generationConfig"]["thinkingConfig"] = {"thinkingBudget": 2048}
    fallback = settings()["models"].get("fast")
    key = hashlib.sha256(json.dumps([model, chain, body], sort_keys=True).encode()).hexdigest()
    if key in _cache:  # before the cooldown: a known answer is still good while Gemini is rate-limiting
        return _cache[key]
    if not model.startswith("gemma"):  # Gemma has its own, much larger free allowance
        _check_cooldown()
    wanted = [m for m in dict.fromkeys([model, *(chain if chain is not None else [fallback])]) if m]
    live = [m for m in wanted if m not in _slow_models] or wanted[-1:]
    i, fails, last = 0, 0, ""

    def next_model() -> bool:
        nonlocal i, fails
        if i + 1 < len(live):
            i, fails = i + 1, 0
            return True
        return False

    for _ in range(4 + 2 * len(live)):
        model = live[i]
        try:
            r = requests.post(
                GEMINI_URL.format(model=model),
                headers={"x-goog-api-key": env("GEMINI_API_KEY") or ""},  # never in the URL: errors print URLs
                json=_gemma_body(body) if model.startswith("gemma") else body,
                timeout=60 if TEAM_MODE else 150,  # an agent's turn is cut at 120 s: leave time for the next brain
            )
        except requests.RequestException as e:  # slow or dropped: hand over to the next model
            log.warning("Gemini %s timed out (%s)", model, e)
            last = "timed out"
            if next_model():
                _slow_models.add(model)
            else:
                time.sleep(5)
            continue
        _note(model, r.status_code)
        if r.status_code == 400 and "thinking" in r.text.lower() and "thinkingConfig" in body["generationConfig"]:
            body["generationConfig"].pop("thinkingConfig")  # this model doesn't take a thinking budget
            continue
        if r.status_code == 404 and next_model():  # model retired or renamed
            log.warning("Gemini %s not found; trying %s", model, live[i])
            continue
        if r.status_code == 429:
            # Every model has its own free allowance: switch instead of waiting on a spent one.
            quota, wait = _quota_reason(r)
            log.warning("Gemini %s rate-limited (%s, retry in %.0fs)", model, quota, wait)
            last = "429"
            if "PerDay" in quota:
                _slow_models.add(model)  # spent for today: skip it for the rest of this run
            if next_model():
                if "PerDay" not in quota:  # a spent day won't come back: hand over at once
                    time.sleep(_backoff(fails, wait))  # exponential backoff before switching models
                    fails += 1
                continue
            if "PerDay" in quota:
                break  # today's allowance is gone: retrying only burns Actions minutes
            time.sleep(_backoff(fails, wait))
            fails += 1
            continue
        if r.status_code in (500, 502, 503, 504):  # Google is overloaded: one quick retry, then the next model
            log.warning("Gemini %s busy (%s)", model, r.status_code)
            last = str(r.status_code)
            fails += 1
            if fails >= 2 and next_model():
                continue
            if fails >= 4:
                break
            time.sleep(min(30, 5 * 2**fails))
            continue
        r.raise_for_status()
        cands = r.json().get("candidates", [])
        if not cands:
            raise RuntimeError(f"Gemini returned no answer: {r.text[:300]}")
        text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []))
        _remember(key, text, want_json)
        return text
    if last == "429" and not model.startswith("gemma"):
        global _cooldown_until
        _cooldown_until = time.time() + 15 * 60  # stop hammering: the rest of this run skips LLM work
        raise RuntimeError("Gemini free tier is rate-limiting; try again in a few minutes.")
    raise RuntimeError(f"Gemini is overloaded right now ({last or 'no answer'}); try again in a few minutes.")


def _remember(key: str, text: str, want_json: bool) -> None:
    """Keep a usable answer only: an empty or cut-off JSON reply must be asked again, not replayed."""
    if not text.strip():
        return
    if want_json:
        try:
            extract_json(text)
        except ValueError:
            return
    if len(_cache) >= CACHE_SIZE:
        _cache.pop(next(iter(_cache)))  # oldest first
    _cache[key] = text


def _gemma_body(body: dict) -> dict:
    """Gemma on the Gemini API takes no system instruction, JSON mode or thinking budget."""
    b = json.loads(json.dumps(body))
    sys_text = "".join(p.get("text", "") for p in (b.pop("systemInstruction", {}) or {}).get("parts", []))
    if sys_text:
        b["contents"][0]["parts"][-1]["text"] = sys_text + "\n\n" + b["contents"][0]["parts"][-1]["text"]
    gc = b["generationConfig"]
    gc.pop("responseMimeType", None)
    gc.pop("thinkingConfig", None)
    gc["maxOutputTokens"] = min(gc.get("maxOutputTokens", 8192), 8192)
    b.pop("tools", None)
    return b


def _claude_ask(prompt: str, system: str, model: str, max_tokens: int) -> str:
    global _claude
    if _claude is None:
        import anthropic

        _claude = anthropic.Anthropic(api_key=env("ANTHROPIC_API_KEY"))
    resp = _claude.messages.create(
        model=model, max_tokens=max_tokens, system=system,
        messages=[{"role": "user", "content": prompt}],
    )
    return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")


# ---------------------------------------------------------------- backup brain (FreeLLMAPI or any OpenAI-style endpoint)
# Set by the workflow when FreeLLMAPI runs beside the job (diablo/backup_brain.py), or by hand as secrets.
# The team's agents use it first so the Gemini quota stays free for reels; everything falls back to it when
# Gemini is rate-limited. Grounded search and image checks stay on Gemini.

_backup_down_until = 0.0


def backup_ready() -> bool:
    return bool(os.environ.get("LLM_FALLBACK_URL") and os.environ.get("LLM_FALLBACK_KEY")) and \
        time.time() >= _backup_down_until


GITHUB_MODELS_URL = "https://models.github.ai/inference/chat/completions"
# Free OpenAI-style APIs called DIRECTLY (12 Dec: a reel failed when Gemini and the FreeLLMAPI router were both down;
# each of these has its own free allowance). Keys are the owner's FREELLMAPI_KEYS lines, exported per provider by
# backup_brain as FREE_KEY_<PROVIDER>. Pool name "direct:<provider>" or "direct:<provider>:<model>".
DIRECT = {
    "groq": ("https://api.groq.com/openai/v1/chat/completions", "openai/gpt-oss-120b"),
    "cerebras": ("https://api.cerebras.ai/v1/chat/completions", "gpt-oss-120b"),
    "nvidia": ("https://integrate.api.nvidia.com/v1/chat/completions", "z-ai/glm-5.3-flash"),  # llama-3.3 retired Aug 2026
    "openrouter": ("https://openrouter.ai/api/v1/chat/completions", "meta-llama/llama-3.3-70b-instruct:free"),
    "mistral": ("https://api.mistral.ai/v1/chat/completions", "mistral-small-latest"),
    "sambanova": ("https://api.sambanova.ai/v1/chat/completions", "Meta-Llama-3.3-70B-Instruct"),
    "ovh": ("https://oai.endpoints.kepler.ai.cloud.ovh.net/v1/chat/completions", "Meta-Llama-3_3-70B-Instruct"),
    "huggingface": ("https://router.huggingface.co/v1/chat/completions", "meta-llama/Llama-3.3-70B-Instruct"),  # HF Inference API
}


def _direct(name: str) -> tuple[str, str, str] | None:
    """(url, key, model) for "direct:<provider>[:<model>]", or None without a key."""
    _, prov, *model = name.split(":", 2)
    if prov not in DIRECT:
        return None
    key = os.environ.get(f"FREE_KEY_{prov.upper()}")
    if prov == "huggingface":
        # Hugging Face uses HF_TOKEN or HUGGINGFACE_TOKEN as env var
        key = key or os.environ.get("HF_TOKEN") or os.environ.get("HUGGINGFACE_TOKEN")
    return (DIRECT[prov][0], key, model[0] if model else DIRECT[prov][1]) if key else None


def _relay() -> tuple[str, str] | None:
    """Cloudflare Workers AI through Diablo's own Worker (free tier): an independent brain in every job."""
    if not os.environ.get("TELEGRAM_BOT_TOKEN"):
        return None
    try:
        from . import relay

        base = relay.url()
        return (f"{base}/v1/chat/completions", relay.secret()) if base else None
    except Exception:  # noqa: BLE001
        return None
_pool_down: dict[str, float] = {}  # brain -> unix time it may be tried again


def pool() -> list[str]:
    """Free text brains, in order. "gemini:<model>" (own allowance on the Gemini key, e.g. Gemma),
    "github:<model>" (GitHub Models, free with the Actions token), "fallback" (FreeLLMAPI / Workers AI relay)."""
    return list(settings()["models"].get("pool") or ["fallback", "github:openai/gpt-4.1-mini"])


def _pool_ready(name: str) -> bool:
    return time.time() >= _pool_down.get(name, 0) and _available(name)


def _available(name: str) -> bool:
    """Set up on this machine (key present), resting or not."""
    if name == "fallback":
        return backup_ready()
    if name.startswith("github:"):
        return bool(os.environ.get("GITHUB_TOKEN") and os.environ.get("GITHUB_ACTIONS"))
    if name.startswith("gemini:"):
        return bool(env("GEMINI_API_KEY"))
    if name.startswith("direct:"):
        return _direct(name) is not None
    if name == "relay":
        return _relay() is not None and not str(os.environ.get("LLM_FALLBACK_URL", "")).startswith(_relay()[0][:-20])
    return False


def _call_pool(name: str, prompt: str, system: str, max_tokens: int, want_json: bool) -> str:
    if name == "fallback":
        return _backup(prompt, system, max_tokens, want_json)
    if name.startswith("github:"):
        return _openai(GITHUB_MODELS_URL, os.environ["GITHUB_TOKEN"], name.split(":", 1)[1], prompt, system,
                       max_tokens, want_json, label=name)
    if name.startswith("direct:"):
        url, key, model = _direct(name)
        return _openai(url, key, model, prompt, system, max_tokens, want_json, label=name)
    if name == "relay":
        url, key = _relay()
        return _openai(url, key, "auto", prompt, system, max_tokens, want_json, label=name)
    return _gemini(prompt, system, name.split(":", 1)[1], max_tokens, want_json, chain=[])


def _ask_pool(prompt: str, system: str, max_tokens: int, want_json: bool) -> str:
    """Try every free brain in the pool. Raises RuntimeError when none answers."""
    errors = []
    for name in _ranked():
        if not _pool_ready(name):
            continue
        try:
            text = _call_pool(name, prompt, system, max_tokens, want_json)
            _used(name, True)
            return text
        except (RuntimeError, requests.RequestException, KeyError, TypeError) as e:
            _pool_down[name] = time.time() + 10 * 60
            _used(name, False)
            errors.append(f"{name}: {str(e)[:80]}")
    raise RuntimeError("No free brain answered: " + "; ".join(errors or ["none configured"]))


# ---------------------------------------------------------------- which brains earn their place (weekly test, owner's no. 48)

CHECK = ('A shop sold 17 cups on Monday and 26 cups on Tuesday. Reply with JSON only: '
         '{"total": <cups sold on both days together>, "busier_day": "<Monday or Tuesday>"}')
KEEP_WORKING = 2  # a brain is only dropped while at least this many others passed their last check
MIN_USES = 10     # calls + checks before a brain's place in the line may change


def _brains() -> dict[str, dict]:
    """{brain: its record}. One kv row each (brain:<name>): checks [[when, passed, seconds]...], use [ok, failed], out."""
    from . import db

    try:
        with db.connect() as conn:
            rows = conn.execute("SELECT key, value FROM kv WHERE key LIKE 'brain:%'").fetchall()
        return {k[6:]: json.loads(v) for k, v in rows}
    except Exception:  # noqa: BLE001 - no memory here: the configured order
        return {}


def _save_brain(name: str, rec: dict) -> None:
    from . import db

    try:
        with db.connect() as conn:
            db.kv_set(conn, f"brain:{name}", json.dumps(rec))
    except Exception:  # noqa: BLE001 - bookkeeping never costs an answer
        pass


def _used(name: str, ok: bool) -> None:
    rec = _brains().get(name, {})
    good, bad = rec.get("use", [0, 0])
    if good + bad >= 200:  # the last weeks count more than December
        good, bad = good // 2, bad // 2
    _save_brain(name, {**rec, "use": [good + ok, bad + (not ok)]})


def dropped() -> set[str]:
    """Brains in the pool that failed their checks and are skipped until a check passes again."""
    recs = _brains()
    return {n for n in pool() if recs.get(n, {}).get("out")}


def _ranked() -> list[str]:
    """The pool without dropped brains, the most reliable first, then the fastest. A brain with too little data keeps
    its place from settings."""
    recs, names = _brains(), pool()
    line = [n for n in names if not recs.get(n, {}).get("out")]
    if not any(_available(n) for n in line):
        line = names  # only dropped ones are set up here: better than nobody

    def score(n: str) -> tuple | None:
        checks, (good, bad) = recs.get(n, {}).get("checks", []), recs.get(n, {}).get("use", [0, 0])
        secs = sorted(c[2] for c in checks if c[1])
        good, total = good + len(secs), good + bad + len(checks)
        return (-round(good / total, 1), round(secs[len(secs) // 2] / 2)) if total >= MIN_USES and secs else None

    known = {n: s for n in line if (s := score(n))}
    best = iter(sorted(known, key=known.get))  # stable: a tie keeps the settings order
    return [next(best) if n in known else n for n in line]


def _record(name: str, ok: bool, secs: float, now) -> str:
    """Note one check. Returns a line for the owner when the brain is dropped or comes back."""
    from datetime import datetime, timedelta

    recs = _brains()
    rec = recs.get(name, {})
    checks = (rec.get("checks", []) + [[now.isoformat(timespec="seconds"), bool(ok), round(secs, 1)]])[-8:]
    was, last = bool(rec.get("out")), checks[-3:]
    others = sum(1 for n in pool() if n != name and _available(n) and not recs.get(n, {}).get("out")
                 and (recs.get(n, {}).get("checks") or [[0, False]])[-1][1])
    dead = len(last) == 3 and not any(c[1] for c in last) and others >= KEEP_WORKING and (
        datetime.fromisoformat(last[2][0]) - datetime.fromisoformat(last[0][0]) >= timedelta(days=2))
    out = not ok and (was or dead)
    _save_brain(name, {**rec, "checks": checks, "out": out})
    nice = name.removeprefix("direct:").replace(":", " ")
    if out and not was:
        return (f"\U0001f9e0 The free AI brain {nice} failed 3 checks in a row, so I stopped asking it. {others} others work. "
                "I test it every week and bring it back when it answers.")
    return f"\U0001f9e0 The free AI brain {nice} works again and is back in the team." if was and not out else ""


def brain_check(now=None) -> list[str]:
    """Every run: test the ONE brain whose turn it is. Each brain once a week; a failing one again the next day, so a
    dead one is out after 3 failures over 2 days."""
    from datetime import datetime, timedelta, timezone

    now, recs = now or datetime.now(timezone.utc), _brains()
    for name in pool():
        last = (recs.get(name, {}).get("checks") or [None])[-1]
        wait = timedelta(days=1 if last and not last[1] and not recs[name].get("out") else 7)
        if not _available(name) or (last and now - datetime.fromisoformat(last[0]) < wait):
            continue
        t0, ok = time.time(), False
        try:
            got = extract_json(_call_pool(name, CHECK, "You are careful with numbers. JSON only.", 200, True))
            ok = int(got["total"]) == 43 and "tue" in str(got["busier_day"]).lower()
        except Exception as e:  # noqa: BLE001 - a failed check is the answer
            log.info("Brain check: %s failed (%s)", name, type(e).__name__)
        news = _record(name, ok, time.time() - t0, now)
        if news:
            from . import digest

            digest.note("evening", news, key=f"brain:{name}")
        return [f"Brain check: {name} {'passed' if ok else 'failed'}"]
    return []


def probe() -> dict:
    """Ask every pool brain (and the Gemini text models) one tiny question. Saved in kv brain_status."""
    out = {}
    names = pool() + ["gemini:gemma-4-31b-it", "gemini:gemma-3-12b-it", "github:openai/gpt-4o-mini",
                      "github:meta/Llama-3.3-70B-Instruct"] + [f"gemini:{m}" for m in (settings()["models"].get("smart"), settings()["models"].get("fast")) if m]
    for name in dict.fromkeys(names):
        t0 = time.time()
        try:
            if not _pool_ready(name) and not name.startswith("gemini:"):
                out[name] = "not available here"
                continue
            text = _call_pool(name, 'Reply with {"ok": true}', "JSON only.", 50, True)
            out[name] = f"ok in {time.time() - t0:.1f}s: {text.strip()[:40]}"
        except Exception as e:  # noqa: BLE001
            out[name] = f"FAILED: {str(e)[:160]}"
    try:
        from . import db

        with db.connect() as conn:
            db.kv_set(conn, "brain_status", json.dumps({"at": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime()), **out}))
    except Exception:  # noqa: BLE001
        pass
    return out


def pool_ready() -> bool:
    return any(_pool_ready(n) for n in pool())


def _openai(url: str, key: str, model: str, prompt: str, system: str, max_tokens: int, want_json: bool,
            label: str) -> str:
    body = {"model": model, "max_tokens": max(max_tokens, 1024), "temperature": 0.7,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    if want_json:
        body["response_format"] = {"type": "json_object"}
    # Retry loop with exponential backoff for 429 rate limits
    for attempt in range(5):
        r = requests.post(url, json=body, timeout=90, headers={"Authorization": f"Bearer {key}"})
        _note(label, r.status_code)
        if r.status_code == 400 and "response_format" in body:
            body.pop("response_format")
            continue
        if r.status_code == 429:
            # Rate limit: wait with exponential backoff, up to 60s
            wait = min(60, 2 ** attempt)
            log.warning("%s rate-limited (429), retrying in %.0fs (attempt %d)", label, wait, attempt + 1)
            time.sleep(wait)
            continue
        if r.status_code >= 400:
            raise RuntimeError(f"{label} {r.status_code}: {r.text[:150]}")
        choices = r.json().get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
        if text.strip():
            return text
        raise RuntimeError(f"{label} returned an empty answer")
    raise RuntimeError(f"{label} could not answer after {5} attempts")


def _backup(prompt: str, system: str, max_tokens: int, want_json: bool) -> str:
    global _backup_down_until
    url = os.environ["LLM_FALLBACK_URL"].rstrip("/") + "/chat/completions"
    model = os.environ.get("LLM_FALLBACK_MODEL") or "auto"
    body = {"model": model, "max_tokens": max(max_tokens, 1024), "temperature": 0.7,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}]}
    if want_json:
        body["response_format"] = {"type": "json_object"}
    for attempt in range(2):
        try:
            r = requests.post(url, json=body, timeout=180,
                              headers={"Authorization": f"Bearer {os.environ['LLM_FALLBACK_KEY']}"})
        except requests.RequestException as e:
            _backup_down_until = time.time() + 10 * 60
            raise RuntimeError(f"Backup brain unreachable: {e}") from e
        _note("backup:" + (r.headers.get("x-routed-via") or model), r.status_code)
        if r.status_code == 400 and want_json and "response_format" in body:
            body.pop("response_format")  # the model it picked doesn't take JSON mode; the prompt still asks
            continue
        if r.status_code >= 400:
            if r.status_code in (429, 502, 503):
                _backup_down_until = time.time() + 10 * 60
            raise RuntimeError(f"Backup brain {r.status_code}: {r.text[:200]}")
        choices = r.json().get("choices") or []
        text = ((choices[0].get("message") or {}).get("content") or "") if choices else ""
        if not text.strip():
            raise RuntimeError("Backup brain returned an empty answer")
        return text
    raise RuntimeError("Backup brain could not answer")


def ask(prompt: str, *, system: str = "", tier: str = "smart", max_tokens: int = 2000, _json: bool = False) -> str:
    m = settings()["models"]
    system = system or "You are a precise assistant. Reply with what is asked, nothing else."
    if m.get("provider", "gemini") == "claude":
        return _claude_ask(prompt, system, m[f"claude_{tier}"], max_tokens)
    if TEAM_MODE and pool_ready() and m.get("team_uses_backup_first", True):
        try:  # the team runs on the free pool, so Gemini Flash stays free for reels
            return _ask_pool(prompt, system, max_tokens, _json)
        except RuntimeError as e:
            log.warning("%s; using Gemini", e)
    try:
        return _gemini(prompt, system, m[tier], max_tokens, _json)
    except (RuntimeError, requests.RequestException) as e:
        if not pool_ready():
            raise
        log.warning("Gemini unavailable (%s); asking the free brain pool", str(e)[:120])
        return _ask_pool(prompt, system, max_tokens, _json)


def ask_image_json(prompt: str, image_path, tier: str = "fast", max_tokens: int = 800):
    """Ask about an image (Gemini vision, free tier). Returns parsed JSON."""
    import base64
    from pathlib import Path

    data = base64.b64encode(Path(image_path).read_bytes()).decode()
    m = settings()["models"]
    text = _gemini(prompt + "\n\nReply with valid JSON only.", "You check images carefully and honestly.",
                   m[tier], max_tokens, True, image={"mime_type": "image/jpeg", "data": data})
    return extract_json(text)


def grounded(prompt: str, tier: str = "fast", max_tokens: int = 3000) -> str:
    """Answer using Gemini's built-in Google Search (free tier). Used to give the fact-checker real sources."""
    m = settings()["models"]
    return _gemini(prompt, "You research facts carefully and cite sources.", m[tier], max_tokens, False,
                   tools=[{"google_search": {}}])


def ask_json(prompt: str, **kwargs):
    for attempt in range(3):
        text = ask(prompt + "\n\nReply with valid JSON only.", _json=True, **kwargs)
        try:
            return extract_json(text)
        except ValueError as e:  # cut off or malformed: ask again
            log.warning("Model reply was not valid JSON (%s); asking again", e)
            if attempt == 2:
                raise
