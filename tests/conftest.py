"""Tests never talk to the live instant-tap relay listed in settings, and never see real keys: on GitHub the
engineer runs the suite with the run's secrets loaded, and a test must not message the owner on Telegram or
start a real workflow (that once dispatched a fix run for a job that only existed in a test's memory)."""
import os

import pytest

LIVE = ("TELEGRAM_BOT_TOKEN", "TELEGRAM_STUDIO_TOKEN", "TELEGRAM_SALES_TOKEN", "TELEGRAM_CHAT_ID", "GITHUB_TOKEN", "GITHUB_REPOSITORY", "GEMINI_API_KEY",
        "CLOUDFLARE_API_TOKEN", "CLOUDFLARE_ACCOUNT_ID", "DIABLO_DB_KEY", "CLAUDE_CODE_OAUTH_TOKEN", "NTFY_TOPIC",
        "DISCORD_WEBHOOK_URL", "FREELLMAPI_KEYS", "GH_GUIDES_TOKEN", "GOOGLE_SA_JSON", "GOOGLE_REFRESH_TOKEN",
        "YT_REFRESH_TOKEN", "KIT_API_KEY", "GUMROAD_TOKEN", "THREADS_TOKEN", "BSKY_APP_PASSWORD",
        "META_PAGE_TOKEN", "META_USER_TOKEN", "META_SHORT_LIVED_TOKEN", "TAP_UPDATE", "GITHUB_WORKFLOW",
        "LINKEDIN_TOKEN", "LINKEDIN_PERSON_URN", "LINKEDIN_TOKEN_EXPIRES", "LLM_FALLBACK_URL", "LLM_FALLBACK_KEY",
        "COLD_MAIL_OFFDEFAULT", "COLD_MAIL_SOCIALHOUSE")


@pytest.fixture(autouse=True)
def _no_live_keys(monkeypatch):
    for name in LIVE + tuple(k for k in os.environ if k.startswith("FREE_KEY_")):  # direct free brains too
        if name in os.environ:
            monkeypatch.delenv(name)


@pytest.fixture(autouse=True)
def _no_settings_relay(monkeypatch, request):
    if request.node.name != "test_settings_url_used_when_nothing_saved":
        monkeypatch.setattr("diablo.relay._settings_url", lambda: None)


@pytest.fixture(autouse=True)
def _no_market_data(monkeypatch):
    """The paper trading lab never downloads real prices in tests (its own tests pass in made-up bars)."""
    monkeypatch.setattr("diablo.paperlab.fetch_all", lambda rng="2y": {})


@pytest.fixture(autouse=True)
def _no_linkedin_office(monkeypatch, request):
    """The LinkedIn office stays out of other tests' 30-minute checks (its own tests drive it directly)."""
    if not request.module.__name__.endswith("test_linkedin"):
        monkeypatch.setattr("diablo.linkedin.tick", lambda now=None: None)


@pytest.fixture(autouse=True)
def _scratch_memory(monkeypatch, tmp_path):
    """Every test writes to a scratch database. fix.yml opens Diablo's real memory, runs the suite and saves the
    memory, so a test that forgot this used to leave fake agents ("a", "b", "slow") in the live watchdog."""
    monkeypatch.setattr("diablo.db.DB_PATH", tmp_path / "scratch.db")


@pytest.fixture(autouse=True)
def _fresh_brain_state(monkeypatch):
    """A brain one test saw fail rests 10 min in module state; never let that leak into the next test."""
    from diablo import llm

    monkeypatch.setattr(llm, "_pool_down", {})
    monkeypatch.setattr(llm, "_backup_down_until", 0.0)
    monkeypatch.setattr(llm, "_cache", {})


@pytest.fixture(autouse=True)
def _no_cold_email(monkeypatch, request):
    """The cold email desk stays out of other tests' 30-minute checks (its own tests drive it directly)."""
    if not request.module.__name__.endswith("test_coldmail"):
        monkeypatch.setattr("diablo.coldmail.tick", lambda now=None: None)
