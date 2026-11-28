"""Pure functions for the web read endpoints (Task 8): group history, day labels, corpus description, prepare Articles (Điều).

No DB access. The input data is read by `app/web/store.py`.
"""
from __future__ import annotations

from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo

# Display labels for the legal-effect status of an Article (spec: verbatim Article section)
TINH_TRANG_HIEN_THI: dict[str, str] = {
    "con_hieu_luc": "Còn hiệu lực",
    "da_sua_doi": "Đã được sửa đổi, bổ sung (nội dung dưới đây là nguyên văn gốc)",
    "het_hieu_luc": "Hết hiệu lực",
    "ngung_hieu_luc": "Ngưng hiệu lực",
    "chua_co_hieu_luc": "Chưa có hiệu lực",
    "chua_xac_dinh": "Chưa xác định hiệu lực",
}

# Document type names used in the description sentence. Luật (Law) is written by ten_ngan and is not counted by type (Q7)
TEN_LOAI: dict[str, str] = {
    "nghi_dinh": "nghị định",
    "thong_tu": "thông tư",
    "ttlt": "thông tư liên tịch",
}

# Only trust vbpl.vn links (already present in van_ban.nguon_url). No crawling, no gateway API calls
VBPL_PREFIX = "https://vbpl.vn/"


@dataclass
class HoiThoaiRow:
    """One conversation in the history list, with the status of its latest turn."""

    id: str
    tieu_de: str
    so_luot: int
    cap_nhat_luc: datetime
    trang_thai: str
    dang_chay: bool


def day_label(d: date, today: date) -> str:
    """Day group label: 'Hôm nay' (today), 'Hôm qua' (yesterday) or dd/mm/yyyy."""
    so_ngay = (today - d).days
    if so_ngay == 0:
        return "Hôm nay"
    if so_ngay == 1:
        return "Hôm qua"
    return f"{d:%d/%m/%Y}"


def group_history(rows: list[HoiThoaiRow], now: datetime, tz: ZoneInfo) -> list[dict[str, Any]]:
    """Group conversations by the day (Vietnam time) of `cap_nhat_luc`, newest → oldest. Within each group, also newest → oldest."""
    today = now.astimezone(tz).date()
    nhom: dict[date, list[dict[str, Any]]] = {}
    for row in sorted(rows, key=lambda r: r.cap_nhat_luc, reverse=True):
        ngay = row.cap_nhat_luc.astimezone(tz).date()
        nhom.setdefault(ngay, []).append(
            {
                "id": row.id,
                "tieu_de": row.tieu_de,
                "so_luot": row.so_luot,
                "trang_thai": row.trang_thai,
                "dang_chay": row.dang_chay,
                "cap_nhat_luc": row.cap_nhat_luc.isoformat(),
            }
        )
    return [
        {"nhan": day_label(ngay, today), "muc": muc}
        for ngay, muc in sorted(nhom.items(), key=lambda kv: kv[0], reverse=True)
    ]


def describe_corpus(rows: list[dict[str, Any]]) -> str:
    """Description sentence of the data from the documents in scope (Q7, second revision).

    Luật (Law) is written by `ten_ngan` (or `so_hieu` if missing). Other documents are counted by type, for example
    'Luật ..., 3 nghị định, 2 thông tư, 1 thông tư liên tịch' (Law ..., 3 decrees, 2 circulars, 1 joint circular).
    Unknown types keep their type name.
    """
    if not rows:
        return "Chưa có văn bản nào trong phạm vi"
    ten_luat: list[str] = []
    dem: Counter[str] = Counter()
    for r in rows:
        loai = r.get("loai") or ""
        if loai == "luat":
            ten = (r.get("ten_ngan") or "").strip() or (r.get("so_hieu") or "").strip()
            if ten:
                ten_luat.append(ten)
        else:
            dem[loai] += 1
    # Fixed order: known types in TEN_LOAI order, then unknown types alphabetically
    thu_tu = [loai for loai in TEN_LOAI if loai in dem] + sorted(loai for loai in dem if loai not in TEN_LOAI)
    phan = [*ten_luat, *(f"{dem[loai]} {TEN_LOAI.get(loai, loai)}" for loai in thu_tu)]
    return ", ".join(phan)


def link_vbpl(nguon_url: str | None) -> str | None:
    """Return the vbpl.vn link if it has the right prefix, otherwise None."""
    if nguon_url and nguon_url.startswith(VBPL_PREFIX):
        return nguon_url
    return None


def chuan_bi_dieu(row: dict[str, Any]) -> dict[str, Any]:
    """Convert one Article row (already JOINed with van_ban) into the form returned by the API. The raw nguon_url is not returned."""
    tinh_trang = row["tinh_trang"]
    return {
        "dieu_khoan_id": row["dieu_khoan_id"],
        "nhan": row["nhan"],
        "ten_van_ban": row["ten_van_ban"],
        "so_hieu": row["so_hieu"],
        "dieu_so": row["dieu_so"],
        "tieu_de": row["tieu_de"],
        "noi_dung": row["noi_dung"],
        "cau_truc": row["cau_truc"],
        "tinh_trang": tinh_trang,
        "tinh_trang_hien_thi": TINH_TRANG_HIEN_THI.get(tinh_trang, tinh_trang),
        "ghi_chu_hieu_luc": row["ghi_chu_hieu_luc"],
        "tinh_trang_van_ban": row["tinh_trang_van_ban"],
        "link_vbpl": link_vbpl(row["nguon_url"]),
    }
