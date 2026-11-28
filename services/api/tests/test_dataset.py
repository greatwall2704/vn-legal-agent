"""Checks reading the evaluation set: BOM, CRLF, duplicate ids, and types not used for evaluation."""
import json

import pytest

from app.evaluation.dataset import load_items


def _dong(**kw) -> str:
    base = {"id": "a1", "linh_vuc": "hon_nhan_gia_dinh", "loai": "tra_cuu", "cau_hoi": "Câu hỏi",
            "can_cu": [{"so_hieu": "52/2014/QH13", "dieu": "96"}], "do_kho": "de",
            "nguon": {"dataset": "tu_soan"}, "tap": "test"}
    base.update(kw)
    return json.dumps(base, ensure_ascii=False)


def test_file_co_bom_va_crlf_van_doc_duoc(tmp_path):
    p = tmp_path / "tap.jsonl"
    noi_dung = _dong(id="a1") + "\r\n" + _dong(id="a2") + "\r\n"
    p.write_bytes(b"\xef\xbb\xbf" + noi_dung.encode("utf-8"))
    res = load_items([p])
    assert [i.id for i in res.items] == ["a1", "a2"]
    assert res.items[0].can_cu == (("52/2014/QH13", "96"),)


def test_id_trung_thi_raise(tmp_path):
    p = tmp_path / "tap.jsonl"
    p.write_text(_dong(id="a1") + "\n" + _dong(id="a1") + "\n", encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate id"):
        load_items([p])


def test_cau_ngoai_pham_vi_bi_bo_qua(tmp_path):
    p = tmp_path / "tap.jsonl"
    p.write_text(_dong(id="a1") + "\n" + _dong(id="a2", loai="ngoai_pham_vi") + "\n", encoding="utf-8")
    res = load_items([p])
    assert [i.id for i in res.items] == ["a1"]
    assert res.bo_qua and res.bo_qua[0][0] == "a2"


def test_cau_khong_co_can_cu_bi_bo_qua(tmp_path):
    p = tmp_path / "tap.jsonl"
    p.write_text(_dong(id="a1", can_cu=[]) + "\n", encoding="utf-8")
    res = load_items([p])
    assert res.items == []
    assert res.bo_qua[0][0] == "a1"
