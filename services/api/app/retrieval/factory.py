"""Assemble the retriever for a search mode. Every parameter is taken from Settings if not passed in."""
from __future__ import annotations

from qdrant_client import QdrantClient

from app.config import Settings
from app.retrieval import db
from app.retrieval.embedder_client import HttpEmbedder, HttpReranker
from app.retrieval.retriever import QdrantRetriever, RerankingRetriever
from app.retrieval.types import Reranker, Retriever, SearchMode


def make_retriever(settings: Settings, mode: SearchMode, *, collection: str | None = None,
                   text_mode: str | None = None, rerank_candidates: int | None = None,
                   reranker: Reranker | None = None, dedup_dieu: bool | None = None) -> Retriever:
    qclient = QdrantClient(url=settings.qdrant_url, timeout=30)
    embedder = HttpEmbedder(settings.embedder_url, settings.embedder_timeout_s, settings.embedder_request_size)

    def connect():
        return db.connect(settings)

    base_mode = "hybrid" if mode == "hybrid_rerank" else mode
    base = QdrantRetriever(
        qclient, collection or settings.qdrant_collection, embedder, connect,
        mode=base_mode,
        prefetch_limit=settings.retrieval_prefetch_limit,
        query_max_length=settings.query_max_length,
        text_mode=text_mode or settings.index_text_mode,
        dedup_dieu=settings.retrieval_dedup_dieu if dedup_dieu is None else dedup_dieu,
    )
    if mode != "hybrid_rerank":
        return base
    rr = reranker or HttpReranker(settings.embedder_url, settings.embedder_timeout_s,
                                  max_length=settings.rerank_max_length)
    return RerankingRetriever(base, rr, candidates=rerank_candidates or settings.retrieval_rerank_candidates)
