"""Handoff tickets: ask for a phone number, then save one row in the private Google Sheet.

Flow (per chat session; the page makes a random session id per visit):
1. The bot hands off (handoff=true) -> the reply also asks for a mobile number and says why. If all models
   were down, the whole reply is a fixed script (no LLM), so the customer is still not lost.
   State "waiting for phone" is saved in the shared store for SESSION_TTL_SECONDS.
2. The next message is checked in code (app/phone.py), never by a model:
   valid number -> ticket with phone | "no" -> ticket without phone | invalid -> ask again once,
   then a ticket without phone.
3. Ticket: one-line summary + category from a model (fallback: keywords + the raw last message), one row in
   the sheet, and a Telegram alert for high/medium priority (or when the sheet write failed).

Privacy: the phone and the conversation go only to the sheet (and the phone to the owner's Telegram alert).
The shared store holds only {asked, reason, system_failure} with a short TTL, under a hash of the session id.
Text sent to models has phone numbers masked. Logs and Langfuse get ids, categories and flags only.
"""

import hashlib
import json
import logging
import re
import secrets
import threading
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from app import bot, phone, sheets, store, telegram

log = logging.getLogger("shop_bot.tickets")

CAIRO = ZoneInfo("Africa/Cairo")
CHANNEL = "web"
SESSION_TTL_SECONDS = 15 * 60
SUMMARY_BUDGET_SECONDS = 8
SUMMARY_MAX_CHARS = 200
CONVERSATION_MAX_CHARS = 4000
SUMMARY_PROMPT = (bot.PROMPTS_DIR / "ticket_summary.txt").read_text(encoding="utf-8")

CATEGORIES = ("complaint", "wholesale", "discount", "custom_request", "missing_info", "other")
SYSTEM_FAILURE = "system_failure"
PRIORITY = {"complaint": "high", "wholesale": "medium"}   # everything else: low

PHONE_ASK = ("عشان حد من المحل يقدر يكلّمك ويخلّص طلبك، ابعتلي رقم موبايلك "
             "(١١ رقم بيبدأ بـ 010 أو 011 أو 012 أو 015). لو مش حابب تبعته، قول «لا» وهنسجّل طلبك برضه.\n"
             "⚠️ ده ديمو: متكتبش رقمك الحقيقي، اكتب 01000000000")
# How the phone question is found again in the history (the demo number in it is masked there).
PHONE_ASK_MARKER = "عشان حد من المحل يقدر يكلّمك"
PHONE_RETRY = ("الرقم ده مش مظبوط 🙏 لازم يكون ١١ رقم وبيبدأ بـ 010 أو 011 أو 012 أو 015 "
               "(مثلًا 01000000000). ابعته تاني، أو قول «لا» لو مش حابب.")
SYSTEM_DOWN_REPLY = "معلش، عندنا مشكلة تقنية دلوقتي ومش قادر أرد على سؤالك بنفسي 🙏\n" + bot.HANDOFF_MESSAGE
DONE_WITH_PHONE = "تمام ✅ سجّلنا طلبك برقم {id}، وحد من المحل هيكلّمك على الرقم ده خلال مواعيد العمل."
DONE_NO_PHONE = "تمام ✅ سجّلنا طلبك برقم {id} من غير رقم موبايل. احتفظ برقم الطلب ده لو حبيت تتابع معانا."


# ---------- "waiting for phone" state ----------

_mem_lock = threading.Lock()
_memory = {}   # key -> (expires at, state); used when the shared store is off or down


def reset_state():
    with _mem_lock:
        _memory.clear()


def _key(session):
    return "srb:sess:" + hashlib.sha256(session.encode()).hexdigest()[:32]


def get_pending(session):
    key = _key(session)
    if store.enabled():
        try:
            raw = store.run([["GET", key]])[0]
            return json.loads(raw) if raw else None
        except (store.StoreDown, ValueError, TypeError) as exc:
            log.warning("shared store down, session state from memory: %s", exc)
    with _mem_lock:
        item = _memory.get(key)
        if item and item[0] > time.monotonic():
            return item[1]
        _memory.pop(key, None)
    return None


