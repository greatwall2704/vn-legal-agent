"""Unit tests for grouping history, describing data and preparing Điều (Article) entries (Task 8). No DB needed.

Run: docker compose run --rm --no-deps api pytest -q tests/test_history.py
"""
from __future__ import annotations

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from app.web.history import (
    TINH_TRANG_HIEN_THI,
    HoiThoaiRow,
    chuan_bi_dieu,
    day_label,
    describe_corpus,
    group_history,
    link_vbpl,
)

VN = ZoneInfo("Asia/Ho_Chi_Minh")
NOW = datetime(2026, 11, 28, 3, 0, tzinfo=timezone.utc)  # 10:00 on 28/11, Vietnam time


def test_day_label() -> None:
    assert day_label(date(2026, 11, 28), date(2026, 11, 28)) == "Hôm nay"
    assert day_label(date(2026, 11, 27), date(2026, 11, 28)) == "Hôm qua"
    assert day_label(date(2026, 11, 20), date(2026, 11, 28)) == "20/11/2026"


def test_group_history_uses_vn_day() -> None:
    rows = [
        HoiThoaiRow("a", "q1", 2, datetime(2026, 11, 27, 17, 30, tzinfo=timezone.utc), "xong", False),  # 00:30 on 28/11, Vietnam time
        HoiThoaiRow("b", "q2", 1, datetime(2026, 11, 27, 10, 0, tzinfo=timezone.utc), "loi", False),
        HoiThoaiRow("c", "q3", 1, datetime(2026, 11, 20, 1, 0, tzinfo=timezone.utc), "xong", False),
    ]
    g = group_history(rows, NOW, VN)
    assert [x["nhan"] for x in g] == ["Hôm nay", "Hôm qua", "20/11/2026"]
    assert g[0]["muc"][0]["so_luot"] == 2
    assert g[0]["muc"][0]["id"] == "a"
    assert g[0]["muc"][0]["tieu_de"] == "q1"
    assert g[0]["muc"][0]["cap_nhat_luc"] == "2026-11-27T17:30:00+00:00"
    assert set(g[0]["muc"][0]) == {"id", "tieu_de", "so_luot", "trang_thai", "dang_chay", "cap_nhat_luc"}


def test_group_history_sorts_newest_first_even_if_input_unsorted() -> None:
    rows = [
        HoiThoaiRow("old", "cu", 1, datetime(2026, 11, 20, 1, 0, tzinfo=timezone.utc), "xong", False),
        HoiThoaiRow("new", "moi", 1, datetime(2026, 11, 28, 1, 0, tzinfo=timezone.utc), "xong", True),
    ]
    g = group_history(rows, NOW, VN)
    assert [x["muc"][0]["id"] for x in g] == ["new", "old"]
    assert g[0]["muc"][0]["dang_chay"] is True


def test_describe_corpus_uses_loai_and_ten_ngan() -> None:
    # Matches exactly the 7 documents in scope that are currently in the DB (Q7, revised a second time)
    rows = [
        {"ten_ngan": "Luật Hôn nhân và gia đình 2014", "so_hieu": "52/2014/QH13", "loai": "luat"},
        {"ten_ngan": "Nghị định 120/2025/NĐ-CP", "so_hieu": "120/2025/NĐ-CP", "loai": "nghi_dinh"},
        {"ten_ngan": "Nghị định 126/2014/NĐ-CP", "so_hieu": "126/2014/NĐ-CP", "loai": "nghi_dinh"},
        {"ten_ngan": "Nghị định 207/2025/NĐ-CP", "so_hieu": "207/2025/NĐ-CP", "loai": "nghi_dinh"},
        {"ten_ngan": "Thông tư 34/2017/TT-BYT", "so_hieu": "34/2017/TT-BYT", "loai": "thong_tu"},
        {"ten_ngan": "Thông tư 38/2025/TT-BYT", "so_hieu": "38/2025/TT-BYT", "loai": "thong_tu"},
        {"ten_ngan": "Thông tư liên tịch 01/2016/TTLT", "so_hieu": "01/2016/TTLT", "loai": "ttlt"},
    ]
    assert describe_corpus(rows) == (
        "Luật Hôn nhân và gia đình 2014, 3 nghị định, 2 thông tư, 1 thông tư liên tịch"
    )


def test_describe_corpus_law_only() -> None:
    rows = [{"ten_ngan": "Luật Hôn nhân và gia đình 2014", "so_hieu": "52/2014/QH13", "loai": "luat"}]
    assert describe_corpus(rows) == "Luật Hôn nhân và gia đình 2014"


def test_describe_corpus_law_without_ten_ngan_falls_back_to_so_hieu() -> None:
    rows = [{"ten_ngan": "", "so_hieu": "52/2014/QH13", "loai": "luat"}]
    assert describe_corpus(rows) == "52/2014/QH13"


def test_describe_corpus_unknown_loai_kept_as_is() -> None:
    rows = [{"ten_ngan": "x", "so_hieu": "y", "loai": "quyet_dinh"}]
    assert describe_corpus(rows) == "1 quyet_dinh"


def test_describe_corpus_empty() -> None:
    assert describe_corpus([]) == "Chưa có văn bản nào trong phạm vi"


def test_tinh_trang_hien_thi_da_sua_doi_says_original_text() -> None:
    assert TINH_TRANG_HIEN_THI["da_sua_doi"].startswith("Đã được sửa đổi")
    assert "nguyên văn gốc" in TINH_TRANG_HIEN_THI["da_sua_doi"]


def test_link_vbpl_only_vbpl_domain() -> None:
    assert link_vbpl("https://vbpl.vn/abc") == "https://vbpl.vn/abc"
    assert link_vbpl("http://evil") is None
    assert link_vbpl(None) is None


def test_chuan_bi_dieu_shape_and_link() -> None:
    raw = {
        "dieu_khoan_id": "11111111-1111-1111-1111-111111111111",
        "nhan": "Điều 31 Luật HN&GĐ 2014",
        "ten_van_ban": "Luật Hôn nhân và gia đình",
        "so_hieu": "52/2014/QH13",
        "dieu_so": "31",
        "tieu_de": "Tài sản riêng",
        "noi_dung": "Điều 31. Tài sản riêng",
        "cau_truc": {"mo_dau": [], "khoan": []},
        "tinh_trang": "da_sua_doi",
        "ghi_chu_hieu_luc": "Sửa đổi bởi ...",
        "tinh_trang_van_ban": "con_hieu_luc",
        "nguon_url": "http://evil",
    }
    out = chuan_bi_dieu(raw)
    assert set(out) == {
        "dieu_khoan_id", "nhan", "ten_van_ban", "so_hieu", "dieu_so", "tieu_de", "noi_dung",
        "cau_truc", "tinh_trang", "tinh_trang_hien_thi", "ghi_chu_hieu_luc", "tinh_trang_van_ban",
        "link_vbpl",
    }
    assert out["link_vbpl"] is None
    assert out["tinh_trang_hien_thi"] == TINH_TRANG_HIEN_THI["da_sua_doi"]
    assert out["ghi_chu_hieu_luc"] == "Sửa đổi bởi ..."
