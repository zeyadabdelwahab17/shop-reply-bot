"""Every test runs without real services: no Langfuse, no Upstash, no Google Sheets, no Telegram, not "on
Vercel", even if the local .env has keys (app/bot.py loads .env at import)."""

import pytest

from app import bot, monitoring, sheets, store, telegram, tickets

EXTERNAL_ENV = ("LANGFUSE_PUBLIC_KEY", "LANGFUSE_SECRET_KEY", "UPSTASH_REDIS_REST_URL", "UPSTASH_REDIS_REST_TOKEN",
                "VERCEL", "GOOGLE_SERVICE_ACCOUNT_B64", "GOOGLE_SHEET_ID", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID")


@pytest.fixture(autouse=True)
def no_external_services(monkeypatch):
    for key in EXTERNAL_ENV:
        monkeypatch.delenv(key, raising=False)

    def no_network(*args, **kwargs):
        raise AssertionError("a test tried to reach a real external service")

    monkeypatch.setattr(store, "_http", no_network)
    monkeypatch.setattr(monitoring, "_sender", no_network)
    monkeypatch.setattr(sheets, "_http", no_network)
    monkeypatch.setattr(telegram, "_http", no_network)
    bot.reset_state()
    tickets.reset_state()
    telegram.reset_local()
    yield
    bot.reset_state()
    tickets.reset_state()
