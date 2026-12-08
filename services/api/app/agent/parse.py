"""Parsers for the model outputs of the analysis stage (facts and issues)."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass

from app.ask.codes import nfc

KHONG_CO = "KHONG_CO"

_MAX_FACTS = 8
_MAX_ISSUES = 3
_MAX_QUERY_CHARS = 500
# The marker must be followed by whitespace, so "1.5 tỷ", "10.000 đồng" and "**Chồng**" are kept intact.
_BULLET = re.compile(r"^(?:[-•*]|\d+[.)])(?:\s+|$)")


@dataclass(frozen=True)
class Issues:
    van_de: list[str]
    thieu_du_kien: list[str]
    truy_van_bo_sung: str | None


def parse_facts(text: str) -> list[str] | None:
    """None if the output is empty; [] if the model answered KHONG_CO; else up to 8 bullet lines."""
    if not text.strip():
        return None
    if KHONG_CO in text:
        return []
    facts: list[str] = []
    for line in text.splitlines():
        fact = _BULLET.sub("", line.strip()).strip()
        if fact:
            facts.append(nfc(fact))
    return facts[:_MAX_FACTS]


def _str_list(value: object, cap: int) -> list[str] | None:
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        return None
    return [nfc(x.strip()) for x in value if x.strip()][:cap]


def parse_issues(text: str) -> Issues | None:
    """Parse the JSON object embedded in the output; None on any JSON error or type mismatch."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        return None
    try:
        obj = json.loads(text[start : end + 1])
    except ValueError:
        return None
    if not isinstance(obj, dict):
        return None
    van_de = _str_list(obj.get("van_de"), _MAX_ISSUES)
    thieu = _str_list(obj.get("thieu_du_kien") or [], _MAX_ISSUES)
    truy_van = obj.get("truy_van_bo_sung")
    if van_de is None or thieu is None or (truy_van is not None and not isinstance(truy_van, str)):
        return None
    query = nfc(truy_van.strip())[:_MAX_QUERY_CHARS] if truy_van else ""
    return Issues(van_de, thieu, query or None)
