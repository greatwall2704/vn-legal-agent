"""Checks the rerank cache: the second call does not invoke the real reranker, and the cache is read back from file."""
from app.evaluation.rerank_cache import CachedReranker


class DemReranker:
    def __init__(self) -> None:
        self.so_lan_goi = 0
        self.so_doc = 0

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        self.so_lan_goi += 1
        self.so_doc += len(docs)
        return [float(len(d)) for d in docs]


def test_lan_thu_hai_khong_goi_inner(tmp_path):
    inner = DemReranker()
    cache = CachedReranker(inner, tmp_path / "c.jsonl")
    a = cache.rerank("q", ["x", "yy"])
    b = cache.rerank("q", ["x", "yy"])
    assert a == b == [1.0, 2.0]
    assert inner.so_lan_goi == 1
    assert inner.so_doc == 2


def test_chi_goi_inner_cho_cap_chua_co(tmp_path):
    inner = DemReranker()
    cache = CachedReranker(inner, tmp_path / "c.jsonl")
    cache.rerank("q", ["x"])
    scores = cache.rerank("q", ["x", "zzz"])
    assert scores == [1.0, 3.0]
    assert inner.so_doc == 2   # 1 first call + only "zzz" on the later call


def test_cache_doc_lai_tu_file(tmp_path):
    path = tmp_path / "c.jsonl"
    CachedReranker(DemReranker(), path).rerank("q", ["abc"])
    inner = DemReranker()
    assert CachedReranker(inner, path).rerank("q", ["abc"]) == [3.0]
    assert inner.so_lan_goi == 0
