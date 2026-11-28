"""Test label mapping (eval_map). Input strings are SYNTHETIC: this checks syntax only, not legal content."""
import json
from pathlib import Path

import pytest

from ingest.eval_map import (
    OLD_LAW_RE,
    ArticleIndex,
    ArticleRef,
    extract_citations,
    map_question,
    so_hieu_key,
    text_similarity,
)
from ingest.eval_sources import RawQuestion, SourceLabel, iter_jsonl


def _idx() -> ArticleIndex:
    """Fake index: 3 Điều with 3 different statuses, and another document to test out-of-scope labels."""
    arts = {
        ("52/2014/QH13", "8"): ArticleRef("id-8", "con_hieu_luc", "Điều 8. Tiêu đề A\nNội dung A tổng hợp", ""),
        ("52/2014/QH13", "81"): ArticleRef("id-81", "het_hieu_luc", "Điều 81. Tiêu đề B\nNội dung B tổng hợp", ""),
        ("52/2014/QH13", "5"): ArticleRef("id-5", "chua_xac_dinh", "Điều 5. Tiêu đề C\nNội dung C tổng hợp", ""),
    }
    keys = {so_hieu_key("52/2014/QH13"): "52/2014/QH13", so_hieu_key("34/2017/TT-BYT"): "34/2017/TT-BYT"}
    return ArticleIndex(linh_vuc="hon_nhan_gia_dinh", articles=arts, key_to_so_hieu=keys)


def _zalo(labels: list[SourceLabel], article_text: dict[str, str] | None = None) -> RawQuestion:
    return RawQuestion(source="zalo", qid="1", cid="zalo:1", split="test", text="Câu hỏi tổng hợp?",
                       labels=labels, extra={"article_text": article_text or {}})


# ---------------------------------------------------------------- normalizing document numbers and similarity

def test_so_hieu_key_bo_hoa_thuong_va_dau():
    assert so_hieu_key("126/2014/nđ-cp") == so_hieu_key("126/2014/NĐ-CP")


def test_text_similarity_bo_khoang_trang_va_khac_hau_het():
    assert text_similarity("a b c", "abc") == 1.0
    assert text_similarity("aaaaaaaaaa", "zzzzzzzzzz") < 0.6


# ---------------------------------------------------------------- citations

def test_khoan_va_dieu_truoc_ten_luat():
    cites = extract_citations("Theo quy định tại khoản 1 Điều 56 Luật Hôn nhân và gia đình năm 2014 thì")
    assert [(c.so_hieu, c.dieu, c.khoan, c.vi_tri) for c in cites] == [("52/2014/QH13", "56", "1", "truoc")]


def test_nhieu_dieu_liet_ke():
    cites = extract_citations("Căn cứ Điều 33, 43 và 59 Luật Hôn nhân và gia đình 2014,")
    assert [c.dieu for c in cites] == ["33", "43", "59"]


def test_van_ban_khac_cat_chuoi_dieu():
    cites = extract_citations("Điều 3 Bộ luật Dân sự 2015 và Điều 5 Luật Hôn nhân và gia đình năm 2014")
    assert [(c.so_hieu, c.dieu) for c in cites] == [("52/2014/QH13", "5")]


def test_dieu_dung_sau_ten_luat_vi_tri_sau():
    cites = extract_citations("Luật Hôn nhân và gia đình năm 2014 quy định tại Điều 81 như sau")
    assert [(c.so_hieu, c.dieu, c.vi_tri) for c in cites] == [("52/2014/QH13", "81", "sau")]


def test_nghi_dinh_so_hieu_truoc_dieu():
    # Checks item B4.4 of the plan exactly. This test is expected to be RED with the current logic (see the report)
    cites = extract_citations("Điều 5 Nghị định số 126/2014/NĐ-CP")
    assert [(c.so_hieu, c.dieu) for c in cites] == [("126/2014/NĐ-CP", "5")]


