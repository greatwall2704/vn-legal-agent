"""Test the prov-* parser on three real fixtures and on synthetic HTML."""
import unicodedata

import pytest

from ingest.provisions import parse_provisions

LUAT_52, ND_126, TTLT_01 = 36870, 47412, 97615


def _html(*pairs: tuple[str | None, str]) -> str:
    """Build HTML from (class, content) pairs. class "TABLE" inserts the raw table HTML; None is a <p> without a class."""
    out = []
    for cls, inner in pairs:
        if cls == "TABLE":
            out.append(inner)
        elif cls is None:
            out.append(f"<p>{inner}</p>")
        else:
            out.append(f'<p class="{cls}">{inner}</p>')
    return "\n".join(out)


def _n_items(doc) -> int:
    return sum(len(c.items) for a in doc.articles for c in a.clauses)


# ---------- Real data ----------

@pytest.mark.parametrize(
    ("vbpl_id", "n_dieu", "n_khoan", "n_diem"),
    [(LUAT_52, 133, 294, 80), (ND_126, 67, 167, 101), (TTLT_01, 9, 27, 22)],
)
def test_real_counts_no_warnings(parsed_doc, vbpl_id, n_dieu, n_khoan, n_diem):
    doc = parsed_doc(vbpl_id)
    assert len(doc.articles) == n_dieu
    assert sum(len(a.clauses) for a in doc.articles) == n_khoan
    assert _n_items(doc) == n_diem
    assert doc.warnings == []
    assert [a.dieu_so for a in doc.articles] == [str(i) for i in range(1, n_dieu + 1)]


def test_luat52_dieu8(parsed_doc):
    a = next(x for x in parsed_doc(LUAT_52).articles if x.dieu_so == "8")
    assert a.heading == "Điều 8. Điều kiện kết hôn"
    assert a.chuong == "Chương II. KẾT HÔN"
    assert a.muc is None
    assert [c.so for c in a.clauses] == ["1", "2"]
    assert [it.so for it in a.clauses[0].items] == ["a", "b", "c", "d"]
    assert a.clauses[0].lines[0] == "1. Nam, nữ kết hôn với nhau phải tuân theo các điều kiện sau đây:"
    assert a.clauses[-1].lines[-1] == "2. Nhà nước không thừa nhận hôn nhân giữa những người cùng giới tính."


def test_nd126_chuong_and_muc(parsed_doc):
    doc = parsed_doc(ND_126)
    dieu1 = next(x for x in doc.articles if x.dieu_so == "1")
    assert dieu1.chuong == "Chương I. PHẠM VI ĐIỀU CHỈNH, ÁP DỤNG TẬP QUÁN VỀ HÔN NHÂN VÀ GIA ĐÌNH"
    dieu27 = next(x for x in doc.articles if x.dieu_so == "27")
    assert dieu27.muc == (
        "Mục 2. CẤP GIẤY XÁC NHẬN TÌNH TRẠNG HÔN NHÂN CHO CÔNG DÂN VIỆT NAM CƯ TRÚ TRONG NƯỚC "
        "ĐỂ ĐĂNG KÝ KẾT HÔN VỚI NGƯỜI NƯỚC NGOÀI TẠI CƠ QUAN CÓ THẨM QUYỀN CỦA NƯỚC NGOÀI Ở NƯỚC NGOÀI"
    )


def test_luat52_trailer_and_preamble(parsed_doc):
    doc = parsed_doc(LUAT_52)
    assert not any("CHỦ TỊCH QUỐC HỘI" in l or "Nơi nhận" in l for a in doc.articles for l in a.body_lines)
    assert any("Căn cứ Hiến pháp" in l for l in doc.preamble)


# ---------- Synthetic HTML ----------

def test_dieu_8a_keeps_both_articles():
    # Start from Điều 1: the parser (deliberately) warns "Số Điều nhảy" if the first Điều is not 1.
    doc = parse_provisions(_html(
        ("prov-article", "Điều 1. Z"), ("prov-clause", "1. w"),
        ("prov-article", "Điều 2. A"), ("prov-clause", "1. x"),
        ("prov-article", "Điều 2a. B"), ("prov-clause", "1. y"),
        ("prov-article", "Điều 3. C"), ("prov-clause", "1. z"),
    ))
    assert [a.dieu_so for a in doc.articles] == ["1", "2", "2a", "3"]
    assert doc.warnings == []


def test_bai_bo_flags():
    doc = parse_provisions(_html(
        ("prov-article", "Điều 1. A"), ("prov-clause", "1. x"),
        ("prov-article", "Điều 2. (được bãi bỏ)"),
        ("prov-article", "Điều 3. Hiệu lực"),
        (None, "(Đã bị bãi bỏ)"),
        ("prov-article", "Điều 4. Bãi bỏ văn bản"), ("prov-clause", "1. z"),
        (None, "Bãi bỏ Nghị định số X."),
    ))
    assert [a.bi_bai_bo_trong_van_ban for a in doc.articles] == [False, True, True, False]


