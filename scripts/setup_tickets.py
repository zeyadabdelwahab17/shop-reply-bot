"""One-time setup and check for handoff tickets (reads keys from .env; never prints them).

    python -m scripts.setup_tickets --chat-id   # after you message your bot: prints your Telegram chat id
    python -m scripts.setup_tickets             # sheet header + status dropdown + one Telegram test message
"""

import argparse
import os
import sys

import httpx

from app import bot, sheets, telegram  # noqa: F401  (bot loads .env)


def find_chat_ids():
    token = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        print("TELEGRAM_BOT_TOKEN is not set in .env")
        return 1
    r = httpx.get(f"https://api.telegram.org/bot{token}/getUpdates", timeout=10, verify=telegram.TLS)
    if r.status_code != 200:
        print(f"Telegram: HTTP {r.status_code} (check the token)")
        return 1
    chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name", "")
             for u in r.json().get("result", []) if "message" in u}
    if not chats:
        print("No messages yet: open your bot in Telegram, press Start, send 'hi', then run this again.")
        return 1
    for chat_id, name in chats.items():
        print(f"chat id: {chat_id}  ({name})")
    return 0


def main(argv=None):
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser()
    parser.add_argument("--chat-id", action="store_true", help="print the chat ids that messaged the bot")
    args = parser.parse_args(argv)
    if args.chat_id:
        return find_chat_ids()

    ok = True
    if sheets.enabled():
        info = sheets._service_account()
        print(f"service account: {info['client_email']} (the sheet must be shared with it as Editor)")
        try:
            values = sheets.read_rows()
            if not values or values[0] != sheets.COLUMNS:
                if values and values[0] and values[0][0] != "ticket_id":
                    print("row 1 is not empty and not the header: insert an empty row 1 first")
                    return 1
                sheets.write_header()
                print("header written")
            else:
                print("header ok")
            sheets.add_status_dropdown()
            print("status dropdown ok (new / contacted / closed)")
        except httpx.TransportError as exc:
            ok = False
            print(f"sheet: network error ({type(exc).__name__}), check the connection and run again")
        except sheets.SheetError as exc:
            ok = False
            print(f"sheet: {exc} (403 = not shared with the service account, 404 = wrong GOOGLE_SHEET_ID "
                  f"or tab name '{sheets.tab()}')")
    else:
        ok = False
        print("sheet: GOOGLE_SERVICE_ACCOUNT_B64 / GOOGLE_SHEET_ID not set")

    if telegram.enabled():
        sent = telegram.send("✅ ميدان ١٣: تنبيهات التذاكر شغالة")
        print("telegram test message:", "sent" if sent else "FAILED (check token and chat id)")
        ok = ok and sent
    else:
        ok = False
        print("telegram: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
