"""Embedder service: bge-m3 (dense + sparse) and bge-reranker-v2-m3, loaded ONCE at startup.
Endpoints are synchronous (def) so FastAPI runs them in the threadpool; inference calls are guarded by _LOCK in models.py."""
from __future__ import annotations

import time
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Annotated, Any, TypeVar

import torch
from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from app.config import get_settings
from app.models import BgeM3, BgeReranker

T = TypeVar("T")

# Input text: strip leading/trailing whitespace first, then check the length
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100000)]
QueryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]

@dataclass
class State:
    """Shared model state of the process. Tests may assign fake objects here."""
    embedder: BgeM3 | None = None
    reranker: BgeReranker | None = None
    load_s: dict[str, float] = field(default_factory=dict)

STATE = State()

# --- Pydantic models ---

class EmbedRequest(BaseModel):
    texts: list[Text] = Field(min_length=1, max_length=64)
    max_length: int = Field(2048, ge=8, le=8192)
    return_dense: bool = True
    return_sparse: bool = True

class SparseOut(BaseModel):
    indices: list[int]
    values: list[float]

class EmbedItem(BaseModel):
    dense: list[float] | None
    sparse: SparseOut | None
    n_tokens: int
    truncated: bool

class EmbedResponse(BaseModel):
    model: str
    revision: str
    data: list[EmbedItem]
    elapsed_ms: float

class RerankRequest(BaseModel):
    query: QueryText
    documents: list[str] = Field(min_length=1, max_length=100)
    max_length: int = Field(512, ge=16, le=8192)
    normalize: bool = False

class RerankResponse(BaseModel):
    model: str
    revision: str
    scores: list[float]
    elapsed_ms: float

class TokensRequest(BaseModel):
    texts: list[str] = Field(min_length=1, max_length=2000)

class TokensResponse(BaseModel):
    counts: list[int]

# --- Model loading ---

def _require_model_file(model_dir: Path, name: str) -> None:
    """Fail early with a clear message if the model has not been downloaded to the volume yet."""
    if not (model_dir / name).exists():
        raise RuntimeError(
            f"Model not found at {model_dir}. Run: docker compose run --rm embedder python -m app.download")

def _timed_load(key: str, factory: Callable[[], T]) -> T:
    t0 = time.perf_counter()
    obj = factory()
    STATE.load_s[key] = round(time.perf_counter() - t0, 2)
    return obj

@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    s = get_settings()
    torch.set_num_threads(s.embedder_torch_threads)
    try:
        torch.set_num_interop_threads(1)
    except RuntimeError:
        pass   # already set earlier in this process: ignore

    STATE.load_s = {}
    embed_dir = s.model_dir(s.embed_model_id, s.embed_model_revision)
    _require_model_file(embed_dir, "pytorch_model.bin")
    STATE.embedder = _timed_load("embed", lambda: BgeM3(embed_dir, batch_size=s.embedder_batch_size))

    if s.embedder_load_reranker:
        rerank_dir = s.model_dir(s.rerank_model_id, s.rerank_model_revision)
        _require_model_file(rerank_dir, "model.safetensors")
        STATE.reranker = _timed_load("rerank", lambda: BgeReranker(rerank_dir, batch_size=s.embedder_batch_size))
    yield

app = FastAPI(title="embedder", lifespan=lifespan)

def _embedder_or_503() -> BgeM3:
    if STATE.embedder is None:
        raise HTTPException(status_code=503, detail="Embed model is not ready yet")
    return STATE.embedder

# --- Endpoints ---

@app.get("/health")
def health() -> dict[str, Any]:
    s = get_settings()
    return {
        "status": "ok",
        "embed": {"model": s.embed_model_id, "revision": s.embed_model_revision,
                  "loaded": STATE.embedder is not None},
        "rerank": {"model": s.rerank_model_id, "revision": s.rerank_model_revision,
                   "loaded": STATE.reranker is not None},
        "load_s": STATE.load_s,
        "torch_threads": torch.get_num_threads(),
        "torch_version": torch.__version__,
    }

@app.post("/embed", response_model=EmbedResponse)
def embed(req: EmbedRequest) -> EmbedResponse:
    s = get_settings()
    model = _embedder_or_503()
    t0 = time.perf_counter()
    outs = model.encode(req.texts, max_length=req.max_length,
                        return_dense=req.return_dense, return_sparse=req.return_sparse)
    data: list[EmbedItem] = []
    for o in outs:
        sparse = None
        if o.sparse is not None:
            items = sorted(o.sparse.items())
            sparse = SparseOut(indices=[k for k, _ in items], values=[v for _, v in items])
        data.append(EmbedItem(dense=o.dense, sparse=sparse, n_tokens=o.n_tokens, truncated=o.truncated))
    return EmbedResponse(model=s.embed_model_id, revision=s.embed_model_revision, data=data,
                         elapsed_ms=round((time.perf_counter() - t0) * 1000, 1))

@app.post("/rerank", response_model=RerankResponse)
def rerank(req: RerankRequest) -> RerankResponse:
    s = get_settings()
    if STATE.reranker is None:
        raise HTTPException(status_code=503, detail="Reranker not loaded (EMBEDDER_LOAD_RERANKER=false?)")
    t0 = time.perf_counter()
    scores = STATE.reranker.score(req.query, req.documents, max_length=req.max_length, normalize=req.normalize)
    return RerankResponse(model=s.rerank_model_id, revision=s.rerank_model_revision, scores=scores,
                          elapsed_ms=round((time.perf_counter() - t0) * 1000, 1))

@app.post("/tokens", response_model=TokensResponse)
def tokens(req: TokensRequest) -> TokensResponse:
    model = _embedder_or_503()
    return TokensResponse(counts=model.count_tokens(req.texts))
