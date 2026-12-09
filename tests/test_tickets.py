"""Day 5: phone validation, the ticket flow through /chat, Sheets, Telegram, the daily report.

Everything external is mocked: no model, Google, Telegram or Upstash call is made.
"""

import base64
import json
import logging
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

import pytest
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from fastapi.testclient import TestClient

from app import bot, main, monitoring, phone, sheets, store, telegram, tickets
from app.main import app
from scripts import daily_report

client = TestClient(app)
CAIRO = ZoneInfo("Africa/Cairo")
SESSION = "test-session-0123456789"
DEMO_PHONE = "01000000000"
HANDOFF = bot.BotReply(reply=bot.HANDOFF_MESSAGE, handoff=True, reason="Customer wants a wholesale order")
COMPLAINT = bot.BotReply(reply=bot.HANDOFF_MESSAGE, handoff=True, reason="Complaint: order is late")
OK = bot.BotReply(reply="الهودي بـ 1250 جنيه", handoff=False, reason="price")


# ---------- phone validation (pure) ----------

@pytest.mark.parametrize("text, expected", [
    ("01000000000", "01000000000"),
    ("٠١٠١٢٣٤٥٦٧٨", "01012345678"),
    ("رقمي 0112-345-6789 يا باشا", "01123456789"),
    ("+20 101 234 5678", "01012345678"),
    ("00201512345678", "01512345678"),
    ("+20 0122 345 6789", "01223456789"),
    ("(012) 2345 6789", "01223456789"),
    ("۰۱۵۱۲۳۴۵۶۷۸", "01512345678"),
])
def test_valid_phones(text, expected):
    assert phone.extract_phone(text) == expected


@pytest.mark.parametrize("text", ["01312345678", "0101234567", "010123456789", "123", "", "الهودي بـ 1250 جنيه",
                                  "20101234567", "+21 101 234 5678", "0020 0131 234 5678", "02 2345 6789"])
def test_invalid_phones(text):
    assert phone.extract_phone(text) is None


@pytest.mark.parametrize("text", ["لا", "لأ شكرا", "مش عايز أدي رقمي", "no", "No thanks", "بلاش", "لا مش هينفع",
                                  "من غير رقم لو سمحت"])
def test_refusals(text):
    assert phone.is_refusal(text)


@pytest.mark.parametrize("text", ["لازم أعرف السعر الأول", "الشحن لإسكندرية بكام؟", "010", "تمام",
                                  "لا انا عايز اعرف الشحن بكام لاسكندرية لو سمحت"])
def test_not_refusals(text):
    assert not phone.is_refusal(text)


def test_mask_phones_keeps_prices_sizes_and_arabic_digits():
    assert phone.mask_phones("كلمني على 0101-234-5678 بعد الضهر") == "كلمني على [رقم] بعد الضهر"
    assert phone.mask_phones("رقمي ٠١٠١٢٣٤٥٦٧٨") == "رقمي [رقم]"
    for text in ("الهودي بـ 1250 جنيه", "طولي ١٧٨ ووزني ٨٠", "ميزانيتي 2000-2500", "+20 101 234 5678x"):
        assert phone.extract_phone(text) is None or "[رقم]" in phone.mask_phones(text)
    assert phone.mask_phones("طولي ١٧٨ ووزني ٨٠") == "طولي ١٧٨ ووزني ٨٠"
    assert phone.mask_phones("ميزانيتي 2000-2500") == "ميزانيتي 2000-2500"


# ---------- the flow through /chat ----------

