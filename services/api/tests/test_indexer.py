"""Checks the index sync logic (pure functions, no Postgres/Qdrant needed)."""
from app.retrieval.indexer import build_embed_text, plan_sync, rows_to_index

MODEL_TAG = "m@1"


def _dong(chunk_id: str, noi_dung: str = "Nội dung", tinh_trang: str = "con_hieu_luc") -> dict:
    """A fake row with the exact columns of INDEX_ROWS_SQL."""
    return {
        "chunk_id": chunk_id, "noi_dung": noi_dung, "trich_dan": "Điều 1 Luật A",
        "khoan_so": None, "vi_tri": 0, "dieu_khoan_id": f"d-{chunk_id}", "dieu_so": "1",
        "tinh_trang": tinh_trang, "chuong": "Chương I", "muc": None,
        "van_ban_id": 7, "vbpl_id": "vb-7", "so_hieu": "52/2014/QH13", "ten_ngan": "Luật HN&GĐ 2014",
        "loai": "luat", "linh_vuc": ["hon_nhan_gia_dinh"], "trong_pham_vi": True,
        "tinh_trang_van_ban": "con_hieu_luc", "ngay_hieu_luc": None,
    }


def _ba_dong() -> list:
    return rows_to_index([_dong("a"), _dong("b"), _dong("c")], "ngu_canh", MODEL_TAG)


def _payload_cua(rows) -> dict:
    return {r.chunk_id: r.payload for r in rows}


def test_chua_co_point_thi_embed_het():
    plan = plan_sync(_ba_dong(), {})
    assert len(plan.to_embed) == 3


def test_payload_khop_thi_giu_nguyen():
    rows = _ba_dong()
    plan = plan_sync(rows, _payload_cua(rows))
    assert plan.unchanged == 3
    assert plan.to_embed == [] and plan.to_update_payload == [] and plan.to_delete == []


def test_doi_tinh_trang_chi_cap_nhat_payload():
    rows = _ba_dong()
    existing = _payload_cua(rows)
    rows_moi = rows_to_index([_dong("a", tinh_trang="da_sua_doi"), _dong("b"), _dong("c")], "ngu_canh", MODEL_TAG)
    plan = plan_sync(rows_moi, existing)
    assert [r.chunk_id for r in plan.to_update_payload] == ["a"]
    assert plan.to_embed == []


def test_doi_noi_dung_thi_embed_lai():
    rows = _ba_dong()
    existing = _payload_cua(rows)
    rows_moi = rows_to_index([_dong("a", noi_dung="Nội dung mới"), _dong("b"), _dong("c")], "ngu_canh", MODEL_TAG)
    plan = plan_sync(rows_moi, existing)
    assert [r.chunk_id for r in plan.to_embed] == ["a"]


def test_doi_model_tag_thi_embed_het():
    rows = _ba_dong()
    rows_model_khac = rows_to_index([_dong("a"), _dong("b"), _dong("c")], "ngu_canh", "m@2")
    plan = plan_sync(rows_model_khac, _payload_cua(rows))
    assert len(plan.to_embed) == 3


def test_point_la_bi_xoa():
    rows = _ba_dong()
    existing = _payload_cua(rows)
    existing["id-la"] = {"chunk_id": "id-la"}
    plan = plan_sync(rows, existing)
    assert plan.to_delete == ["id-la"]


def test_ngu_canh_bo_phan_rong():
    dong = _dong("a")
    dong["muc"] = None
    text = build_embed_text(dong, "ngu_canh")
    assert "\n\n" not in text
    assert text.split("\n")[0] == "Luật HN&GĐ 2014"
    assert text.split("\n")[1] == "Chương I"
