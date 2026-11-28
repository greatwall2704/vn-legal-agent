"""Data types and interfaces of retrieval (architecture §5). Contains no I/O logic."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Protocol


@dataclass(frozen=True)
class SparseVec:
    indices: list[int]
    values: list[float]


@dataclass(frozen=True)
class HybridVector:
    dense: list[float]
    sparse: SparseVec
    n_tokens: int = 0
    truncated: bool = False


# Q13: by default, exclude chunks whose legal status is not yet determined; da_sua_doi is still returned but flagged at a higher layer
TINH_TRANG_MAC_DINH: tuple[str, ...] = ("con_hieu_luc", "da_sua_doi")


@dataclass(frozen=True)
class Filters:
    tinh_trang: tuple[str, ...] = TINH_TRANG_MAC_DINH   # empty = no filter
    linh_vuc: tuple[str, ...] = ()                      # empty = no filter
    chi_trong_pham_vi: bool = True
    so_hieu: tuple[str, ...] = ()


@dataclass
class Chunk:
    chunk_id: str
    dieu_khoan_id: str
    van_ban_id: int
    so_hieu: str
    dieu_so: str
    khoan_so: str | None
    trich_dan: str
    tinh_trang: str
    noi_dung: str
    rerank_text: str              # exactly the text that was embedded (per text_mode)
    score: float                  # score of the final step (fusion/dense/sparse or rerank)
    score_retrieval: float
    score_rerank: float | None = None


SearchMode = Literal["dense", "sparse", "hybrid", "hybrid_rerank"]


class Embedder(Protocol):
    def embed(self, texts: list[str], *, max_length: int = 2048) -> list[HybridVector]: ...


class Reranker(Protocol):
    def rerank(self, query: str, docs: list[str]) -> list[float]: ...


class Retriever(Protocol):
    def search(self, query: str, filters: Filters, k: int) -> list[Chunk]: ...
