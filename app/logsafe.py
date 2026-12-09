"""No secret in any log line. Installed once when the `app` package is imported (app/__init__.py).

1. HTTP client loggers (httpx, httpcore, httpx2, openai) are raised to WARNING: at INFO, httpx logs every
   request URL, and the Telegram API puts the bot token IN the URL (/bot<token>/sendMessage).
2. Every log record is redacted when it is created (a log record factory, so it works for every logger and
   handler: uvicorn, Vercel's runtime, pytest's caplog): message, arguments and exception text.
   Redacted: Telegram /bot<token>/, bare Telegram tokens, Bearer tokens, token/key/secret/password/assertion
   query or form values, basic-auth credentials in URLs, and the exact value of every secret env variable.
"""

import logging
import os
import re
import traceback

QUIET_LOGGERS = ("httpx", "httpcore", "httpx2", "openai", "hpack")
SECRET_ENV = ("TELEGRAM_BOT_TOKEN", "GROQ_API_KEY", "GEMINI_API_KEY", "LANGFUSE_SECRET_KEY", "LANGFUSE_PUBLIC_KEY",
              "UPSTASH_REDIS_REST_TOKEN", "GOOGLE_SERVICE_ACCOUNT_B64")
MASK = "<redacted>"

_PATTERNS = (
    (re.compile(r"/bot\d+:[A-Za-z0-9_-]+"), "/bot" + MASK),                       # Telegram URL
    (re.compile(r"\b\d{6,12}:[A-Za-z0-9_-]{30,}"), MASK),                         # bare Telegram token
    (re.compile(r"(?i)\bBearer\s+[A-Za-z0-9._~+/=-]+"), "Bearer " + MASK),
    (re.compile(r"(?i)\b((?:access_)?token|api_?key|key|secret|password|assertion|client_secret)=[^&\s\"']+"),
     r"\1=" + MASK),
    (re.compile(r"(https?://)[^/\s:@]+:[^/\s@]+@"), r"\1" + MASK + "@"),          # user:pass@host
)


def redact(text):
    if not text:
        return text
    text = str(text)
    for env in SECRET_ENV:
        value = os.getenv(env, "").strip().strip("\"'")
        if len(value) >= 8 and value in text:
            text = text.replace(value, MASK)
    for pattern, repl in _PATTERNS:
        text = pattern.sub(repl, text)
    return text


_installed = False


def install():
    global _installed
    if _installed:
        return
    _installed = True
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)

    base_factory = logging.getLogRecordFactory()

    def factory(*args, **kwargs):
        record = base_factory(*args, **kwargs)
        try:
            record.msg, record.args = redact(record.getMessage()), ()
            if record.exc_info and record.exc_info[0] is not None:
                record.exc_text = redact("".join(traceback.format_exception(*record.exc_info)).rstrip("\n"))
                record.exc_info = None          # the redacted text above is what gets printed
            if record.stack_info:
                record.stack_info = redact(record.stack_info)
        except Exception:                       # logging must never break the app
            record.msg, record.args = "<log message dropped: could not be redacted>", ()
        return record

    logging.setLogRecordFactory(factory)