def set_pending(session, state):
    key = _key(session)
    if store.enabled():
        try:
            store.run([["SET", key, json.dumps(state), "EX", SESSION_TTL_SECONDS]])
            return
        except store.StoreDown as exc:
            log.warning("shared store down, session state in memory: %s", exc)
    with _mem_lock:
        _memory[key] = (time.monotonic() + SESSION_TTL_SECONDS, state)


def clear_pending(session):
    key = _key(session)
    if store.enabled():
        try:
            store.run([["DEL", key]])
        except store.StoreDown as exc:
            log.warning("shared store down, session state not cleared there: %s", exc)
    with _mem_lock:
        _memory.pop(key, None)


# ---------- step 1: the bot handed off ----------

def start_handoff(session, result, meta):
    """Add the phone question to a handoff reply and remember that we wait for a number."""
    system_failure = meta.get("model_used") is None
    reply = SYSTEM_DOWN_REPLY if system_failure else result["reply"]
    set_pending(session, {"asked": 1, "reason": (result.get("reason") or "")[:200],
                          "system_failure": system_failure})
    meta["ticket_step"] = "asked_phone"
    return {**result, "reply": f"{reply}\n\n{PHONE_ASK}"}


# ---------- step 2: the customer's answer ----------

def phone_step(session, pending, message, history):
    """Handle the message that should contain the phone number. No model is asked here (except the summary).

    Returns (result, meta) like bot.answer.
    """
    start = time.monotonic()
    number = phone.extract_phone(message)
    if number or phone.is_refusal(message) or pending.get("asked", 1) >= 2:
        result, meta = create_ticket(session, pending, number, message, history)
    else:
        set_pending(session, {**pending, "asked": pending.get("asked", 1) + 1})
        result = {"reply": PHONE_RETRY, "handoff": True, "reason": "waiting for a valid phone number"}
        meta = {"ticket_step": "asked_again"}
    meta.update(latency_ms=round((time.monotonic() - start) * 1000), handoff=True, reason=result["reason"],
                model_tried_first=None)
    return result, meta


def create_ticket(session, pending, number, message, history):
    clear_pending(session)
    items = [{"role": h.get("role"), "text": phone.mask_phones(h.get("text", ""))} for h in history]
    items.append({"role": "user", "text": phone.mask_phones(message)})
    intent, summary = summarize(items, pending.get("reason", ""))
    now = datetime.now(CAIRO)
    ticket = {
        "ticket_id": new_ticket_id(now),
        "timestamp": now.strftime("%Y-%m-%d %H:%M:%S"),
        "channel": CHANNEL,
        "session": session,
        "phone": number or "",
        "category": SYSTEM_FAILURE if pending.get("system_failure") else intent,
        "priority": PRIORITY.get(intent, "low"),
        "summary": summary,
        "conversation": format_conversation(items),
        "status": "new",
        "first_contact_time": "",
    }
    saved = save(ticket)
    alert = "not_needed"
    if ticket["priority"] in ("high", "medium") or not saved:
        alert = telegram.alert(alert_text(ticket, saved))
    reply = (DONE_WITH_PHONE if number else DONE_NO_PHONE).format(id=ticket["ticket_id"])
    result = {"reply": reply, "handoff": True, "reason": "ticket created", "ticket_id": ticket["ticket_id"]}
    meta = {"ticket_step": "created", "ticket_id": ticket["ticket_id"], "ticket_category": ticket["category"],
            "ticket_priority": ticket["priority"], "ticket_has_phone": bool(number), "ticket_saved": saved,
            "ticket_alert": alert}
    return result, meta


def save(ticket):
    """One row in the sheet (one retry). True if it was written. Never raises; never logs the row."""
    if not sheets.enabled():
        log.warning("ticket %s not saved: Google Sheet not configured", ticket["ticket_id"])
        return False
    row = [ticket[c] for c in sheets.COLUMNS]
    for attempt in (1, 2):
        try:
            sheets.append_row(row)
            return True
        except Exception as exc:
            log.warning("ticket %s: sheet write failed (attempt %s): %s", ticket["ticket_id"], attempt,
                        exc if isinstance(exc, sheets.SheetError) else type(exc).__name__)
    return False


# ---------- helpers ----------