@pytest.fixture
def env(tmp_path, monkeypatch):
    """Fake models, a fake sheet and a fake Telegram. Returns a dict that records what happened."""
    seen = {"rows": [], "alerts": [], "traces": [], "model_messages": [], "replies": [], "summary": None,
            "sheet_fails": False}
    monkeypatch.setattr(bot, "LOG_FILE", tmp_path / "requests.jsonl")
    monkeypatch.setattr(bot, "RETRY_WAIT_SECONDS", 0)
    monkeypatch.setattr(bot, "CHAIN", [("groq", "primary")])
    monkeypatch.setattr(monitoring, "send_trace", lambda record: seen["traces"].append(record))
    main.reset_usage()
    monitoring.reset_local()

    def fake_call(provider, model, messages, timeout=None, parse=None):
        seen["model_messages"].append(messages)
        if parse:   # the ticket summary call
            if isinstance(seen["summary"], Exception) or seen["summary"] is None:
                raise seen["summary"] or TimeoutError("down")
            return parse(json.dumps(seen["summary"], ensure_ascii=False))
        outcome = seen["replies"].pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome

    def fake_append(row):
        if seen["sheet_fails"]:
            raise sheets.SheetError("POST sheets: HTTP 500")
        seen["rows"].append(dict(zip(sheets.COLUMNS, row)))

    monkeypatch.setattr(bot, "call_model", fake_call)
    monkeypatch.setattr(sheets, "enabled", lambda: True)
    monkeypatch.setattr(sheets, "append_row", fake_append)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:secret-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setattr(telegram, "send", lambda text: seen["alerts"].append(text) or True)
    seen["log"] = tmp_path / "requests.jsonl"
    yield seen
    main.reset_usage()


