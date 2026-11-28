import re, unicodedata
_INVISIBLE = dict.fromkeys(map(ord, "​‌‍﻿"), None)
def nfc(s: str) -> str: return unicodedata.normalize("NFC", s)
def clean_text(s: str) -> str:
    """NFC, drop invisible characters, nbsp->space, collapse whitespace in each line, drop empty lines."""
    s = nfc(s).translate(_INVISIBLE).replace("\xa0", " ")
    return "\n".join(l for l in (" ".join(x.split()) for x in s.split("\n")) if l)
def one_line(s: str) -> str: return " ".join(s.split())
def compact(s: str) -> str:
    """Remove all whitespace and '|' — used for exact-text comparison (verify)."""
    return re.sub(r"[\s|]+", "", nfc(s).translate(_INVISIBLE).replace("\xa0", " "))
def slugify(s: str) -> str:
    s = unicodedata.normalize("NFD", nfc(s).replace("đ", "d").replace("Đ", "D"))
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
def none_if_blank(v) -> str | None:
    if v is None or (isinstance(v, float) and v != v): return None   # None/NaN
    s = nfc(str(v)).strip(); return s or None
