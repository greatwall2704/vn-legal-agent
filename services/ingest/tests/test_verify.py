"""Test check_article (verbatim comparison and the next Điều heading) on a fake raw segment."""
from ingest.textnorm import compact
from ingest.verify import check_article

RAW = compact("Chương I QUY ĐỊNH CHUNG Điều 1. Phạm vi Luật này quy định... Điều 2. Đối tượng 1. Cơ quan; 2. Cá nhân. "
              "Chương II KẾT HÔN Điều 3. Điều kiện Nội dung")


def test_dieu_1_khop_voi_tieu_de_dieu_2_ke_tiep():
    ok, _ = check_article(RAW, "Điều 1. Phạm vi Luật này quy định...", "Điều 2. Đối tượng")
    assert ok is True


def test_dieu_2_du_2_khoan_vuot_qua_tieu_de_chuong():
    ok, _ = check_article(RAW, "Điều 2. Đối tượng 1. Cơ quan; 2. Cá nhân.", "Điều 3. Điều kiện")
    assert ok is True


def test_dieu_2_thieu_khoan_2_bi_phat_hien():
    # Keep only clause 1: this segment is still a continuous verbatim part of raw, but "2. Cá nhân." after it is not loaded yet
    ok, chi_tiet = check_article(RAW, "Điều 2. Đối tượng 1. Cơ quan;", "Điều 3. Điều kiện")
    assert ok is False
    assert "thiếu" in chi_tiet


def test_chu_bi_sua_bi_phat_hien():
    ok, _ = check_article(RAW, "Điều 1. Phạm vi Luật này quy định gì", "Điều 2. Đối tượng")
    assert ok is False