def say(message, history=(), session=SESSION):
    body = {"message": message, "history": list(history)}
    if session:
        body["session_id"] = session
    r = client.post("/chat", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def handoff_then(env, reply=HANDOFF, question="عايز 50 تيشيرت جملة"):
    env["replies"].append(reply)
    first = say(question)
    return [{"role": "user", "text": question}, {"role": "bot", "text": first["reply"]}], first


def test_handoff_asks_for_phone_and_says_why(env):
    history, first = handoff_then(env)
    assert first["handoff"] is True
    assert bot.HANDOFF_MESSAGE in first["reply"]
    assert tickets.PHONE_ASK in first["reply"]
    assert "01000000000" in first["reply"]     # the demo note
    assert tickets.get_pending(SESSION)["asked"] == 1
    assert env["traces"][-1]["ticket_step"] == "asked_phone"


def test_valid_phone_creates_ticket(env):
    env["summary"] = {"category": "wholesale", "summary": "عايز 50 تيشيرت جملة"}
    history, _ = handoff_then(env)
    body = say(f"رقمي {DEMO_PHONE}", history)
    assert body["ticket_id"] and body["ticket_id"] in body["reply"]
    assert body["debug"]["model_used"] is None
    row = env["rows"][0]
    assert row["ticket_id"] == body["ticket_id"]
    assert (row["phone"], row["category"], row["priority"], row["status"]) == (DEMO_PHONE, "wholesale", "medium", "new")
    assert (row["channel"], row["session"], row["first_contact_time"]) == ("web", SESSION, "")
    assert row["summary"] == "عايز 50 تيشيرت جملة"
    assert "عميل: عايز 50 تيشيرت جملة" in row["conversation"]
    assert DEMO_PHONE not in row["conversation"]          # the phone has its own column
    datetime.strptime(row["timestamp"], "%Y-%m-%d %H:%M:%S")
    assert len(env["alerts"]) == 1 and DEMO_PHONE in env["alerts"][0]   # medium -> alert
    assert tickets.get_pending(SESSION) is None
    rec = env["traces"][-1]
    assert (rec["ticket_step"], rec["ticket_priority"], rec["ticket_has_phone"], rec["ticket_saved"],
            rec["ticket_alert"]) == ("created", "medium", True, True, "sent")


def test_invalid_phone_asks_again_once_then_ticket_without_phone(env):
    history, _ = handoff_then(env)
    again = say("0131234", history)
    assert again["reply"] == tickets.PHONE_RETRY and again.get("ticket_id") is None
    history += [{"role": "user", "text": "0131234"}, {"role": "bot", "text": again["reply"]}]
    done = say("مش فاكره", history)
    assert done["ticket_id"]
    assert env["rows"][0]["phone"] == ""
    assert "من غير رقم" in done["reply"]


def test_refusal_creates_ticket_without_phone(env):
    history, _ = handoff_then(env, COMPLAINT, "الأوردر بتاعي متأخر أسبوع")
    done = say("لا", history)
    assert done["ticket_id"] and env["rows"][0]["phone"] == ""
    assert env["rows"][0]["priority"] == "high"           # keyword fallback: summary model down
    assert env["rows"][0]["summary"] == tickets.SUMMARY_UNAVAILABLE   # summary model down: fixed line
    assert "من غير رقم" in env["alerts"][0]


def test_all_models_down_scripted_reply_still_asks_for_phone(env):
    env["replies"].append(TimeoutError("down"))
    first = say("عايز أشتكي، الأوردر وصل غلط")
    assert first["reply"].startswith(tickets.SYSTEM_DOWN_REPLY)
    assert tickets.PHONE_ASK in first["reply"]
    assert tickets.get_pending(SESSION)["system_failure"] is True
    history = [{"role": "user", "text": "عايز أشتكي، الأوردر وصل غلط"}, {"role": "bot", "text": first["reply"]}]
    say(DEMO_PHONE, history)
    row = env["rows"][0]
    assert row["category"] == "system_failure"
    assert row["priority"] == "high"                     # intent from keywords ("أشتكي"? no: "غلط")
    assert row["summary"] == tickets.SUMMARY_UNAVAILABLE
    assert "عايز أشتكي، الأوردر وصل غلط" in row["conversation"]


def test_low_priority_no_alert(env):
    env["summary"] = {"category": "discount", "summary": "عايز خصم"}
    history, _ = handoff_then(env, HANDOFF, "في خصم؟")
    say(DEMO_PHONE, history)
    assert env["rows"][0]["priority"] == "low" and env["alerts"] == []
    assert env["traces"][-1]["ticket_alert"] == "not_needed"


def test_sheet_failure_alerts_even_low_priority(env):
    env["summary"] = {"category": "other", "summary": "سؤال"}
    env["sheet_fails"] = True
    history, _ = handoff_then(env)
    body = say(DEMO_PHONE, history)
    assert body["ticket_id"]
    assert env["traces"][-1]["ticket_saved"] is False
    assert "متسجلتش في الشيت" in env["alerts"][0]


def test_alert_cap_per_day(env, monkeypatch):
    monkeypatch.setenv("TELEGRAM_MAX_ALERTS_PER_DAY", "2")
    env["summary"] = {"category": "complaint", "summary": "شكوى"}
    results = []
    for i in range(3):
        session = f"session-number-{i:010d}"
        env["replies"].append(COMPLAINT)
        first = say("شكوى", session=session)
        say(DEMO_PHONE, [{"role": "user", "text": "شكوى"}, {"role": "bot", "text": first["reply"]}], session=session)
        results.append(env["traces"][-1]["ticket_alert"])
    assert results == ["sent", "sent", "capped"]
    assert len(env["alerts"]) == 2


def test_no_session_means_no_phone_question(env):
    env["replies"].append(HANDOFF)
    body = say("عايز جملة", session=None)
    assert body["handoff"] is True and tickets.PHONE_ASK not in body["reply"]


def test_phone_step_uses_no_model_and_no_demo_limit(env, monkeypatch):
    history, _ = handoff_then(env)
    monkeypatch.setattr(main, "check_demo_limit", lambda v: pytest.fail("limit checked on the phone step"))
    calls = len(env["model_messages"])
    say("0131234", history)                       # asked again: no model at all
    assert len(env["model_messages"]) == calls


def test_privacy_phone_never_in_logs_langfuse_or_model(env):
    env["summary"] = {"category": "complaint", "summary": "رقمي 01012345678 والأوردر متأخر"}
    history, _ = handoff_then(env, COMPLAINT, "الأوردر متأخر، كلمني على 01012345678")
    env["replies"].append(OK)
    say(DEMO_PHONE, history)
    # a later normal question: the history the page sends back contains the phone
    history += [{"role": "user", "text": DEMO_PHONE}]
    say("الهودي بكام؟", history)
    everything = json.dumps([env["traces"], env["model_messages"]], ensure_ascii=False)
    everything += env["log"].read_text(encoding="utf-8")
    for number in (DEMO_PHONE, "01012345678"):
        assert number not in everything
    assert "01012345678" not in env["rows"][0]["summary"]
    assert env["rows"][0]["phone"] == DEMO_PHONE


def test_shared_store_state_holds_no_text_or_phone(monkeypatch):
    commands = []
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.test")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "t")
    monkeypatch.setattr(store, "run", lambda cmds, transaction=False: commands.extend(cmds) or [None] * len(cmds))
    result = {"reply": bot.HANDOFF_MESSAGE, "handoff": True, "reason": "wholesale"}
    tickets.start_handoff(SESSION, result, {"model_used": "primary"})
    cmd = commands[0]
    assert cmd[0] == "SET" and cmd[3:] == ["EX", tickets.SESSION_TTL_SECONDS]
    assert SESSION not in cmd[1]                                   # hashed session id
    assert json.loads(cmd[2]) == {"asked": 1, "reason": "wholesale", "system_failure": False}


def test_store_down_falls_back_to_memory(monkeypatch):
    monkeypatch.setenv("UPSTASH_REDIS_REST_URL", "https://example.test")
    monkeypatch.setenv("UPSTASH_REDIS_REST_TOKEN", "t")

    def down(*a, **k):
        raise store.StoreDown("down")
    monkeypatch.setattr(store, "run", down)
    tickets.set_pending(SESSION, {"asked": 1})
    assert tickets.get_pending(SESSION) == {"asked": 1}


def test_summary_bad_category_uses_keywords(env):
    env["summary"] = {"category": "VIP", "summary": "عايز 50 قطعة"}
    assert tickets.summarize([{"role": "user", "text": "عايز 50 قطعة جملة"}], "bulk order") == (
        "wholesale", "عايز 50 قطعة")


@pytest.mark.parametrize("text, category", [
    ("Customer complaint about a late order", "complaint"), ("wholesale 50 pieces", "wholesale"),
    ("في خصم؟", "discount"), ("عايز أطبع اسمي على التيشيرت", "custom_request"), ("مرحبا", "other"),
])
def test_guess_category(text, category):
    assert tickets.guess_category(text) == category


def test_monitoring_does_not_count_ticket_steps_as_answers():
    metas = [{"handoff": "true", "latency_ms": "100", "ticket_step": "asked_phone"},
             {"handoff": "true", "latency_ms": "5", "ticket_step": "asked_again"},
             {"handoff": "true", "latency_ms": "900", "ticket_step": "created"}]
    s = monitoring.summarize(metas)
    assert (s["requests"], s["avg_latency_ms"], s["tickets"]) == (3, 100, 1)


# ---------- Telegram ----------

def test_telegram_never_logs_token(monkeypatch, caplog):
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "123:secret-token")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")

    class Boom:
        def post(self, url, **kw):
            raise RuntimeError(f"connection failed for {url}")
    monkeypatch.setattr(telegram, "_http", lambda: Boom())
    with caplog.at_level(logging.WARNING):
        assert telegram.send("hi") is False
    assert "secret-token" not in caplog.text


