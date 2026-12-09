"""Shared state for serverless: Upstash Redis (free plan) over its REST API, plain httpx.

Serverless instances share no memory, so the demo counters and the model health flags (circuit breaker,
"daily quota used up") live here. Keys expire on their own; no cleanup job is needed.

Env: UPSTASH_REDIS_REST_URL, UPSTASH_REDIS_REST_TOKEN. Not set → enabled() is False and the callers use
their in-memory fallback. Every call can raise StoreDown; callers must fail safe.
"""

import logging
import os
import ssl

import httpx

log = logging.getLogger("shop_bot.store")

TIMEOUT_SECONDS = 1.5          # the store must never noticeably slow a reply
TLS = ssl.create_default_context()   # OS trust store (works behind antivirus HTTPS scanning too)

_client = None


class StoreDown(Exception):
    pass


def _config():
    url = os.getenv("UPSTASH_REDIS_REST_URL", "").strip().rstrip("/")
    token = os.getenv("UPSTASH_REDIS_REST_TOKEN", "").strip()
    return (url, token) if url and token else None


def enabled():
    return _config() is not None


def _http():
    """One client per instance: warm instances reuse the TLS connection (~1 round trip per call)."""
    global _client
    if _client is None:
        _client = httpx.Client(timeout=TIMEOUT_SECONDS, verify=TLS)
    return _client


def run(commands, transaction=False):
    """Run several Redis commands in one HTTP request. Returns the list of results.

    commands: [["INCR", "k"], ["EXPIRE", "k", 3600]]. transaction=True uses /multi-exec (atomic).
    """
    cfg = _config()
    if not cfg:
        raise StoreDown("store not configured")
    url, token = cfg
    try:
        r = _http().post(f"{url}/{'multi-exec' if transaction else 'pipeline'}",
                         headers={"Authorization": f"Bearer {token}"}, json=commands)
        r.raise_for_status()
        body = r.json()
    except Exception as exc:
        raise StoreDown(str(exc)[:200]) from None
    if isinstance(body, dict) and "error" in body:   # whole request rejected
        raise StoreDown(body["error"])
    results = []
    for item in body:
        if "error" in item:
            raise StoreDown(item["error"])
        results.append(item.get("result"))
    return results


# ---------- in-memory stand-in (store not configured or down) ----------
# The few Redis commands the app uses, with expiry, for one instance only. Callers use run_or_local().

import threading as _threading
import time as _time

_local_lock = _threading.Lock()
_local = {}   # key -> [value (str or set), expires at (monotonic) or None]


def _clock():
    return _time.monotonic()


def reset_local():
    with _local_lock:
        _local.clear()


def _live(key):
    item = _local.get(key)
    if item and item[1] is not None and item[1] <= _clock():
        del _local[key]
        return None
    return item


def _exec(cmd):
    op, key, args = cmd[0].upper(), cmd[1], [str(a) for a in cmd[2:]]
    item = _live(key)
    if op == "GET":
        return item[0] if item else None
    if op == "SET":
        flags = [a.upper() for a in args[1:]]
        if "NX" in flags and item:
            return None
        expires = item[1] if ("KEEPTTL" in flags and item) else None
        if "EX" in flags:
            expires = _clock() + int(args[1:][flags.index("EX") + 1])
        _local[key] = [args[0], expires]
        return "OK"
    if op == "DEL":
        return 1 if _local.pop(key, None) else 0
    if op == "EXPIRE":
        if item:
            item[1] = _clock() + int(args[0])
        return 1 if item else 0
    if op == "SADD":
        if not item:
            item = _local[key] = [set(), None]
        before = len(item[0])
        item[0].update(args)
        return len(item[0]) - before
    if op == "SREM":
        if not item:
            return 0
        before = len(item[0])
        item[0].difference_update(args)
        return before - len(item[0])
    if op == "SMEMBERS":
        return sorted(item[0]) if item else []
    if op == "SCARD":
        return len(item[0]) if item else 0
    if op == "INCR":
        value = int(item[0]) + 1 if item else 1
        _local[key] = [str(value), item[1] if item else None]
        return value
    raise ValueError(f"local store: unsupported command {op}")


def run_local(commands):
    with _local_lock:
        return [_exec(c) for c in commands]


def run_or_local(commands):
    """The shared store if configured and up; otherwise this instance's memory (never raises StoreDown)."""
    if enabled():
        try:
            return run(commands)
        except StoreDown as exc:
            log.warning("shared store down, using this instance's memory: %s", exc)
    return run_local(commands)
