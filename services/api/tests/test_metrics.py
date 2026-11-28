"""Checks the evaluation metrics: rank, Recall@k, MRR and the Wilson interval."""
import pytest

from app.evaluation.metrics import first_hit_rank, summarize, wilson_interval


def test_first_hit_rank_tra_ve_vi_tri_dau_tien():
    assert first_hit_rank(["a", "b", "c"], {"c", "b"}) == 2


def test_first_hit_rank_khong_trung_thi_none():
    assert first_hit_rank(["a", "b"], {"z"}) is None


def test_summarize_recall_va_mrr():
    s = summarize([1, 3, None, 6])
    assert s["n"] == 4
    assert s["recall@5"] == pytest.approx(0.5)
    assert s["recall@10"] == pytest.approx(0.75)
    assert s["mrr@10"] == pytest.approx(0.375)


def test_wilson_interval_17_tren_20():
    lo, hi = wilson_interval(17, 20)
    assert lo == pytest.approx(0.640, abs=1e-3)
    assert hi == pytest.approx(0.948, abs=1e-3)


def test_wilson_interval_n_bang_0():
    assert wilson_interval(0, 0) == (0.0, 0.0)
