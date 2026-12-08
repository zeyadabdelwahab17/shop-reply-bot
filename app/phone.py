"""Egyptian mobile numbers, checked in code (no LLM).

valid:   01[0125] + 8 digits (11 digits), also written as +20 / 0020 + 1[0125] + 8 digits,
         with Arabic-Indic digits (٠١٢…) and spaces / dashes / dots / brackets between digits.
refusal: short "no" answers in Egyptian Arabic, Franco or English ("لا", "مش عايز", "no", ...).
mask_phones(): replaces any phone-like digit run with a placeholder before text goes to a model or a log.
"""

import re

_DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
# A run of digits that may contain separators people type inside numbers.
_CANDIDATE = re.compile(r"\+?\d[\d\s\-.()/]{6,}\d")
_VALID = re.compile(r"01[0125]\d{8}")
PHONE_PLACEHOLDER = "[رقم]"


def normalize_digits(text):
    return (text or "").translate(_DIGITS)


def _normalize_number(raw):
    """'+20 10-1234-5678' -> '01012345678'. Returns None if it is not a valid Egyptian mobile number."""
    s = re.sub(r"[\s\-.()/]", "", raw)
    for prefix in ("+20", "0020"):
        if s.startswith(prefix):
            s = s[len(prefix):]
            if not s.startswith("0"):
                s = "0" + s
            break
    return s if _VALID.fullmatch(s) else None


def extract_phone(text):
    """The first valid mobile number in the message, as 11 ASCII digits, or None."""
    for match in _CANDIDATE.finditer(normalize_digits(text)):
        phone = _normalize_number(match.group(0))
        if phone:
            return phone
    return None


def has_digits(text):
    return bool(re.search(r"\d", normalize_digits(text)))


_NO_WORDS = {"لا", "لأ", "لاء", "لاا", "لأة", "no", "nope", "la", "la2", "laa", "بلاش", "skip"}
_NO_PHRASES = ("مش عايز", "مش عايزة", "مش عاوز", "مش عاوزة", "مش هدي", "مش هديك", "مش هكتب", "مش هبعت",
               "مش حابب", "مش حابة", "مش موافق", "مش موافقة", "مش هينفع", "مش لازم", "من غير رقم", "بدون رقم",
               "مفيش رقم", "مش معايا رقم", "msh 3ayez", "msh 3awez", "mesh 3ayez", "no thanks", "no thank")


def is_refusal(text):
    """True if the customer says they don't want to give a number."""
    t = normalize_digits(text).strip().lower()
    if any(p in t for p in _NO_PHRASES):
        return True
    words = re.findall(r"[\w؀-ۿ]+", t)
    return bool(words) and len(words) <= 4 and any(w in _NO_WORDS for w in words)


def mask_phones(text):
    """Replace phone-like digit runs (10+ digits) with a placeholder. Prices, sizes and ranges stay as typed.

    Matching runs on the ASCII-digit copy; the digit mapping is 1:1 per character, so spans line up.
    """
    if not text:
        return text
    out, last = [], 0
    for match in _CANDIDATE.finditer(normalize_digits(text)):
        if len(re.sub(r"\D", "", match.group(0))) >= 10:
            out += [text[last:match.start()], PHONE_PLACEHOLDER]
            last = match.end()
    return "".join(out) + text[last:]