def test_luat_2000_khong_ra_can_cu_va_bi_gan_co():
    text = "Điều 9 Luật Hôn nhân và gia đình năm 2000"
    assert extract_citations(text) == []
    assert OLD_LAW_RE.search(text)


def test_cum_theo_quy_dinh_cua_phap_luat_khong_cat_chuoi():
    cites = extract_citations("Điều 5 Luật Hôn nhân và gia đình 2014 theo quy định của pháp luật")
    assert [c.dieu for c in cites] == ["5"]


# ---------------------------------------------------------------- label mapping

def test_nhan_duy_nhat_het_hieu_luc_thi_loai():
    cand = map_question(_zalo([SourceLabel("52/2014/qh13", "81")]), _idx(), pbgdpl_no_year=False)
    assert cand.trang_thai == "loai"
    assert any(x.startswith("het_hieu_luc") for x in cand.ly_do_bo)


def test_nhan_chua_xac_dinh_thi_can_kiem_co_co_cho_xac_dinh():
    cand = map_question(_zalo([SourceLabel("52/2014/qh13", "5")]), _idx(), pbgdpl_no_year=False)
    assert cand.trang_thai == "can_kiem"
    assert "chua_xac_dinh" in cand.co


def test_nhan_ngoai_pham_vi_kem_nhan_trong_pham_vi_thi_gan_co():
    labels = [SourceLabel("99/2000/nd-cp", "1"), SourceLabel("52/2014/qh13", "8")]
    cand = map_question(_zalo(labels), _idx(), pbgdpl_no_year=False)
    assert "mot_phan_ngoai_pham_vi" in cand.co
    assert cand.trang_thai == "can_kiem"
    assert cand.n_nhan_pvi == 1


def test_khong_co_nhan_trong_pham_vi_thi_loai():
    cand = map_question(_zalo([SourceLabel("99/2000/nd-cp", "1")]), _idx(), pbgdpl_no_year=False)
    assert cand.trang_thai == "loai"
    assert cand.n_nhan_pvi == 0


def test_sai_khac_nho_thi_khong_loai_va_co_do_khop():
    # Long content so that a small edit only drops the match below 0.90 but keeps it above 0.60
    body = "Nội dung tổng hợp để kiểm thử ánh xạ nhãn. " * 20
    idx = ArticleIndex("hon_nhan_gia_dinh",
                       {("52/2014/QH13", "8"): ArticleRef("id-8", "con_hieu_luc", "Điều 8. T\n" + body, "")},
                       {so_hieu_key("52/2014/QH13"): "52/2014/QH13"})
    text = {"52/2014/qh13+8": "Điều 8. T\n" + body.replace("kiểm thử", "kiểm tra", 1) + "thêm"}
    cand = map_question(_zalo([SourceLabel("52/2014/qh13", "8")], text), idx, pbgdpl_no_year=False)
    assert cand.trang_thai != "loai"
    assert cand.can_cu[0]["do_khop"] is not None


def test_khac_phien_ban_don_nhan_thi_loai():
    text = {"52/2014/qh13+8": "Hoàn toàn khác về nội dung và từ ngữ, không liên quan gì đến Điều này cả"}
    cand = map_question(_zalo([SourceLabel("52/2014/qh13", "8")], text), _idx(), pbgdpl_no_year=False)
    assert cand.trang_thai == "loai"
    assert "khac_phien_ban" in cand.co


def test_iter_jsonl_chan_mojibake(tmp_path: Path):
    path = tmp_path / "bad.jsonl"
    path.write_text(json.dumps({"text": "Ä‘iá»u"}, ensure_ascii=False) + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="bad.jsonl"):
        list(iter_jsonl(path))


