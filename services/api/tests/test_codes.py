"""Tests the citation code table (spec web-v1 §5.2, Task 5)."""
from __future__ import annotations

import unicodedata

import psycopg
import pytest

from app.ask.codes import ArticleCtx, build_code_table, build_context, viet_tat
from tests.fakes import D8, D8_CAU_TRUC

D5 = ArticleCtx(
    dieu_khoan_id="id-d5",
    so_hieu="52/2014/QH13",
    ten_ngan="Luật Hôn nhân và gia đình 2014",
    dieu_so="5",
    tieu_de="Bảo vệ chế độ hôn nhân và gia đình",
    noi_dung=(
        "Điều 5. Bảo vệ chế độ hôn nhân và gia đình\n"
        "1. Quan hệ hôn nhân và gia đình được tôn trọng.\n"
        "2. Nghiêm cấm:\n"
        "a) Điều thứ nhất;\n"
        "b) Điều thứ hai;\n"
        "c) Điều thứ ba;\n"
        "d) Điều thứ tư;\n"
        "đ) Điều thứ năm."
    ),
    cau_truc={
        "mo_dau": [],
        "khoan": [
            {"so": "1", "noi_dung": "1. Quan hệ hôn nhân và gia đình được tôn trọng.", "diem": []},
            {
                "so": "2",
                "noi_dung": (
                    "2. Nghiêm cấm:\na) Điều thứ nhất;\nb) Điều thứ hai;\nc) Điều thứ ba;\n"
                    "d) Điều thứ tư;\nđ) Điều thứ năm."
                ),
                "diem": [
                    {"so": "a", "noi_dung": "a) Điều thứ nhất;"},
                    {"so": "b", "noi_dung": "b) Điều thứ hai;"},
                    {"so": "c", "noi_dung": "c) Điều thứ ba;"},
                    {"so": "d", "noi_dung": "d) Điều thứ tư;"},
                    {"so": "đ", "noi_dung": "đ) Điều thứ năm."},
                ],
            },
        ],
    },
    tinh_trang="con_hieu_luc",
    ghi_chu_hieu_luc=None,
    trich_dan="Điều 5 Luật Hôn nhân và gia đình 2014",
    nguon_url=None,
)

DX = ArticleCtx(
    dieu_khoan_id="id-dx",
    so_hieu="126/2014/NĐ-CP",
    ten_ngan="Nghị định 126/2014/NĐ-CP",
    dieu_so="3",
    tieu_de="Thỏa thuận về áp dụng tập quán",
    noi_dung="Điều 3. Thỏa thuận về áp dụng tập quán\nNội dung không chia khoản.",
    cau_truc={"mo_dau": [], "khoan": []},
    tinh_trang="con_hieu_luc",
    ghi_chu_hieu_luc=None,
    trich_dan="Điều 3 Nghị định 126/2014/NĐ-CP",
    nguon_url=None,
)


def test_codes_are_continuous_across_articles() -> None:
    t = build_code_table([D8, D5, DX])
    assert list(t.entries) == [
        "N1", "N1a", "N1b", "N1c", "N1d", "N2",
        "N3", "N4", "N4a", "N4b", "N4c", "N4d", "N4đ", "N5",
    ]
    assert t.entries["N5"].khoan is None and t.entries["N5"].dieu_so == "3"


def test_labels() -> None:
    t = build_code_table([D8, D5, DX])
    assert t.lookup("N1a").label() == "điểm a khoản 1 Điều 8, Luật Hôn nhân và gia đình 2014"
    assert t.lookup("N2").label() == "khoản 2 Điều 8, Luật Hôn nhân và gia đình 2014"
    assert t.lookup("N5").label() == "Điều 3, Nghị định 126/2014/NĐ-CP"
    assert t.lookup("N1a").label(with_doc=False) == "điểm a khoản 1 Điều 8"


def test_label_falls_back_to_so_hieu_when_ten_ngan_empty() -> None:
    # Some documents in the DB have an empty ten_ngan (for example Nghị định (Decree) 155/2018/NĐ-CP), so the label must not become "Điều 3, ".
    khong_ten = ArticleCtx(**{**DX.__dict__, "ten_ngan": ""})
    t = build_code_table([khong_ten])
    assert t.lookup("N1").label() == "Điều 3, 126/2014/NĐ-CP"


