"""Test discover with a hand-built DataFrame. No network."""
import pandas as pd

from ingest.discover import effect_hints, find_effect_candidates, find_guidance_candidates, new_docs_in_sitemap


def _rels(rows: list[tuple[str, str, str]]) -> pd.DataFrame:
    return pd.DataFrame(rows, columns=["doc_id", "other_doc_id", "relationship"])


RELS = _rels([
    ("47412", "92897", "Văn bản quy định hết hiệu lực 1 phần"),
    ("92897", "A1", "Văn bản quy định hết hiệu lực 1 phần"),
    ("36870", "47412", "Văn bản HD, QĐ chi tiết"),
    ("X9", "36870", "Căn cứ"),
])


def test_tim_ung_vien_tac_dong_theo_do_sau() -> None:
    found = find_effect_candidates(RELS, {"36870", "47412"})
    assert found["92897"][0] == 1
    assert found["A1"][0] == 2
    assert "X9" not in found


def test_tim_ung_vien_huong_dan() -> None:
    assert "47412" in find_guidance_candidates(RELS, {"36870"}, set())


def test_van_ban_moi_tren_sitemap_theo_tu_khoa() -> None:
    id_to_url = {
        "1": "https://vbpl.vn/van-ban/chi-tiet/luat-ket-hon-so-1--1",
        "2": "https://vbpl.vn/van-ban/chi-tiet/luat-giao-duc--2",
        "3": "https://vbpl.vn/van-ban/chi-tiet/nghi-dinh-ly-hon--3",
    }
    assert new_docs_in_sitemap(id_to_url, {"3"}, ["ket-hon", "ly-hon"]) == [
        ("1", "https://vbpl.vn/van-ban/chi-tiet/luat-ket-hon-so-1--1"),
    ]


def test_effect_hints_lay_doan_nhac_va_dong_sua_doi() -> None:
    html = (
        "<html><body>"
        "<p>Sửa đổi, bổ sung một số điều của Nghị định số 126/2014/NĐ-CP như sau:</p>"
        "<p>1. Sửa đổi khoản 2 Điều 5 như sau:</p>"
        "</body></html>"
    )
    lines = effect_hints(html, "126/2014/NĐ-CP")
    assert len(lines) == 2
    assert lines[0].startswith("Sửa đổi, bổ sung một số điều")
    assert lines[1].strip() == "1. Sửa đổi khoản 2 Điều 5 như sau:"