def test_telegram_off_without_keys():
    assert telegram.alert("x") == "off"


# ---------- Google Sheets ----------

def test_service_account_jwt_is_signed_rs256(monkeypatch):
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                            serialization.NoEncryption()).decode()
    info = {"client_email": "bot@example.iam.gserviceaccount.com", "private_key": pem,
            "token_uri": "https://oauth2.googleapis.com/token"}
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_B64", base64.b64encode(json.dumps(info).encode()).decode())
    monkeypatch.setenv("GOOGLE_SHEET_ID", "abc")
    assert sheets.enabled()
    token = sheets.make_assertion(sheets._service_account(), now=1_000_000)
    head, claims, sig = token.split(".")
    pad = lambda s: base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))
    assert json.loads(pad(head)) == {"alg": "RS256", "typ": "JWT"}
    c = json.loads(pad(claims))
    assert (c["iss"], c["scope"], c["exp"] - c["iat"]) == (info["client_email"], sheets.SCOPE, 3600)
    key.public_key().verify(pad(sig), f"{head}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())


def test_bad_key_means_disabled(monkeypatch):
    monkeypatch.setenv("GOOGLE_SERVICE_ACCOUNT_B64", "not base64 json")
    monkeypatch.setenv("GOOGLE_SHEET_ID", "abc")
    assert not sheets.enabled()


def test_delete_rows_bottom_up(monkeypatch):
    sent = []
    monkeypatch.setattr(sheets, "_tab_id", lambda: 7)
    monkeypatch.setattr(sheets, "_request", lambda method, url, **kw: sent.append(kw["json"]))
    sheets.delete_rows([2, 5, 3])
    starts = [r["deleteDimension"]["range"]["startIndex"] for r in sent[0]["requests"]]
    assert starts == [4, 2, 1]


# ---------- daily report ----------

@pytest.mark.parametrize("cron, when, expected", [
    ("0 7 * * *", datetime(2026, 11, 30, 7, 5, tzinfo=timezone.utc), True),    # winter: UTC+2
    ("0 6 * * *", datetime(2026, 11, 30, 6, 40, tzinfo=timezone.utc), False),
    ("0 6 * * *", datetime(2026, 7, 15, 6, 0, tzinfo=timezone.utc), True),     # summer: UTC+3
    ("0 7 * * *", datetime(2026, 7, 15, 7, 0, tzinfo=timezone.utc), False),
    ("", datetime(2026, 7, 15, 13, 0, tzinfo=timezone.utc), True),             # manual run
])
def test_report_runs_at_9_cairo(cron, when, expected):
    assert daily_report.should_run(cron, when) is expected


def sheet_values(now):
    def row(tid, days_ago, status="new", priority="low", category="other"):
        t = (now - daily_report.timedelta(days=days_ago)).strftime("%Y-%m-%d %H:%M:%S")
        return [tid, t, "web", "s", DEMO_PHONE, category, priority, "summary", "conv", status]
    return [sheets.COLUMNS,
            row("T-old", 9, priority="high"),
            row("T-y1", 1, priority="high", category="complaint"),
            row("T-y2", 1, status="closed", category="system_failure"),
            row("T-today", 0, status="contacted"),
            ["T-bad", "yesterday-ish"],
            []]


def test_build_report():
    now = datetime(2026, 11, 30, 9, 0, tzinfo=CAIRO)
    tickets_ = daily_report.parse_rows(sheet_values(now))
    stats, old_rows = daily_report.build_report(tickets_, now)
    assert stats["new_yesterday"] == 2 and stats["new_yesterday_by_priority"] == "high 1 · low 1"
    assert stats["still_new"] == 2
    assert stats["oldest_waiting"] == {"ticket_id": "T-old", "priority": "high", "hours": 216}
    assert stats["system_failure_yesterday"] == 1
    assert old_rows == [2]
    text = daily_report.report_text(stats, deleted=1)
    assert "T-old" in text and DEMO_PHONE not in text


def test_daily_report_main(monkeypatch, capsys):
    now = datetime.now(CAIRO)
    deleted, sent = [], []
    monkeypatch.setattr(sheets, "enabled", lambda: True)
    monkeypatch.setattr(sheets, "read_rows", lambda: sheet_values(now))
    monkeypatch.setattr(sheets, "delete_rows", lambda rows: deleted.extend(rows))
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "1:x")
    monkeypatch.setenv("TELEGRAM_CHAT_ID", "42")
    monkeypatch.setattr(telegram, "send", lambda text: sent.append(text) or True)
    assert daily_report.main([]) == 0
    assert deleted == [2] and len(sent) == 1
    out = capsys.readouterr().out
    assert DEMO_PHONE not in out and "summary" not in out and "conv" not in out


