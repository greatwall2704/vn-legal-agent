"""Search: dense, sparse, hybrid (RRF) and hybrid + rerank. Chunks are hydrated from Postgres (Q15)."""
from __future__ import annotations

from collections.abc import Callable
from typing import Literal

import psycopg
from qdrant_client import QdrantClient, models

from app.retrieval.db import HYDRATE_SQL
from app.retrieval.dedup import gom_theo_dieu
from app.retrieval.indexer import build_embed_text
from app.retrieval.qdrant_store import DENSE, SPARSE, build_filter, to_qdrant_sparse
from app.retrieval.types import Chunk, Embedder, Filters, HybridVector, Reranker

# Upper limit on the number of chunks fetched from Qdrant when merging by Article (task 1)
DEDUP_LIMIT_MAX = 100
DEDUP_OVER_FETCH = 4


class QdrantRetriever:
    def __init__(self, qclient: QdrantClient, collection: str, embedder: Embedder,
                 connect: Callable[[], psycopg.Connection], mode: Literal["dense", "sparse", "hybrid"] = "hybrid",
                 prefetch_limit: int = 50, query_max_length: int = 512, text_mode: str = "ngu_canh",
                 dedup_dieu: bool = False) -> None:
        self.q, self.collection, self.embedder, self.connect = qclient, collection, embedder, connect
        self.mode, self.prefetch_limit, self.query_max_length, self.text_mode = mode, prefetch_limit, query_max_length, text_mode
        self.dedup_dieu = dedup_dieu

    def embed_query(self, query: str) -> HybridVector:
        return self.embedder.embed([query], max_length=self.query_max_length)[0]

    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]:
        return self.search_vector(self.embed_query(query), filters, k)

    def search_ids(self, hv: HybridVector, filters: Filters, k: int) -> list[tuple[str, float]]:
        """Return at most k (chunk_id, score). When dedup_dieu is on, each Article appears only once."""
        if not self.dedup_dieu:
            return [(cid, s) for cid, _dk, s in self._query(hv, filters, k, with_payload=False)]
        lay = min(DEDUP_LIMIT_MAX, max(k, 1) * DEDUP_OVER_FETCH)
        ung_vien = self._query(hv, filters, lay, with_payload=True)
        return gom_theo_dieu(ung_vien, k)

    def _query(self, hv: HybridVector, filters: Filters, limit: int,
               with_payload: bool) -> list[tuple[str, str | None, float]]:
        """Call Qdrant. Return (chunk_id, dieu_khoan_id or None, score) in rank order."""
        flt = build_filter(filters)
        payload = ["dieu_khoan_id"] if with_payload else False
        if self.mode == "dense":
            resp = self.q.query_points(self.collection, query=hv.dense, using=DENSE, query_filter=flt,
                                       limit=limit, with_payload=payload)
        elif self.mode == "sparse":
            if not hv.sparse.indices:
                return []
            resp = self.q.query_points(self.collection, query=to_qdrant_sparse(hv.sparse), using=SPARSE,
                                       query_filter=flt, limit=limit, with_payload=payload)
        else:
            prefetch = [models.Prefetch(query=hv.dense, using=DENSE, filter=flt, limit=self.prefetch_limit)]
            if hv.sparse.indices:
                prefetch.append(models.Prefetch(query=to_qdrant_sparse(hv.sparse), using=SPARSE, filter=flt,
                                                limit=self.prefetch_limit))
            resp = self.q.query_points(self.collection, prefetch=prefetch,
                                       query=models.FusionQuery(fusion=models.Fusion.RRF),
                                       query_filter=flt, limit=limit, with_payload=payload)
        out: list[tuple[str, str | None, float]] = []
        for p in resp.points:
            dk = (getattr(p, "payload", None) or {}).get("dieu_khoan_id") if with_payload else None
            out.append((str(p.id), dk or None, float(p.score)))
        return out

    def hydrate(self, scored: list[tuple[str, float]]) -> list[Chunk]:
        if not scored:
            return []
        with self.connect() as conn:
            rows = {r["chunk_id"]: r for r in conn.execute(HYDRATE_SQL, ([i for i, _ in scored],)).fetchall()}
        out = []
        for cid, s in scored:                       # keep rank order; drop ids no longer in the DB (index out of sync)
            r = rows.get(cid)
            if r is None:
                continue
            out.append(Chunk(chunk_id=cid, dieu_khoan_id=r["dieu_khoan_id"], van_ban_id=r["van_ban_id"],
                             so_hieu=r["so_hieu"], dieu_so=r["dieu_so"], khoan_so=r["khoan_so"],
                             trich_dan=r["trich_dan"], tinh_trang=r["tinh_trang"], noi_dung=r["noi_dung"],
                             rerank_text=build_embed_text(r, self.text_mode), score=s, score_retrieval=s))
        return out

    def search_vector(self, hv: HybridVector, filters: Filters, k: int) -> list[Chunk]:
        return self.hydrate(self.search_ids(hv, filters, k))


class RerankingRetriever:
    def __init__(self, base: QdrantRetriever, reranker: Reranker, candidates: int = 10) -> None:
        self.base, self.reranker, self.candidates = base, reranker, candidates

    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]:
        return self.search_vector(query, self.base.embed_query(query), filters, k)

    def search_vector(self, query: str, hv: HybridVector, filters: Filters, k: int) -> list[Chunk]:
        cands = self.base.search_vector(hv, filters, max(k, self.candidates))
        if not cands:
            return []
        scores = self.reranker.rerank(query, [c.rerank_text for c in cands])
        for c, s in zip(cands, scores, strict=True):
            c.score_rerank = s
            c.score = s
        return sorted(cands, key=lambda c: c.score, reverse=True)[:k]