def new_ticket_id(now=None):
    now = now or datetime.now(CAIRO)
    return f"T-{now:%y%m%d}-{secrets.token_hex(3).upper()}"


def format_conversation(items):
    lines = [f"{'عميل' if i.get('role') == 'user' else 'بوت'}: {str(i.get('text', '')).strip()}" for i in items]
    text = "\n".join(lines)
    return text if len(text) <= CONVERSATION_MAX_CHARS else "…" + text[-CONVERSATION_MAX_CHARS:]


_KEYWORDS = (   # checked in this order: the first match wins (complaint is the most urgent)
    ("complaint", ("complain", "frustrat", "angry", "problem", "late", "delay", "missing", "wrong", "damaged",
                   "defect", "tracking", "existing order", "شكوى", "مشكلة", "اتأخر", "متأخر", "بايظ", "مقطوع",
                   "غلط", "زعلان", "مضايق", "موصلش", "فين الأوردر", "فين الاوردر", "نصب")),
    ("wholesale", ("wholesale", "bulk", "جملة", "جمله")),
    ("discount", ("discount", "coupon", "promo", "offer", "special price", "خصم", "كوبون", "تخفيض", "عرض")),
    ("custom_request", ("custom", "print", "طباعة", "طبع", "تفصيل")),
    ("missing_info", ("missing from", "not in the shop file", "restock", "fabric", "هينزل امتى", "خامة")),
)


def guess_category(*texts):
    text = " ".join(t for t in texts if t).lower()
    for category, words in _KEYWORDS:
        if any(w in text for w in words):
            return category
    return "other"


def trigger_message(items):
    """The customer message that caused the handoff: the last customer message before the phone question."""
    for i, item in enumerate(items):
        if item.get("role") != "user" and PHONE_ASK_MARKER in item.get("text", ""):
            before = [x for x in items[:i] if x.get("role") == "user"]
            if before:
                return before[-1]["text"]
    users = [x["text"] for x in items if x.get("role") == "user" and x["text"] != phone.PHONE_PLACEHOLDER]
    return users[-1] if users else ""


def _parse_summary(text):
    data = json.loads(re.search(r"\{.*\}", text, re.DOTALL).group(0))
    summary = " ".join(str(data.get("summary", "")).split())[:SUMMARY_MAX_CHARS]
    if not summary:
        raise ValueError("empty summary")
    return str(data.get("category", "")).strip(), summary


def summarize(items, reason=""):
    """(category, one-line summary). A model writes it; if every model fails: keywords + the raw message."""
    trigger = trigger_message(items)
    messages = [{"role": "system", "content": SUMMARY_PROMPT},
                {"role": "user", "content": format_conversation(items)}]
    bot.load_shared_health([f"{p}:{m}" for p, m in bot.CHAIN])
    deadline = time.monotonic() + SUMMARY_BUDGET_SECONDS
    for provider, model in bot.CHAIN:
        left = deadline - time.monotonic()
        if left < bot.MIN_CALL_SECONDS:
            break
        if bot.skip_reason(f"{provider}:{model}"):
            continue
        try:
            category, summary = bot.call_model(provider, model, messages, timeout=min(6, left),
                                               parse=_parse_summary)
            if category not in CATEGORIES:
                category = guess_category(reason, trigger)
            return category, phone.mask_phones(summary)
        except Exception as exc:
            log.warning("ticket summary: %s:%s failed (%s)", provider, model, bot.error_type(exc))
    raw = " ".join(trigger.split())[:SUMMARY_MAX_CHARS] or "(no message)"
    return guess_category(reason, trigger), raw


def alert_text(ticket, saved=True):
    icon = {"high": "🔴", "medium": "🟠"}.get(ticket["priority"], "⚪")
    lines = [f"{icon} تذكرة جديدة {ticket['ticket_id']} (ديمو)",
             f"الأولوية: {ticket['priority']} | النوع: {ticket['category']}",
             f"الملخص: {ticket['summary']}",
             f"الموبايل: {ticket['phone'] or 'من غير رقم'}"]
    if not saved:
        lines += ["⚠️ متسجلتش في الشيت، دي المحادثة:", ticket["conversation"][-1500:]]
    return "\n".join(lines)
