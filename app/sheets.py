"""Private Google Sheet for handoff tickets, through a Google service account (plain httpx, no Google SDK).

Env:
  GOOGLE_SERVICE_ACCOUNT_B64  base64 of the service account's JSON key file (one line)
  GOOGLE_SHEET_ID             the id in the sheet's URL: docs.google.com/spreadsheets/d/<ID>/edit
  GOOGLE_SHEET_TAB            tab name (default "Tickets")
The sheet must be shared with the service account's client_email as Editor. Nobody else needs access.

Auth: a JWT signed with the key (RS256) is exchanged for a 1-hour access token, cached per instance.
Nothing here logs cell values (they contain phone numbers): errors log only the HTTP status.
"""

import base64
import json
import logging
import os
import ssl
import threading
import time
from urllib.parse import quote

import httpx
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding

log = logging.getLogger("shop_bot.sheets")

COLUMNS = ["ticket_id", "timestamp", "channel", "session", "phone", "category", "priority", "summary",
           "conversation", "status", "first_contact_time"]
SCOPE = "https://www.googleapis.com/auth/spreadsheets"
API = "https://sheets.googleapis.com/v4/spreadsheets"
TIMEOUT_SECONDS = 6
TLS = ssl.create_default_context()   # OS trust store, like app/store.py

_lock = threading.Lock()
_token = {"value": None, "exp": 0.0}
_client = None


class SheetError(Exception):
    pass


def _service_account():
    raw = os.getenv("GOOGLE_SERVICE_ACCOUNT_B64", "").strip()
    if not raw:
        return None
    try:
        info = json.loads(base64.b64decode(raw))
        return info if info.get("client_email") and info.get("private_key") else None
    except ValueError:
        log.warning("GOOGLE_SERVICE_ACCOUNT_B64 is not base64 of a JSON key file")
        return None


def sheet_id():
    return os.getenv("GOOGLE_SHEET_ID", "").strip()


def tab():
    return os.getenv("GOOGLE_SHEET_TAB", "").strip() or "Tickets"


def enabled():
    return bool(sheet_id()) and _service_account() is not None


def _http():
    global _client
    if _client is None:
        _client = httpx.Client(timeout=TIMEOUT_SECONDS, verify=TLS)
    return _client


def _b64url(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def make_assertion(info, now=None):
    """Signed JWT (RS256) for Google's OAuth token endpoint. Pure apart from the signature, for tests."""
    now = int(now or time.time())
    header = {"alg": "RS256", "typ": "JWT"}
    claims = {"iss": info["client_email"], "scope": SCOPE,
              "aud": info.get("token_uri") or "https://oauth2.googleapis.com/token",
              "iat": now, "exp": now + 3600}
    signing_input = f"{_b64url(json.dumps(header).encode())}.{_b64url(json.dumps(claims).encode())}"
    key = serialization.load_pem_private_key(info["private_key"].encode(), password=None)
    signature = key.sign(signing_input.encode(), padding.PKCS1v15(), hashes.SHA256())
    return f"{signing_input}.{_b64url(signature)}"


def _access_token():
    with _lock:
        if _token["value"] and _token["exp"] - 60 > time.time():
            return _token["value"]
    info = _service_account()
    if not info:
        raise SheetError("service account not configured")
    r = _http().post(info.get("token_uri") or "https://oauth2.googleapis.com/token",
                     data={"grant_type": "urn:ietf:params:oauth:grant-type:jwt-bearer",
                           "assertion": make_assertion(info)})
    if r.status_code != 200:
        raise SheetError(f"token: HTTP {r.status_code}")
    body = r.json()
    with _lock:
        _token.update(value=body["access_token"], exp=time.time() + int(body.get("expires_in", 3600)))
    return _token["value"]


def _request(method, url, **kwargs):
    r = _http().request(method, url, headers={"Authorization": f"Bearer {_access_token()}"}, **kwargs)
    if r.status_code >= 300:
        raise SheetError(f"{method} sheets: HTTP {r.status_code}")
    return r.json() if r.content else {}


def _range(cells):
    return quote(f"'{tab()}'!{cells}", safe="")


def append_row(values):
    """Append one row. RAW input: the phone keeps its leading 0 and nothing is read as a formula."""
    _request("POST", f"{API}/{sheet_id()}/values/{_range('A:K')}:append",
             params={"valueInputOption": "RAW", "insertDataOption": "INSERT_ROWS"}, json={"values": [values]})


def read_rows():
    """All rows of the tab, the header row included, as lists of strings."""
    return _request("GET", f"{API}/{sheet_id()}/values/{_range('A:K')}").get("values", [])


def ticket_ids():
    """The ticket ids already in the sheet (column A), to never append the same ticket twice."""
    rows = _request("GET", f"{API}/{sheet_id()}/values/{_range('A:A')}").get("values", [])
    return {r[0] for r in rows[1:] if r}


def write_header():
    _request("PUT", f"{API}/{sheet_id()}/values/{_range('A1:K1')}", params={"valueInputOption": "RAW"},
             json={"values": [COLUMNS]})


def _tab_id():
    body = _request("GET", f"{API}/{sheet_id()}", params={"fields": "sheets.properties(sheetId,title)"})
    for s in body.get("sheets", []):
        if s["properties"]["title"] == tab():
            return s["properties"]["sheetId"]
    raise SheetError(f"tab {tab()!r} not found")


def delete_rows(row_numbers):
    """Delete these sheet rows (1-based, as shown in Google Sheets). Bottom-up so the numbers stay valid."""
    if not row_numbers:
        return
    gid = _tab_id()
    requests = [{"deleteDimension": {"range": {"sheetId": gid, "dimension": "ROWS",
                                               "startIndex": n - 1, "endIndex": n}}}
                for n in sorted(set(row_numbers), reverse=True)]
    _request("POST", f"{API}/{sheet_id()}:batchUpdate", json={"requests": requests})


def add_status_dropdown():
    """Status column (J) as a dropdown: new / contacted / closed."""
    gid = _tab_id()
    rule = {"condition": {"type": "ONE_OF_LIST",
                          "values": [{"userEnteredValue": v} for v in ("new", "contacted", "closed")]},
            "strict": True, "showCustomUi": True}
    _request("POST", f"{API}/{sheet_id()}:batchUpdate", json={"requests": [{"setDataValidation": {
        "range": {"sheetId": gid, "startRowIndex": 1, "startColumnIndex": 9, "endColumnIndex": 10},
        "rule": rule}}]})
