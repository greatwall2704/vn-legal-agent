"""Test the pure functions build_rows and article_status (no DB needed)."""
from ingest.load import article_status, build_rows
from ingest.scope import ArticleEffect, ScopeDoc

# Test data, not a legal claim: a hypothetical effect used to test the priority logic of article_status.
EFFECT_GIA_DINH_DIEU_19 = ArticleEffect(
    van_ban_bi_tac_dong="47412",
    van_ban_tac_dong="92897",
    loai_quan_he="bai_bo",
    dieu=("19",),
    trang_thai_dieu="het_hieu_luc",
    ghi_chu="dữ liệu test, không phải khẳng định pháp lý",
)


def _sd(vbpl_id: str, da_xac_minh: bool = False) -> ScopeDoc:
    return ScopeDoc(vbpl_id=vbpl_id, so_hieu="test", vai_tro="test", da_xac_minh_dieu=da_xac_minh)


def test_nghi_dinh_126_hhl1p_chua_xac_minh_moi_dieu_chua_xac_dinh(parsed_doc):
    parsed = parsed_doc(47412)
    dieu_rows, chunk_rows = build_rows(1, "47412", parsed, "Nghị định 126/2014/NĐ-CP",
                                       "het_hieu_luc_mot_phan", _sd("47412"), {}, 512)
    assert len(dieu_rows) == 67
    assert all(r["tinh_trang"] == "chua_xac_dinh" for r in dieu_rows)
    ids = [c["id"] for c in chunk_rows]
    assert len(ids) == len(set(ids))


def test_hhl1p_da_xac_minh_dieu_19_het_hieu_luc_va_dieu_20_con_hieu_luc(parsed_doc):
    parsed = parsed_doc(47412)
    effects = {"19": EFFECT_GIA_DINH_DIEU_19}
    dieu_rows, _ = build_rows(1, "47412", parsed, "NĐ 126", "het_hieu_luc_mot_phan",
                              _sd("47412", da_xac_minh=True), effects, 512)
    theo_so = {r["dieu_so"]: r for r in dieu_rows}
    assert theo_so["19"]["tinh_trang"] == "het_hieu_luc"
    assert theo_so["19"]["tinh_trang_nguon"] == "thu_cong"
    assert theo_so["20"]["tinh_trang"] == "con_hieu_luc"
    assert theo_so["20"]["tinh_trang_nguon"] == "theo_van_ban"


def test_luat_52_con_hieu_luc_133_dong_toan_con_hieu_luc(parsed_doc):
    parsed = parsed_doc(36870)
    dieu_rows, _ = build_rows(1, "36870", parsed, "Luật HN&GĐ 2014", "con_hieu_luc", _sd("36870"), {}, 512)
    assert len(dieu_rows) == 133
    assert all(r["tinh_trang"] == "con_hieu_luc" for r in dieu_rows)


def test_build_rows_hai_lan_cho_ket_qua_giong_het(parsed_doc):
    parsed = parsed_doc(47412)
    args = (1, "47412", parsed, "NĐ 126", "het_hieu_luc_mot_phan", _sd("47412"), {}, 512)
    assert build_rows(*args) == build_rows(*args)


def test_article_status_uu_tien_tac_dong_thu_cong(parsed_doc):
    a = parsed_doc(47412).articles[0]
    st, src, note = article_status("con_hieu_luc", a, _sd("47412"),
                                   {a.dieu_so: EFFECT_GIA_DINH_DIEU_19})
    assert (st, src) == ("het_hieu_luc", "thu_cong")
    assert note is not None and "92897" in note