def test_mojibake_re_khong_bat_nham_chu_viet_hoa():
    # Fixed 27/11/2026: the old "Ã." wrongly matched "XÃ HỘI", "ĐÃ".
    from ingest.eval_map import MOJIBAKE_RE
    for ok in ["CỘNG HÒA XÃ HỘI CHỦ NGHĨA VIỆT NAM", "ĐÃ XÂY DỰNG", "XÃ)", "ĐÃN", "Nghị định số 126/2014/NĐ-CP"]:
        assert not MOJIBAKE_RE.search(ok), ok
    for bad in ["Ä‘iá»u", "Luáº­t", "kÃ¡ch", "nÄ\x90", "hÃ´n"]:
        assert MOJIBAKE_RE.search(bad), bad
    # Real mojibake: encoded as UTF-8, then decoded as cp1252
    assert MOJIBAKE_RE.search("Điều kiện kết hôn".encode("utf-8").decode("cp1252", errors="replace"))


# ---------------------------------------------------------------- task 2: missing "và" and context-based inference

def _pbgdpl(answer: str) -> RawQuestion:
    return RawQuestion(source="pbgdpl", qid="9", cid="pbgdpl:9", split=None, text="Câu hỏi tổng hợp?", labels=[],
                       extra={"answer_text": answer, "article_text": {}, "date_sent": "2020-01-01"})


def test_mau_thieu_va_coi_nhu_co_nam():
    for text in ["Điều 81 Luật Hôn nhân gia đình năm 2014", "Điều 81 Luật Hôn nhân gia đình 2014"]:
        assert [(c.so_hieu, c.dieu, c.vi_tri) for c in extract_citations(text)] == [("52/2014/QH13", "81", "truoc")]


def test_suy_luan_dieu_truoc_luat_nay_khi_co_ngu_canh_2014():
    text = "Luật Hôn nhân và gia đình năm 2014 quy định như sau. Theo khoản 1 Điều 14 Luật này thì"
    cites = extract_citations(text)
    assert [(c.so_hieu, c.dieu, c.khoan, c.vi_tri) for c in cites] == [("52/2014/QH13", "14", "1", "suy_luan")]


def test_dieu_trong_ngoac_suy_luan_khi_co_ngu_canh_2014():
    text = "Luật Hôn nhân và gia đình năm 2014 có hiệu lực từ 2015. Quy định này được ghi tại (Điều 81)."
    cites = extract_citations(text)
    assert [(c.so_hieu, c.dieu, c.vi_tri) for c in cites] == [("52/2014/QH13", "81", "suy_luan")]


def test_hngd_khong_nam_suy_luan_khi_co_ngu_canh_2014():
    text = "Luật Hôn nhân và gia đình năm 2014 có hiệu lực. Điều 5 Luật Hôn nhân và gia đình quy định"
    cites = extract_citations(text)
    assert [(c.so_hieu, c.dieu, c.vi_tri) for c in cites] == [("52/2014/QH13", "5", "suy_luan")]


def test_khong_suy_luan_khi_co_luat_2000():
    text = ("Luật Hôn nhân và gia đình năm 2014 có hiệu lực. "
            "Theo Luật Hôn nhân và gia đình năm 2000 thì (Điều 9) và khoản 1 Điều 14 Luật này.")
    assert extract_citations(text) == []
    text_gon = "Luật Hôn nhân gia đình 2014 có hiệu lực. Theo Luật Hôn nhân gia đình 2000, Điều 14 Luật này"
    assert extract_citations(text_gon) == []


def test_khong_suy_luan_khi_dieu_theo_ten_luat_khac():
    text = "Luật Hôn nhân và gia đình năm 2014 có hiệu lực. Điều 14 Bộ luật Dân sự quy định (Điều 81)."
    assert extract_citations(text) == []


def test_khong_suy_luan_khi_khong_nhac_2014():
    assert [c.dieu for c in extract_citations("Theo khoản 1 Điều 14 Luật này thì")] == []


def test_map_question_gan_co_suy_luan_va_can_kiem():
    text = "Luật Hôn nhân và gia đình năm 2014 có hiệu lực. Quy định này được ghi tại (Điều 8)."
    cand = map_question(_pbgdpl(text), _idx(), pbgdpl_no_year=False)
    assert "suy_luan" in cand.co
    assert cand.trang_thai == "can_kiem"
    assert cand.can_cu[0]["vi_tri"] == "suy_luan"
