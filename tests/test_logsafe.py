"""No secret in log output (app/logsafe.py): the Telegram token above all, since it is part of the API URL."""

import io
import logging

import httpx
import pytest

from app import logsafe, telegram

TOKEN = "1234567890:AAH-fake_token_for_tests_0123456789ab"


@pytest.fixture
def stream_log():
    """A plain StreamHandler on the root logger, like Vercel/uvicorn: what would really be printed."""
    buf = io.StringIO()
    handler = logging.StreamHandler(buf)
    handler.setFormatter(logging.Formatter("%(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    old_level = root.level
    root.addHandler(handler)
    root.setLevel(logging.DEBUG)
    yield buf
    root.removeHandler(handler)
    root.setLevel(old_level)


def test_http_client_loggers_are_quiet():
    for name in ("httpx", "httpcore", "httpx2", "openai"):
        assert logging.getLogger(name).getEffectiveLevel() >= logging.WARNING


def test_telegram_token_never_in_logs_even_with_httpx_debug(monkeypatch, stream_log, caplog):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    seen = []

    def handler(request):
        seen.append(str(request.url))
        return httpx.Response(200, json={"ok": True})
    monkeypatch.setattr(telegram, "_http", lambda: httpx.Client(transport=httpx.MockTransport(handler)))
    # Worst case: someone turns httpx request logging back on.
    for name in ("httpx", "httpcore"):
        monkeypatch.setattr(logging.getLogger(name), "level", logging.DEBUG)
    with caplog.at_level(logging.DEBUG):
        assert telegram.send("hi") is True
        logging.getLogger("httpx").info("HTTP Request: POST %s \"HTTP/1.1 200 OK\"", seen[0])
    assert TOKEN in seen[0]                       # the token really was in the URL
    out = stream_log.getvalue() + caplog.text
    assert "api.telegram.org/bot<redacted>/sendMessage" in out
    assert TOKEN not in out and TOKEN.split(":")[1] not in out


def test_token_in_exception_traceback_is_redacted(monkeypatch, stream_log):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", TOKEN)
    try:
        raise httpx.ConnectError(f"failed for https://api.telegram.org/bot{TOKEN}/getUpdates")
    except httpx.ConnectError:
        logging.getLogger("shop_bot").exception("send failed")
    out = stream_log.getvalue()
    assert "send failed" in out and "ConnectError" in out
    assert TOKEN not in out


@pytest.mark.parametrize("text, secret", [
    ("Authorization: Bearer abc.def-ghi_123", "abc.def-ghi_123"),
    ("POST https://oauth2.googleapis.com/token grant_type=x&assertion=eyJhbGciOi.payload.sig", "eyJhbGciOi.payload.sig"),
    ("GET https://example.test/?api_key=sk-12345678&x=1", "sk-12345678"),
    ("https://pk-lf-1:sk-lf-2@cloud.langfuse.com/api", "sk-lf-2"),
    ("token=ABCD1234efgh", "ABCD1234efgh"),
])
def test_other_secret_shapes_are_redacted(text, secret):
    assert secret not in logsafe.redact(text)


def test_secret_env_values_are_redacted(monkeypatch, stream_log):
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "upstash-secret-value-xyz")
    monkeypatch.setenv("GROQ_API_KEY", "gsk_fakegroqkey123456")
    logging.getLogger("shop_bot.store").warning("store said: upstash-secret-value-xyz / gsk_fakegroqkey123456")
    out = stream_log.getvalue()
    assert "upstash-secret-value-xyz" not in out and "gsk_fakegroqkey123456" not in out


def test_normal_messages_are_unchanged(stream_log):
    logging.getLogger("shop_bot").info("answered by %s:%s (latency=%sms)", "groq", "qwen/qwen3.8-27b", 905)
    assert "answered by groq:qwen/qwen3.8-27b (latency=905ms)" in stream_log.getvalue()