def test_lookup_normalizes_and_rejects_unknown() -> None:
    t = build_code_table([D8])
    assert t.lookup("n1A") == t.entries["N1a"]
    assert t.lookup("N01") == t.entries["N1"]
    assert t.lookup("N9") is None
    assert t.lookup("N1z") is None
    assert t.lookup("bất kỳ") is None


def test_lookup_letter_d_stroke() -> None:
    t = build_code_table([D8, D5])
    assert t.lookup("N4đ") is t.entries["N4đ"]
    assert t.lookup("N4Đ") is t.entries["N4đ"]
    nfd = unicodedata.normalize("NFD", "N4đ")
    assert t.lookup(nfd) is t.entries["N4đ"]


def test_to_public_has_no_code() -> None:
    public = build_code_table([D8]).lookup("N1").to_public()
    assert "code" not in public
    assert public["nhan"] == "khoản 1 Điều 8, Luật Hôn nhân và gia đình 2014"
    assert public["nhan_ngan"] == "khoản 1 Điều 8"
    assert public["ten_viet_tat"] is None  # Luật (Law): the card does not record the document name
    assert public["khoan"] == "1" and public["diem"] is None


@pytest.mark.parametrize(
    ("so_hieu", "mong_doi"),
    [
        ("52/2014/QH13", None),
        ("126/2014/NĐ-CP", "NĐ 126/2014"),
        ("01/2016/TTLT-TANDTC-VKSNDTC-BTP", "TTLT 01/2016"),
        ("34/2017/TT-BYT", "TT 34/2017"),
        (unicodedata.normalize("NFD", "207/2025/NĐ-CP"), "NĐ 207/2025"),
        ("số hiệu lạ", "số hiệu lạ"),
        ("", None),
    ],
)
def test_viet_tat(so_hieu: str, mong_doi: str | None) -> None:
    assert viet_tat(so_hieu) == mong_doi


def test_public_has_viet_tat_for_non_law() -> None:
    t = build_code_table([D8, DX])
    assert t.lookup("N3").to_public()["ten_viet_tat"] == "NĐ 126/2014"
    # The entry at Điều (Article) level, for an article with khoản (Clause) (built in ref_for), also carries the short name.
    assert t.ref_for(D8, None, None).viet_tat is None
    ttlt = ArticleCtx(**{**D8.__dict__, "dieu_khoan_id": "id-tt", "so_hieu": "01/2016/TTLT-TANDTC"})
    t2 = build_code_table([ttlt])
    assert t2.ref_for(ttlt, None, None).viet_tat == "TTLT 01/2016"
    assert t2.lookup("N1a").to_public()["ten_viet_tat"] == "TTLT 01/2016"


def test_ref_for_checks_structure() -> None:
    t = build_code_table([D8])
    assert t.ref_for(D8, "1", "a").code == "N1a"
    assert t.ref_for(D8, "3", None) is None
    assert t.ref_for(D8, "2", "a") is None
    assert t.ref_for(D8, None, None).khoan is None


def test_ref_for_article_without_khoan() -> None:
    t = build_code_table([D8, DX])
    assert t.ref_for(DX, None, None).code == "N3"
    assert t.ref_for(DX, "1", None) is None


def test_find_article_ignores_case() -> None:
    t = build_code_table([D8, D5])
    assert [a.dieu_khoan_id for a in t.find_article("8")] == ["id-d8"]
    assert t.find_article("99") == []


def test_context_lines() -> None:
    ctx = build_context(build_code_table([D8, DX]))
    assert "[N1] 1. Nam, nữ kết hôn với nhau phải tuân theo các điều kiện sau đây:\n" in ctx
    assert "[N1a] a) Nam từ đủ 20 tuổi trở lên, nữ từ đủ 18 tuổi trở lên;" in ctx
    assert "[N2] 2. Nhà nước không thừa nhận" in ctx
    assert "[N3] Nội dung không chia khoản." in ctx
    # The Điều heading line must not be included in the coded content.
    assert "[N3] Điều 3." not in ctx


