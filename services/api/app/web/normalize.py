"""Normalise the question to use as the grouping key of the history."""
from __future__ import annotations

import re
import unicodedata

_WS = re.compile(r"\s+")
_TAIL = re.compile(r"[\s?.!…,;:]+$")


def normalize_question(q: str) -> str:
    """NFC, lowercase, collapse whitespace, remove trailing punctuation and whitespace. Punctuation inside the text is kept."""
    s = unicodedata.normalize("NFC", q).lower()
    s = _WS.sub(" ", s).strip()
    return _TAIL.sub("", s)
