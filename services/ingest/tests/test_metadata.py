"""Test metadata normalization on three real fixtures and on the conversion tables."""
from datetime import date

from ingest.metadata import doc_meta_from_page, normalize_doc_type, normalize_status
from ingest.rsc import parse_vbpl_page


def test_luat52_metadata(page_html):
    meta = doc_meta_from_page(parse_vbpl_page(page_html(36870)))
    assert meta.loai == "luat"
    assert meta.ngay_hieu_luc == date(2015, 1, 1)
    assert meta.tinh_trang == "con_hieu_luc"


def test_nd126_partially_in_force(page_html):
    meta = doc_meta_from_page(parse_vbpl_page(page_html(47412)))
    assert meta.tinh_trang == "het_hieu_luc_mot_phan"


def test_ttlt01_type(page_html):
    meta = doc_meta_from_page(parse_vbpl_page(page_html(97615)))
    assert meta.loai == "ttlt"


def test_normalize_status_code_hhl1p_wins():
    assert normalize_status("HHL1P3", None) == "het_hieu_luc_mot_phan"


def test_normalize_status_by_name():
    assert normalize_status(None, "Hết hiệu lực toàn bộ") == "het_hieu_luc"


def test_normalize_status_unknown_when_both_missing():
    assert normalize_status(None, None) == "chua_xac_dinh"


def test_normalize_doc_type_known_and_fallback():
    assert normalize_doc_type("Nghị định") == "nghi_dinh"
    assert normalize_doc_type(None) is None
