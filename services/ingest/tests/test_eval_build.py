"""Test merging, sampling, review-file merging and the blocking gate of the builder (eval_build). Synthetic data."""
from ingest.eval_build import build_eval, choose_sample, dedupe, merge_review, tap_of, to_review_row
from ingest.eval_map import ArticleIndex, ArticleRef, Candidate, so_hieu_key


def _idx() -> ArticleIndex:
    arts = {("52/2014/QH13", "8"): ArticleRef("id-8", "con_hieu_luc", "Điều 8. T\nN", "")}
    return ArticleIndex("hon_nhan_gia_dinh", arts, {so_hieu_key("52/2014/QH13"): "52/2014/QH13"})


def _cand(i: int, trang_thai: str = "tu_dong_nhan", source: str = "zalo") -> Candidate:
    return Candidate(
        cid=f"{source}:{i:04d}", source=source, ids=[str(i)], dataset="d", revision="r", license="MIT",
        url=None, split="test", cau_hoi=f"Câu hỏi số {i} khác nhau", loai="tra_cuu", do_kho="trung_binh",
        trang_thai=trang_thai, can_cu=[{"so_hieu": "52/2014/QH13", "dieu": "8", "khoan": None,
                                        "tinh_trang": "con_hieu_luc", "do_khop": None}],
    )


def _row(cid: str, trang_thai: str = "can_kiem", quyet_dinh: str | None = None,
         can_cu: list[dict] | None = None, mau: bool = True) -> dict:
    c = _cand(int(cid.split(":")[1]), trang_thai)
    c.cid = cid
    c.mau_kiem = mau
    c.quyet_dinh = quyet_dinh
    if can_cu is not None:
        c.can_cu = can_cu
    return to_review_row(c)


def test_choose_sample_tat_dinh_theo_seed():
    cands_a = [_cand(i) for i in range(40)]
    cands_b = [_cand(i) for i in range(40)]
    pick_a = sorted(c.cid for c in choose_sample(cands_a, seed=7) if c.mau_kiem)
    pick_b = sorted(c.cid for c in choose_sample(cands_b, seed=7) if c.mau_kiem)
    assert pick_a == pick_b
    assert len(pick_a) == 15   # 20% of 40 = 8, at least 15


def test_choose_sample_nguon_it_hon_min_thi_lay_het():
    cands = [_cand(i) for i in range(10)]
    choose_sample(cands, frac=0.2, min_n=15)
    assert all(c.mau_kiem and c.trang_thai == "can_kiem" for c in cands)


def test_dedupe_gop_can_cu_va_gan_co_gop_trung():
    a = _cand(1)
    b = _cand(2)
    b.cau_hoi = a.cau_hoi
    b.can_cu = [{"so_hieu": "52/2014/QH13", "dieu": "9", "khoan": None, "tinh_trang": "con_hieu_luc", "do_khop": None}]
    out = dedupe([a, b])
    assert len(out) == 1
    assert {e["dieu"] for e in out[0].can_cu} == {"8", "9"}
    assert "gop_trung" in out[0].co
    assert out[0].trang_thai == "can_kiem"


def test_merge_review_giu_sua_va_can_cu_da_sua():
    old = [_row("zalo:0001", quyet_dinh="sua", can_cu=[{"so_hieu": "52/2014/QH13", "dieu": "5", "khoan": None,
                                                        "tinh_trang": "chua_xac_dinh", "do_khop": None}])]
    new = [_row("zalo:0001", can_cu=[{"so_hieu": "52/2014/QH13", "dieu": "8", "khoan": None,
                                      "tinh_trang": "con_hieu_luc", "do_khop": None}])]
    merged = merge_review(old, new)
    assert merged[0]["quyet_dinh"] == "sua"
    assert [e["dieu"] for e in merged[0]["can_cu"]] == ["5"]


def test_merge_review_muc_mat_di_thanh_khong_con():
    old = [_row("zalo:0009", quyet_dinh="dung")]
    merged = merge_review(old, [_row("zalo:0001")])
    assert merged[-1]["cid"] == "zalo:0009"
    assert merged[-1]["trang_thai"] == "khong_con"


def test_build_eval_chan_muc_can_kiem_chua_quyet_dinh():
    review = [_row("zalo:0001", quyet_dinh=None)]
    _, _, problems = build_eval(review, [], _idx(), {"zalo"}, draft=False)
    assert len(problems) == 1


def test_build_eval_draft_khong_chan():
    review = [_row("zalo:0001", quyet_dinh=None)]
    committed, local, problems = build_eval(review, [], _idx(), {"zalo"}, draft=True)
    assert problems == []
    assert len(committed) == 1 and local == []


def test_build_eval_phan_luong_theo_nguon_commit():
    review = [_row("zalo:0001", trang_thai="tu_dong_nhan", quyet_dinh=None, mau=False),
              _row("pbgdpl:77", trang_thai="tu_dong_nhan", quyet_dinh=None, mau=False)]
    committed, local, _ = build_eval(review, [], _idx(), {"zalo"}, draft=False)
    assert [r["id"] for r in committed] == ["hngd-zalo-0001"]
    assert [r["id"] for r in local] == ["hngd-pbgdpl-77"]


def test_tap_tat_dinh():
    assert tap_of("hngd-zalo-0001") == tap_of("hngd-zalo-0001")
    assert tap_of("hngd-zalo-0001") in ("dev", "test")


def test_tu_soan_can_cu_khong_tra_duoc_vao_problems():
    tu_soan = [{"id": "hngd-ts-001", "loai": "tra_cuu", "cau_hoi": "Câu?", "dap_an": "",
                "can_cu": [{"so_hieu": "207/2025/NĐ-CP", "dieu": "3"}]}]
    _, _, problems = build_eval([], tu_soan, _idx(), {"tu_soan"}, draft=False)
    assert any("207/2025" in p for p in problems)