def test_daily_report_without_keys_is_a_warning(capsys):
    assert daily_report.main([]) == 0
    assert "::warning::" in capsys.readouterr().out


# ---------- unsent tickets: queued for 48 h, retried, never duplicated ----------

@pytest.fixture
def clock(monkeypatch):
    """A fake clock for the local store (TTLs and the once-a-minute retry lock)."""
    now = {"t": 1000.0}
    monkeypatch.setattr(store, "_clock", lambda: now["t"])
    return now


def unsent_ids():
    return store.run_local([["SMEMBERS", tickets.UNSENT_INDEX]])[0]


def make_ticket_with_sheet_down(env):
    env["summary"] = {"category": "complaint", "summary": "الأوردر متأخر"}
    env["sheet_fails"] = True
    history, _ = handoff_then(env, COMPLAINT, "الأوردر متأخر")
    return say(DEMO_PHONE, history)["ticket_id"]


@pytest.fixture
def sheet_ids(env, monkeypatch):
    monkeypatch.setattr(sheets, "ticket_ids", lambda: {r["ticket_id"] for r in env["rows"]})


def test_sheet_down_then_up_saved_once(env, clock, sheet_ids):
    tid = make_ticket_with_sheet_down(env)
    assert unsent_ids() == [tid] and env["rows"] == []
    assert env["traces"][-1]["ticket_saved"] is False
    clock["t"] += 61
    assert tickets.retry_unsent()["still_unsent"] == 1          # sheet still down
    env["sheet_fails"] = False
    clock["t"] += 61
    assert tickets.retry_unsent()["saved"] == 1
    assert [r["ticket_id"] for r in env["rows"]] == [tid]
    assert unsent_ids() == []
    assert store.run_local([["GET", tickets._unsent_key(tid)]])[0] is None   # phone gone from the store
    clock["t"] += 61
    assert tickets.retry_unsent() is None                       # nothing queued
    tickets.retry_unsent(force=True)
    assert len(env["rows"]) == 1                                # no duplicate


