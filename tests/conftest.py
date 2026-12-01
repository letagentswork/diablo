"""Tests never talk to the live instant-tap relay listed in settings."""
import pytest


@pytest.fixture(autouse=True)
def _no_settings_relay(monkeypatch, request):
    if request.node.name != "test_settings_url_used_when_nothing_saved":
        monkeypatch.setattr("diablo.relay._settings_url", lambda: None)
