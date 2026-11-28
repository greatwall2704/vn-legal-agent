"""Checks Qdrant filter conditions (no Qdrant server needed)."""
from qdrant_client import models

from app.retrieval.qdrant_store import build_filter
from app.retrieval.types import Filters


def test_mac_dinh_co_hai_dieu_kien():
    flt = build_filter(Filters())
    assert flt is not None
    assert len(flt.must) == 2
    pham_vi, tinh_trang = flt.must
    assert pham_vi.key == "trong_pham_vi"
    assert pham_vi.match == models.MatchValue(value=True)
    assert tinh_trang.key == "tinh_trang"
    assert tinh_trang.match.any == ["con_hieu_luc", "da_sua_doi"]


def test_khong_loc_tra_ve_none():
    assert build_filter(Filters(tinh_trang=(), chi_trong_pham_vi=False)) is None


def test_co_linh_vuc_them_dieu_kien():
    flt = build_filter(Filters(linh_vuc=("hon_nhan_gia_dinh",)))
    assert flt is not None
    keys = [c.key for c in flt.must]
    assert "linh_vuc" in keys
    linh_vuc = next(c for c in flt.must if c.key == "linh_vuc")
    assert linh_vuc.match.any == ["hon_nhan_gia_dinh"]