def test_table_inside_clause():
    table = "<table><tr><td>Loại</td><td>Mức</td></tr><tr><td>A</td><td>100.000 đồng</td></tr></table>"
    doc = parse_provisions(_html(
        ("prov-article", "Điều 1. Phí"), ("prov-clause", "1. Mức phí như sau:"),
        ("TABLE", table),
        ("prov-article", "Điều 2. Khác"), ("prov-clause", "1. x"),
    ))
    a1, a2 = doc.articles
    assert a1.co_bang is True
    assert a1.clauses[0].lines[1] == "Loại | Mức\nA | 100.000 đồng"
    assert a2.co_bang is False


def test_preamble_and_trailer_outside_articles():
    table = "<table><tr><td>CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM</td></tr></table>"
    doc = parse_provisions(_html(
        ("TABLE", table), (None, "LUẬT X"),
        ("prov-article", "Điều 1. A"), ("prov-clause", "1. x"),
        (None, "CHỦ TỊCH QUỐC HỘI"), (None, "Nơi nhận:"),
    ))
    assert len(doc.articles) == 1
    assert any("CỘNG HÒA" in l for l in doc.preamble)
    assert "LUẬT X" in doc.preamble
    assert doc.trailer == ["CHỦ TỊCH QUỐC HỘI", "Nơi nhận:"]


def test_unnumbered_content_goes_to_intro():
    doc = parse_provisions(_html(
        ("prov-article", "Điều 1. A"), (None, "Mở đầu:"),
        ("prov-clause", "1. x"), ("prov-content", "tiếp theo"),
    ))
    a = doc.articles[0]
    assert a.intro == ["Mở đầu:"]
    assert a.clauses[0].lines == ["1. x", "tiếp theo"]
    assert doc.warnings == []


def test_misassigned_class_is_detected():
    doc = parse_provisions(_html(
        ("prov-article", "Điều 1. A"), ("prov-clause", "1. x"),
        ("prov-content", "2. z"),
        ("prov-content", "4. w"),
        ("prov-content", "a) k"), ("prov-content", "b) l"), ("prov-content", "d) m"),
        ("prov-clause", "Điều 2. B"),
    ))
    assert any("được nhận là Điều" in w for w in doc.warnings)
    assert any("được nhận là Khoản" in w for w in doc.warnings)
    assert any("được nhận là Điểm" in w for w in doc.warnings)
    assert [a.dieu_so for a in doc.articles] == ["1", "2"]
    a1 = doc.articles[0]
    assert [c.so for c in a1.clauses] == ["1", "2"]
    assert [it.so for it in a1.clauses[1].items] == ["a", "b"]
    assert "4. w" in a1.clauses[1].lines
    assert "d) m" in a1.clauses[1].lines


def test_quoted_amendment_is_not_structure():
    doc = parse_provisions(_html(
        ("prov-article", "Điều 4. Sửa đổi"),
        ("prov-clause", "1. Sửa đổi Điều 5 như sau:"),
        ("prov-content", "“Điều 5. Nguyên tắc"),
        ("prov-content", "1. aaa"),
        ("prov-content", "2. bbb”."),
        ("prov-clause", "2. Bổ sung Điều 6"),
    ))
    assert [a.dieu_so for a in doc.articles] == ["4"]
    assert [c.so for c in doc.articles[0].clauses] == ["1", "2"]
    assert len(doc.articles[0].clauses[0].lines) == 4


def test_chapter_with_br_is_joined():
    doc = parse_provisions(_html(
        ("prov-chapter", "Chương I<br>PHẠM VI"), ("prov-chapter", "VỀ HÔN NHÂN"),
        ("prov-article", "Điều 1. A"), ("prov-clause", "1. x"),
    ))
    assert doc.articles[0].chuong == "Chương I. PHẠM VI VỀ HÔN NHÂN"


def test_nfd_and_nbsp_are_normalized():
    raw = unicodedata.normalize("NFD", "Điều 1.") + "&nbsp;Phạm vi"
    doc = parse_provisions(_html(("prov-article", raw), ("prov-clause", "1. x")))
    assert doc.articles[0].heading == "Điều 1. Phạm vi"
    assert unicodedata.is_normalized("NFC", doc.articles[0].heading)


def test_item_without_clause_goes_to_intro():
    doc = parse_provisions(_html(
        ("prov-article", "Điều 1. A"), ("prov-item", "a) lạc"), ("prov-clause", "1. x"),
    ))
    assert doc.articles[0].intro == ["a) lạc"]


def test_article_in_wrong_div_warns():
    doc = parse_provisions(
        '<div class="prov-article">Điều 1. A</div>'
        '<p class="prov-clause">1. x</p>'
    )
    assert any("phần tử prov-*" in w for w in doc.warnings)
