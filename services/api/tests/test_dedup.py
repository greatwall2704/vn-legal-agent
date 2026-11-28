"""Unit tests for the function that groups by Điều (Article) (pure function, no I/O)."""
from app.retrieval.dedup import gom_theo_dieu


def test_giu_thu_tu_diem_va_chunk_tot_nhat_moi_dieu():
    ung_vien = [("c1", "d1", 0.9), ("c2", "d2", 0.8), ("c3", "d1", 0.7), ("c4", "d3", 0.6), ("c5", "d2", 0.5)]
    assert gom_theo_dieu(ung_vien, 10) == [("c1", 0.9), ("c2", 0.8), ("c4", 0.6)]


def test_giu_max_khi_chunk_sau_co_diem_cao_hon():
    # The input order is not guaranteed to be sorted: it must keep the highest score of each Điều
    ung_vien = [("c1", "d1", 0.4), ("c2", "d2", 0.5), ("c3", "d1", 0.8)]
    assert gom_theo_dieu(ung_vien, 5) == [("c3", 0.8), ("c2", 0.5)]


def test_cat_con_so_can():
    ung_vien = [("c1", "d1", 0.9), ("c2", "d2", 0.8), ("c3", "d3", 0.7)]
    assert gom_theo_dieu(ung_vien, 2) == [("c1", 0.9), ("c2", 0.8)]


def test_so_can_bang_0_tra_rong():
    assert gom_theo_dieu([("c1", "d1", 0.9)], 0) == []


def test_hoa_diem_giu_chunk_dung_truoc():
    ung_vien = [("c1", "d1", 0.5), ("c2", "d1", 0.5), ("c3", "d2", 0.5)]
    assert gom_theo_dieu(ung_vien, 5) == [("c1", 0.5), ("c3", 0.5)]


def test_thieu_dieu_khoan_id_moi_chunk_la_mot_dieu_rieng():
    ung_vien = [("c1", None, 0.9), ("c2", None, 0.8), ("c3", "", 0.7), ("c4", "d1", 0.6), ("c5", "d1", 0.5)]
    assert gom_theo_dieu(ung_vien, 10) == [("c1", 0.9), ("c2", 0.8), ("c3", 0.7), ("c4", 0.6)]


def test_danh_sach_rong():
    assert gom_theo_dieu([], 5) == []
