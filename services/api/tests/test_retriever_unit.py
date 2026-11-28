"""Unit tests for the retriever with a fake Qdrant, fake embedder and fake Postgres (no servers needed)."""
from types import SimpleNamespace

from qdrant_client import models

from app.retrieval.retriever import QdrantRetriever, RerankingRetriever
from app.retrieval.types import Chunk, Filters, HybridVector, SparseVec


class FakeQdrant:
    """Records the query_points arguments and returns fixed points (with payload if requested)."""

    def __init__(self, points: list[tuple[str, float]], dieu: dict[str, str] | None = None) -> None:
        self.points = points
        self.dieu = dieu or {}
        self.calls: list[dict] = []

    def query_points(self, collection_name, **kwargs):
        self.calls.append({"collection": collection_name, **kwargs})
        pts = []
        for i, s in self.points:
            payload = {"dieu_khoan_id": self.dieu[i]} if i in self.dieu else {}
            pts.append(SimpleNamespace(id=i, score=s, payload=payload))
        return SimpleNamespace(points=pts)


class FakeEmbedder:
    def __init__(self, sparse_indices: list[int]) -> None:
        self.sparse_indices = sparse_indices

    def embed(self, texts, *, max_length=2048):
        sp = SparseVec(indices=self.sparse_indices, values=[0.5] * len(self.sparse_indices))
        return [HybridVector(dense=[0.1] * 4, sparse=sp) for _ in texts]


class FakeConn:
    def __init__(self, rows: list[dict]) -> None:
        self.rows = rows

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def execute(self, sql, params=None):
        ids = set(params[0]) if params else set()
        return SimpleNamespace(fetchall=lambda: [r for r in self.rows if r["chunk_id"] in ids])


def _dong(chunk_id: str) -> dict:
    return {"chunk_id": chunk_id, "dieu_khoan_id": f"d-{chunk_id}", "van_ban_id": 7, "so_hieu": "52/2014/QH13",
            "dieu_so": "1", "khoan_so": None, "trich_dan": f"Điều 1 {chunk_id}", "tinh_trang": "con_hieu_luc",
            "noi_dung": "Nội dung", "ten_ngan": "Luật HN&GĐ 2014", "chuong": None, "muc": None}


def _retriever(qdrant, sparse_indices, mode="hybrid", rows=None):
    return QdrantRetriever(qdrant, "legal_chunks", FakeEmbedder(sparse_indices),
                           lambda: FakeConn(rows or []), mode=mode, prefetch_limit=50)


def test_hybrid_co_hai_prefetch_va_rrf():
    qd = FakeQdrant([("a", 0.9)])
    r = _retriever(qd, [3, 9], mode="hybrid", rows=[_dong("a")])
    r.search_ids(r.embed_query("q"), Filters(), 5)
    call = qd.calls[-1]
    usings = [p.using for p in call["prefetch"]]
    assert usings == ["dense", "sparse"]
    assert isinstance(call["query"], models.FusionQuery)
    assert call["query"].fusion == models.Fusion.RRF


def test_sparse_rong_chi_con_mot_prefetch():
    qd = FakeQdrant([("a", 0.9)])
    r = _retriever(qd, [], mode="hybrid", rows=[_dong("a")])
    r.search_ids(r.embed_query("q"), Filters(), 5)
    assert len(qd.calls[-1]["prefetch"]) == 1


def test_mode_sparse_voi_sparse_rong_tra_ve_rong():
    qd = FakeQdrant([("a", 0.9)])
    r = _retriever(qd, [], mode="sparse")
    assert r.search_ids(r.embed_query("q"), Filters(), 5) == []
    assert qd.calls == []


def test_reranking_sap_xep_theo_diem_va_cat_k():
    rows = [_dong("a"), _dong("b"), _dong("c")]
    qd = FakeQdrant([("a", 0.9), ("b", 0.8), ("c", 0.7)])
    base = _retriever(qd, [1], mode="hybrid", rows=rows)

    class FakeReranker:
        def rerank(self, query, docs):
            return [0.1, 0.9, 0.5]   # scores in document order: a, b, c

    rr = RerankingRetriever(base, FakeReranker(), candidates=10)
    out = rr.search_vector("q", base.embed_query("q"), Filters(), 2)
    assert [c.chunk_id for c in out] == ["b", "c"]
    assert out[0].score_rerank == 0.9 and out[0].score == 0.9
    assert out[0].score_retrieval == 0.8


def test_dedup_tat_thi_khong_lay_payload_va_limit_bang_k():
    qd = FakeQdrant([("a", 0.9), ("b", 0.8)], dieu={"a": "d1", "b": "d1"})
    r = _retriever(qd, [1], mode="dense")
    out = r.search_ids(r.embed_query("q"), Filters(), 2)
    assert out == [("a", 0.9), ("b", 0.8)]
    assert qd.calls[-1]["limit"] == 2
    assert qd.calls[-1]["with_payload"] is False


def test_dedup_bat_lay_du_chunk_va_gom_theo_dieu():
    qd = FakeQdrant([("a", 0.9), ("b", 0.8), ("c", 0.7)], dieu={"a": "d1", "b": "d1", "c": "d2"})
    r = _retriever(qd, [1], mode="dense")
    r.dedup_dieu = True
    out = r.search_ids(r.embed_query("q"), Filters(), 2)
    assert out == [("a", 0.9), ("c", 0.7)]
    assert qd.calls[-1]["limit"] == 8            # min(100, 2 × 4)
    assert qd.calls[-1]["with_payload"] == ["dieu_khoan_id"]


def test_dedup_bat_voi_hybrid_van_co_rrf():
    qd = FakeQdrant([("a", 0.9), ("b", 0.8)], dieu={"a": "d1", "b": "d2"})
    r = _retriever(qd, [3, 9], mode="hybrid")
    r.dedup_dieu = True
    out = r.search_ids(r.embed_query("q"), Filters(), 5)
    assert [i for i, _ in out] == ["a", "b"]
    assert isinstance(qd.calls[-1]["query"], models.FusionQuery)


def test_rerank_nhan_n_dieu_khac_nhau():
    rows = [_dong("a"), _dong("b"), _dong("c")]
    qd = FakeQdrant([("a", 0.9), ("b", 0.85), ("c", 0.8)], dieu={"a": "d1", "b": "d1", "c": "d2"})
    base = _retriever(qd, [1], mode="hybrid", rows=rows)
    base.dedup_dieu = True
    seen: list[list[str]] = []

    class FakeReranker:
        def rerank(self, query, docs):
            seen.append(docs)
            return [0.2, 0.9][: len(docs)]

    rr = RerankingRetriever(base, FakeReranker(), candidates=2)
    out = rr.search_vector("q", base.embed_query("q"), Filters(), 1)
    assert len(seen[0]) == 2                       # two candidates, one chunk per Điều (Article)
    assert [c.chunk_id for c in out] == ["c"]


def test_hydrate_bo_id_khong_co_trong_db():
    qd = FakeQdrant([])
    r = _retriever(qd, [1], mode="hybrid", rows=[_dong("a")])
    chunks = r.hydrate([("a", 0.5), ("khong-co", 0.4)])
    assert [c.chunk_id for c in chunks] == ["a"]
    assert isinstance(chunks[0], Chunk)
