"""Decode the React Server Components payload embedded in the vbpl.vn detail page.
Concatenate every push([1,"..."]) string -> a stream of records:
  <hexid>:<json>\n            (may have a prefix such as HL or I before the JSON)
  <hexid>:T<hexlen>,<text>    text is exactly <hexlen> UTF-8 BYTES long, with no ending \n
"""
from __future__ import annotations
import json, re
from dataclasses import dataclass
from typing import Any

PUSH_RE = re.compile(r"self\.__next_f\.push\((\[.*?\])\)</script>", re.S)
JSONLD_RE = re.compile(r'<script[^>]*type="application/ld\+json"[^>]*>(.*?)</script>', re.S)
HEX_RE = re.compile(r"[0-9a-f]+")

class RscError(ValueError):
    """HTML does not contain an RSC payload in the expected format."""

@dataclass(frozen=True)
class FlightRow:
    kind: str   # "json" | "text"
    value: str

@dataclass
class VbplPage:
    doc: dict                 # initialDoc
    content_html: str | None  # full HTML text (contains <p class="prov-*">)
    jsonld: dict | None       # schema.org/Legislation

def extract_flight_payload(page_html: str) -> bytes:
    parts: list[str] = []
    for m in PUSH_RE.finditer(page_html):
        try:
            arr = json.loads(m.group(1))
        except json.JSONDecodeError as exc:
            raise RscError(f"push is not valid JSON at position {m.start()}") from exc
        if isinstance(arr, list) and len(arr) >= 2 and arr[0] == 1 and isinstance(arr[1], str):
            parts.append(arr[1])
    if not parts:
        raise RscError("self.__next_f.push([1, ...]) not found")
    return "".join(parts).encode("utf-8")

def parse_flight_rows(payload: bytes) -> dict[str, FlightRow]:
    rows: dict[str, FlightRow] = {}
    pos, n = 0, len(payload)
    while pos < n:
        if payload[pos:pos + 1] == b"\n":
            pos += 1
            continue
        colon = payload.find(b":", pos)
        if colon < 0:
            raise RscError(f"Record is missing ':' at byte {pos}")
        row_id = payload[pos:colon].decode("ascii", errors="replace")
        if not HEX_RE.fullmatch(row_id):
            raise RscError(f"invalid record id {row_id!r} at byte {pos}")
        if payload[colon + 1:colon + 2] == b"T":
            comma = payload.find(b",", colon)
            length = int(payload[colon + 2:comma], 16)
            start, end = comma + 1, comma + 1 + length
            if end > n:
                raise RscError(f"Text record {row_id} is {length} bytes long, exceeding the payload")
            rows[row_id] = FlightRow("text", payload[start:end].decode("utf-8"))
            pos = end
        else:
            nl = payload.find(b"\n", colon)
            end = n if nl < 0 else nl
            rows[row_id] = FlightRow("json", payload[colon + 1:end].decode("utf-8"))
            pos = end + 1
    return rows

def _loads_row(value: str) -> Any:
    try:
        return json.loads(value)
    except json.JSONDecodeError:
        return json.loads(re.sub(r"^[A-Z]+", "", value))   # strip prefixes such as "I[" or "HL["

def _find_key(obj: Any, key: str) -> Any:
    stack = [obj]
    while stack:
        cur = stack.pop()
        if isinstance(cur, dict):
            if key in cur:
                return cur[key]
            stack.extend(cur.values())
        elif isinstance(cur, list):
            stack.extend(cur)
    return None

def resolve_ref(value: Any, rows: dict[str, FlightRow]) -> Any:
    """'$2b' -> content of record 2b; '$$x' -> string '$x'; anything else is kept as is."""
    if isinstance(value, str) and value.startswith("$"):
        if value.startswith("$$"):
            return value[1:]
        ref = value[1:]
        if HEX_RE.fullmatch(ref):
            row = rows.get(ref)
            if row is None:
                raise RscError(f"Referenced record not found: {value}")
            return row.value if row.kind == "text" else _loads_row(row.value)
    return value

def extract_legislation_jsonld(page_html: str) -> dict | None:
    for m in JSONLD_RE.finditer(page_html):
        try:
            data = json.loads(m.group(1))
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("@type") == "Legislation":
            return data
    return None

def parse_vbpl_page(page_html: str) -> VbplPage:
    rows = parse_flight_rows(extract_flight_payload(page_html))
    doc = None
    for row in rows.values():
        if row.kind == "json" and '"initialDoc"' in row.value:
            doc = _find_key(_loads_row(row.value), "initialDoc")
            if isinstance(doc, dict):
                break
    if not isinstance(doc, dict):
        raise RscError("initialDoc not found")
    content = None
    raw = (doc.get("documentContent") or {}).get("content")
    if raw:
        content = resolve_ref(raw, rows)
        if not isinstance(content, str):
            raise RscError("documentContent.content is not a string")
    return VbplPage(doc=doc, content_html=content, jsonld=extract_legislation_jsonld(page_html))
