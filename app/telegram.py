"""Telegram messages to the shop owner (one private chat with a bot).

Env: TELEGRAM_BOT_TOKEN (from @BotFather), TELEGRAM_CHAT_ID (the owner's chat id).
Ticket alerts are capped per Cairo day (TELEGRAM_MAX_ALERTS_PER_DAY, default 20) so a public demo can't spam
the owner. The counter lives in the shared store; if the store is down, each instance counts in memory.
Never logs the token (it is part of the URL) or the message text.
"""

import logging
import os
import ssl
import threading
from datetime import datetime
from zoneinfo import ZoneInfo

import httpx

from app import store

log = logging.getLogger("shop_bot.telegram")

CAIRO = ZoneInfo("Africa/Cairo")
TIMEOUT_SECONDS = 4
TLS = ssl.create_default_context()
COUNTER_TTL_SECONDS = 2 * 24 * 3600

_client = None
_lock = threading.Lock()
_local = {"day": None, "count": 0}


def _config():
    token, chat = os.getenv("TELEGRAM_BOT_TOKEN", "").strip(), os.getenv("TELEGRAM_CHAT_ID", "").strip()
    return (token, chat) if token and chat else None


def enabled():
    return _config() is not None


def max_alerts():
    return int(os.getenv("TELEGRAM_MAX_ALERTS_PER_DAY", "20"))


def _http():
    global _client
    if _client is None:
        _client = httpx.Client(timeout=TIMEOUT_SECONDS, verify=TLS)
    return _client


def reset_local():
    with _lock:
        _local.update(day=None, count=0)


def send(text):
    """Send one plain-text message. True if Telegram accepted it. Never raises."""
    cfg = _config()
    if not cfg:
        return False
    token, chat = cfg
    try:
        r = _http().post(f"https://api.telegram.org/bot{token}/sendMessage",
                         json={"chat_id": chat, "text": text[:4000], "disable_web_page_preview": True})
        if r.status_code != 200:
            log.warning("telegram: HTTP %s", r.status_code)
        return r.status_code == 200
    except Exception as exc:   # the exception text can contain the URL, so only its type is logged
        log.warning("telegram send failed: %s", type(exc).__name__)
        return False


def _count_today():
    """Add one alert to today's counter (Cairo day). Returns the new count."""
    day = datetime.now(CAIRO).date().isoformat()
    if store.enabled():
        key = f"srb:tg:{day}"
        try:
            return int(store.run([["INCR", key], ["EXPIRE", key, COUNTER_TTL_SECONDS]], transaction=True)[0])
        except (store.StoreDown, TypeError, ValueError) as exc:
            log.warning("shared store down, counting alerts in memory: %s", exc)
    with _lock:
        if _local["day"] != day:
            _local.update(day=day, count=0)
        _local["count"] += 1
        return _local["count"]


def alert(text):
    """A ticket alert, within the daily cap. Returns "sent", "failed", "capped" or "off"."""
    if not enabled():
        return "off"
    if _count_today() > max_alerts():
        return "capped"
    return "sent" if send(text) else "failed"