def test_context_marks_amended_article() -> None:
    sua = ArticleCtx(**{**D8.__dict__, "tinh_trang": "da_sua_doi"})
    assert "đã được sửa đổi" in build_context(build_code_table([sua]))
    assert "đã được sửa đổi" not in build_context(build_code_table([D8]))


def test_context_includes_amendment_note() -> None:
    sua = ArticleCtx(**{**D8.__dict__, "tinh_trang": "da_sua_doi",
                        "ghi_chu_hieu_luc": "sua_doi bởi vbpl 179416. Khoản 3: thay 'TAND cấp huyện' bằng 'TAND khu vực' (Luật 81/2025/QH15). "
                                            "Chủ dự án xác nhận đúng ngày 27/11/2026"})
    ctx = build_context(build_code_table([sua]))
    assert "Nội dung sửa đổi: Khoản 3: thay 'TAND cấp huyện' bằng 'TAND khu vực' (Luật 81/2025/QH15)." in ctx
    assert "áp dụng nội dung sửa đổi" in ctx
    assert "Chủ dự án" not in ctx and "vbpl 179416" not in ctx  # internal notes never reach the model
    # A note on an Article still in effect is not added
    assert "Nội dung sửa đổi" not in build_context(build_code_table([ArticleCtx(**{**D8.__dict__, "ghi_chu_hieu_luc": "x"})]))


def test_context_mo_dau_has_no_code() -> None:
    co_mo_dau = ArticleCtx(**{**D8.__dict__, "cau_truc": {**D8_CAU_TRUC, "mo_dau": ["Mở đầu chung."]}})
    ctx = build_context(build_code_table([co_mo_dau]))
    assert "Mở đầu chung." in ctx
    assert "[N1] 1. Nam" in ctx  # the code still starts at the khoản, mo_dau does not take a code


@pytest.mark.db
def test_codes_from_db_article_8(db_conn: psycopg.Connection) -> None:
    row = db_conn.execute(
        """
        SELECT dk.id::text AS dieu_khoan_id, vb.so_hieu, vb.ten_ngan, dk.dieu_so, dk.dieu_tieu_de AS tieu_de,
               dk.noi_dung, dk.cau_truc, dk.tinh_trang, dk.ghi_chu_hieu_luc, dk.trich_dan
        FROM dieu_khoan dk JOIN van_ban vb ON vb.id = dk.van_ban_id
        WHERE vb.so_hieu = '52/2014/QH13' AND dk.dieu_so = '8'
        """
    ).fetchone()
    assert row is not None
    art = ArticleCtx(**row, nguon_url=None)
    t = build_code_table([art])
    assert list(t.entries) == ["N1", "N1a", "N1b", "N1c", "N1d", "N2"]
    assert t.lookup("N1a").label() == "điểm a khoản 1 Điều 8, Luật Hôn nhân và gia đình 2014"
    assert t.lookup("N2").label() == "khoản 2 Điều 8, Luật Hôn nhân và gia đình 2014"


def test_with_scores_and_article_items():
    from dataclasses import replace

    from app.ask.codes import article_items, with_scores
    from app.retrieval.types import Chunk

    def chunk(score_rerank: float) -> Chunk:
        return Chunk(
            chunk_id=f"c-{score_rerank}", dieu_khoan_id=D8.dieu_khoan_id, van_ban_id=1, so_hieu=D8.so_hieu,
            dieu_so="8", khoan_so=None, trich_dan="", tinh_trang="con_hieu_luc", noi_dung="", rerank_text="",
            score=score_rerank, score_retrieval=0.5, score_rerank=score_rerank,
        )

    # Chunks come sorted by descending score: the first chunk of each Điều decides its scores
    scored = with_scores([replace(D8, diem_rerank=None, diem_tim=None)], [chunk(3.0), chunk(1.0)])
    assert scored[0].diem_rerank == 3.0
    item = article_items(scored)[0]
    assert set(item) == {"dieu_khoan_id", "nhan", "tieu_de", "tinh_trang", "diem_rerank", "diem_tim"}
    assert item["nhan"] == f"Điều 8, {D8.ten_ngan}"
