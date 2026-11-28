"""Read the evaluation set (JSONL) and map each legal basis (căn cứ: so_hieu, Điều) to dieu_khoan in Postgres.

Convention: files are read with utf-8-sig (may contain a BOM, CRLF line endings); all strings are normalised to NFC (CLAUDE.md).
"""
from __future__ import annotations

import json
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass, field
from pathlib import Path

import psycopg

LOAI_DANH_GIA: tuple[str, ...] = ("tra_cuu", "tinh_huong")
TAP_HOP_LE: tuple[str, ...] = ("dev", "test")

# Look up an Article by (document number, Article number), only among documents in scope
RESOLVE_SQL = """
SELECT d.id::text AS dieu_khoan_id, d.tinh_trang, v.so_hieu
FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id
WHERE v.trong_pham_vi AND v.so_hieu = %s AND d.dieu_so = %s
"""


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


@dataclass(frozen=True)
class EvalItem:
    id: str
    cau_hoi: str
    loai: str
    do_kho: str
    tap: str
    nguon: str                                  # original dataset name, or "tu_soan" (self-written)
    can_cu: tuple[tuple[str, str], ...]         # ((so_hieu, dieu), ...)


@dataclass
class LoadResult:
    items: list[EvalItem] = field(default_factory=list)
    bo_qua: list[tuple[str, str]] = field(default_factory=list)   # (id, reason)
    tong_dong: int = 0


def _parse_item(obj: dict) -> EvalItem | None:
    """Return None if the record type is not used for evaluation. Raise ValueError if the structure is wrong."""
    loai = obj.get("loai", "")
    if loai not in LOAI_DANH_GIA:
        return None
    can_cu = tuple((_nfc(str(c["so_hieu"])), _nfc(str(c["dieu"]))) for c in obj.get("can_cu") or [])
    nguon_raw = obj.get("nguon") or {}
    nguon = nguon_raw.get("dataset", "tu_soan") if isinstance(nguon_raw, dict) else str(nguon_raw)
    return EvalItem(id=str(obj["id"]), cau_hoi=_nfc(obj["cau_hoi"]), loai=loai,
                    do_kho=str(obj.get("do_kho", "")), tap=str(obj.get("tap", "")),
                    nguon=str(nguon), can_cu=can_cu)


def load_items(paths: Iterable[Path]) -> LoadResult:
    """Read several JSONL files. Keep only loai ∈ {tra_cuu, tinh_huong} that have can_cu. A duplicate id raises ValueError."""
    result = LoadResult()
    seen: set[str] = set()
    for path in paths:
        with path.open(encoding="utf-8-sig") as fh:
            for lineno, line in enumerate(fh, start=1):
                line = line.strip()
                if not line:
                    continue
                result.tong_dong += 1
                try:
                    obj = json.loads(line)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"{path}:{lineno}: JSON error: {exc}") from exc
                item = _parse_item(obj)
                if item is None:
                    result.bo_qua.append((str(obj.get("id", f"{path.name}:{lineno}")),
                                          f"type '{obj.get('loai', '')}' is not used for evaluation"))
                    continue
                if item.id in seen:
                    raise ValueError(f"duplicate id in evaluation set: {item.id} ({path}:{lineno})")
                seen.add(item.id)
                if not item.can_cu:
                    result.bo_qua.append((item.id, "no legal basis (can_cu is empty)"))
                    continue
                result.items.append(item)
    return result


def resolve_gold(conn: psycopg.Connection, items: Iterable[EvalItem]) -> dict[str, dict[str, tuple[str, str]]]:
    """Return {item_id: {dieu_khoan_id: (so_hieu, tinh_trang)}}. If a legal basis cannot be resolved, raise ValueError with the list."""
    gold: dict[str, dict[str, tuple[str, str]]] = {}
    missing: list[tuple[str, str, str]] = []
    for item in items:
        entry: dict[str, tuple[str, str]] = {}
        for so_hieu, dieu in item.can_cu:
            rows = conn.execute(RESOLVE_SQL, (so_hieu, dieu)).fetchall()
            if not rows:
                missing.append((item.id, so_hieu, dieu))
            for r in rows:
                entry[r["dieu_khoan_id"]] = (r["so_hieu"], r["tinh_trang"])
        gold[item.id] = entry
    if missing:
        chi_tiet = "; ".join(f"({i}, {s}, Điều {d})" for i, s, d in missing[:50])
        raise ValueError(f"{len(missing)} legal basis entries not in DB: {chi_tiet}")
    return gold