def test_retry_skips_ticket_already_in_sheet(env, clock, sheet_ids):
    """The write worked but the answer was lost: the retry must not append it again."""
    tid = make_ticket_with_sheet_down(env)
    env["sheet_fails"] = False
    env["rows"].append({"ticket_id": tid})                      # it did reach the sheet
    assert tickets.retry_unsent(force=True)["saved"] == 1
    assert len(env["rows"]) == 1 and unsent_ids() == []


def test_retry_at_most_once_a_minute(env, clock, sheet_ids):
    make_ticket_with_sheet_down(env)
    clock["t"] += 61
    assert tickets.retry_unsent() is not None
    clock["t"] += 30
    assert tickets.retry_unsent() is None                       # locked for 60 s
    clock["t"] += 31
    assert tickets.retry_unsent() is not None


def test_later_chat_request_retries(env, clock, sheet_ids):
    tid = make_ticket_with_sheet_down(env)
    env["sheet_fails"] = False
    clock["t"] += 61
    env["replies"].append(OK)
    say("الهودي بكام؟", session="another-visitor-000001")
    assert [r["ticket_id"] for r in env["rows"]] == [tid]


def test_ttl_expired_is_logged_as_lost(env, clock, sheet_ids, caplog):
    tid = make_ticket_with_sheet_down(env)
    clock["t"] += tickets.UNSENT_TTL_SECONDS + 1
    with caplog.at_level(logging.ERROR):
        counts = tickets.retry_unsent(force=True)
    assert counts["lost"] == 1 and unsent_ids() == []
    assert f"ticket {tid} LOST" in caplog.text
    assert DEMO_PHONE not in caplog.text


def test_failed_alert_is_retried_once(env, clock, sheet_ids, monkeypatch):
    env["summary"] = {"category": "complaint", "summary": "شكوى"}
    telegram_up = {"ok": False}
    monkeypatch.setattr(telegram, "send", lambda text: telegram_up["ok"] and (env["alerts"].append(text) or True))
    history, _ = handoff_then(env, COMPLAINT, "شكوى")
    tid = say(DEMO_PHONE, history)["ticket_id"]
    assert env["traces"][-1]["ticket_alert"] == "failed" and unsent_ids() == [tid]
    assert len(env["rows"]) == 1                                # the sheet write worked
    telegram_up["ok"] = True
    clock["t"] += 61
    assert tickets.retry_unsent()["alerted"] == 1
    tickets.retry_unsent(force=True)
    assert len(env["alerts"]) == 1 and unsent_ids() == []
    assert len(env["rows"]) == 1


def test_not_configured_sheet_is_not_queued(env, monkeypatch):
    monkeypatch.setattr(sheets, "enabled", lambda: False)
    monkeypatch.setenv("TELEGRAM_BOT_TOKEN", "")
    history, _ = handoff_then(env)
    say(DEMO_PHONE, history)
    assert unsent_ids() == []


def test_daily_report_retries_unsent_and_reports_it(env, clock, sheet_ids, monkeypatch):
    tid = make_ticket_with_sheet_down(env)
    env["sheet_fails"] = False
    now = datetime.now(CAIRO)
    monkeypatch.setattr(sheets, "read_rows", lambda: sheet_values(now))
    monkeypatch.setattr(sheets, "delete_rows", lambda rows: None)
    env["alerts"].clear()
    assert daily_report.main([]) == 0
    assert [r["ticket_id"] for r in env["rows"]] == [tid]
    assert "اتسجّل 1" in env["alerts"][-1] and "ضاعت 0" in env["alerts"][-1]
