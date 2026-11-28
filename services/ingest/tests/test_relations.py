"""Test relation normalization with the confirmed examples [XN]. No network."""
from ingest.relations import Edge, collapse, normalize_edge


def test_thay_the_chieu_doc() -> None:
    assert normalize_edge("36870", "6117", "Thay thế") == Edge("36870", "6117", "thay_the", "Thay thế")


def test_huong_dan_chieu_other() -> None:
    # 36870 -> 47412 with the label "Văn bản HD, QĐ chi tiết": 47412 is the guiding document
    assert normalize_edge("36870", "47412", "Văn bản HD, QĐ chi tiết") == Edge(
        "47412", "36870", "huong_dan", "Văn bản HD, QĐ chi tiết")


def test_huong_dan_chieu_doc() -> None:
    assert normalize_edge("47412", "36870", "Quy định chi tiết, hướng dẫn thi hành") == Edge(
        "47412", "36870", "huong_dan", "Quy định chi tiết, hướng dẫn thi hành")


def test_het_hieu_luc_mot_phan_chieu_other() -> None:
    # 47412 -> 92897 with the label "Văn bản quy định hết hiệu lực 1 phần": 92897 is the effect-making document
    assert normalize_edge("47412", "92897", "Văn bản quy định hết hiệu lực 1 phần") == Edge(
        "92897", "47412", "het_hieu_luc_mot_phan", "Văn bản quy định hết hiệu lực 1 phần")


def test_gop_hai_chieu_cua_mot_cap() -> None:
    edges = [
        normalize_edge("36870", "47412", "Văn bản HD, QĐ chi tiết"),
        normalize_edge("47412", "36870", "Quy định chi tiết, hướng dẫn thi hành"),
    ]
    assert collapse(edges) == {
        ("47412", "36870", "huong_dan"): ["Quy định chi tiết, hướng dẫn thi hành", "Văn bản HD, QĐ chi tiết"],
    }


def test_nhan_la_thanh_khac() -> None:
    assert normalize_edge("A", "B", "Nhãn không tồn tại") == Edge("A", "B", "khac", "Nhãn không tồn tại")
