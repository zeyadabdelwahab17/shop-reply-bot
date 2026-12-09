"""Daily ticket report to the owner's Telegram, and deletion of sheet rows older than 7 days.

Run by .github/workflows/daily-report.yml at 09:00 Cairo time. GitHub cron is in UTC and Egypt has summer time,
so the workflow is scheduled at 06:00 and 07:00 UTC and passes the cron line here: only the run whose
SCHEDULED hour is 09:00 in Cairo today does the work (late-starting runs still count, since the scheduled
hour is used, not the clock).

    python -m scripts.daily_report                      # run now (manual)
    python -m scripts.daily_report --cron "0 7 * * *"   # from the scheduled workflow
    python -m scripts.daily_report --dry-run            # report only: no Telegram, no deletion

Prints counts only: GitHub Actions logs of a public repo are public, so no phone, summary or conversation.
"""

import argparse
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from dotenv import load_dotenv

from app import sheets, telegram, tickets

load_dotenv(Path(__file__).resolve().parent.parent / ".env")   # local runs; GitHub passes secrets as env

CAIRO = ZoneInfo("Africa/Cairo")
REPORT_HOUR = 9
RETENTION_DAYS = 7
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def should_run(cron, now_utc=None):
    """True if the scheduled UTC hour in `cron` is REPORT_HOUR in Cairo today. No cron (manual) -> True."""
    if not cron:
        return True
    hour = int(cron.split()[1])
    now_utc = now_utc or datetime.now(timezone.utc)
    offset_hours = int(now_utc.astimezone(CAIRO).utcoffset().total_seconds() // 3600)
    return (hour + offset_hours) % 24 == REPORT_HOUR


def parse_rows(values):
    """Sheet values -> ticket dicts with "_row" (1-based sheet row) and "_time" (Cairo datetime or None)."""
    if not values:
        return []
    has_header = values[0][:1] == ["ticket_id"]
    header = values[0] if has_header else sheets.COLUMNS
    out = []
    for number, row in enumerate(values[1:] if has_header else values, start=2 if has_header else 1):
        if not any(cell.strip() for cell in row):
            continue
        ticket = dict(zip(header, row + [""] * (len(header) - len(row))))
        try:
            ticket["_time"] = datetime.strptime(ticket.get("timestamp", ""), TIME_FORMAT).replace(tzinfo=CAIRO)
        except ValueError:
            ticket["_time"] = None   # unreadable timestamp: reported nowhere, never deleted
        ticket["_row"] = number
        out.append(ticket)
    return out


def _by_priority(tickets):
    counts = {p: sum(t.get("priority") == p for t in tickets) for p in ("high", "medium", "low")}
    return " · ".join(f"{p} {n}" for p, n in counts.items() if n) or "-"


def build_report(tickets, now):
    """(stats, old_rows). Pure, for tests."""
    yesterday = now.date() - timedelta(days=1)
    dated = [t for t in tickets if t["_time"]]
    new_yesterday = [t for t in dated if t["_time"].date() == yesterday]
    waiting = sorted((t for t in dated if t.get("status", "").strip().lower() == "new"), key=lambda t: t["_time"])
    oldest = waiting[0] if waiting else None
    stats = {
        "date": now.date().isoformat(),
        "yesterday": yesterday.isoformat(),
        "new_yesterday": len(new_yesterday),
        "new_yesterday_by_priority": _by_priority(new_yesterday),
        "still_new": len(waiting),
        "still_new_by_priority": _by_priority(waiting),
        "oldest_waiting": None if not oldest else {
            "ticket_id": oldest.get("ticket_id"), "priority": oldest.get("priority"),
            "hours": int((now - oldest["_time"]).total_seconds() // 3600)},
        "system_failure_yesterday": sum(t.get("category") == "system_failure" for t in new_yesterday),
        "total_rows": len(tickets),
    }
    cutoff = now - timedelta(days=RETENTION_DAYS)
    old_rows = [t["_row"] for t in dated if t["_time"] < cutoff]
    return stats, old_rows


def send_with_retry(text, tries=3, wait_seconds=5):
    for attempt in range(tries):
        if telegram.send(text):
            return True
        if attempt < tries - 1:
            time.sleep(wait_seconds)
    return False


def unsent_line(counts):
    """Report line for the retry of tickets whose sheet write / alert had failed (None if nothing to say)."""
    if not counts or not any(counts.values()):
        return None
    return (f"تذاكر كانت متعلّقة: اتسجّل {counts['saved']} · اتبعت تنبيه {counts['alerted']} · "
            f"لسه مستنية {counts['still_unsent']} · ضاعت {counts['lost']}")


def report_text(stats, deleted, delete_failed=False, unsent=None):
    oldest = stats["oldest_waiting"]
    lines = [
        f"📋 تقرير تذاكر ميدان ١٣ (ديمو) — {stats['date']}",
        f"امبارح ({stats['yesterday']}): {stats['new_yesterday']} تذكرة جديدة ({stats['new_yesterday_by_priority']})",
        f"لسه حالتها new: {stats['still_new']} ({stats['still_new_by_priority']})",
        ("أقدم تذكرة مستنية: " + f"{oldest['ticket_id']} ({oldest['priority']}، من {oldest['hours']} ساعة)")
        if oldest else "مفيش تذاكر مستنية 👌",
        f"تذاكر بسبب عطل في السيستم امبارح: {stats['system_failure_yesterday']}",
        f"اتمسح {deleted} صف أقدم من {RETENTION_DAYS} أيام." if not delete_failed
        else "⚠️ مسح الصفوف القديمة فشل، هيتجرب تاني بكرة.",
    ]
    if unsent_line(unsent):
        lines.append(unsent_line(unsent))
    return "\n".join(lines)


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--cron", default="", help="the schedule line that started this run (from GitHub)")
    parser.add_argument("--dry-run", action="store_true", help="no Telegram message, no deletion")
    args = parser.parse_args(argv)

    if not should_run(args.cron):
        print(f"skip: {args.cron!r} is not {REPORT_HOUR}:00 in Cairo today")
        return 0
    if not sheets.enabled():
        print("::warning::GOOGLE_SERVICE_ACCOUNT_B64 / GOOGLE_SHEET_ID not set: no report")
        return 0

    unsent = None if args.dry_run else tickets.retry_unsent(force=True)   # first: they belong in the report
    now = datetime.now(CAIRO)
    rows = parse_rows(sheets.read_rows())
    stats, old_rows = build_report(rows, now)
    deleted, delete_failed = 0, False
    if old_rows and not args.dry_run:
        try:
            sheets.delete_rows(old_rows)
            deleted = len(old_rows)
        except sheets.SheetError as exc:
            delete_failed = True
            print(f"::warning::deleting old rows failed: {exc}")
    text = report_text(stats, deleted if not args.dry_run else len(old_rows), delete_failed, unsent)
    sent = False if args.dry_run else send_with_retry(text)

    counts = {k: v for k, v in stats.items() if k != "oldest_waiting"}
    counts.update(oldest_waiting_hours=(stats["oldest_waiting"] or {}).get("hours"), old_rows=len(old_rows),
                  deleted=deleted, telegram_sent=sent, dry_run=args.dry_run, unsent=unsent)
    print(counts)
    if not args.dry_run and telegram.enabled() and not sent:
        print("::error::the Telegram report was not sent")
        return 1
    return 1 if delete_failed else 0


if __name__ == "__main__":
    sys.exit(main())
