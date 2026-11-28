import time
from functools import lru_cache
from typing import Annotated

import httpx
import psycopg
from fastapi import FastAPI, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field, StringConstraints
from qdrant_client import QdrantClient

from .config import get_settings
from .retrieval.embedder_client import EmbedderError
from .retrieval.factory import make_retriever
from .retrieval.types import TINH_TRANG_MAC_DINH, Filters, SearchMode
from .web.routes import router as web_router

app = FastAPI(title="VN Legal Agent API", version="0.1.0")
app.include_router(web_router)

QueryText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]


def _check_postgres() -> dict:
    settings = get_settings()
    try:
        with psycopg.connect(**settings.postgres_conninfo(), connect_timeout=3) as conn:
            version = conn.execute("SHOW server_version").fetchone()[0]
        return {"ok": True, "version": version}
    except Exception as exc:  # the health check must report errors, not crash the endpoint
        return {"ok": False, "error": str(exc)}


def _check_qdrant() -> dict:
    settings = get_settings()
    try:
        client = QdrantClient(url=settings.qdrant_url, timeout=3)
        collections = client.get_collections().collections
        return {"ok": True, "collections": len(collections)}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _check_embedder() -> dict:
    """Report the status only; does NOT affect the overall `status` (keeps the P0 criteria)."""
    settings = get_settings()
    try:
        resp = httpx.get(f"{settings.embedder_url}/health", timeout=3)
        data = resp.json()
        return {"ok": resp.status_code == 200, "embed_loaded": data.get("embed", {}).get("loaded"),
                "rerank_loaded": data.get("rerank", {}).get("loaded")}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


@app.get("/health")
def health() -> JSONResponse:
    checks = {
        "postgres": _check_postgres(),
        "qdrant": _check_qdrant(),
        "embedder": _check_embedder(),
        "gemini_api_key_set": bool(get_settings().gemini_api_key.get_secret_value()),
    }
    ok = checks["postgres"]["ok"] and checks["qdrant"]["ok"]
    return JSONResponse(
        status_code=200 if ok else 503,
        content={"status": "ok" if ok else "degraded", "checks": checks},
    )


class SearchRequest(BaseModel):
    query: QueryText
    k: int = Field(5, ge=1, le=50)
    mode: SearchMode = "hybrid_rerank"
    # None = default (Q13); [] = do not filter by status
    tinh_trang: list[str] | None = None
    linh_vuc: list[str] = Field(default_factory=list)
    # None = use the RETRIEVAL_DEDUP_DIEU setting
    dedup_dieu: bool | None = None


@lru_cache(maxsize=16)
def _retriever_for_mode(mode: str, dedup_dieu: bool):
    """One retriever per (mode, merge-by-Article) pair, reused across requests."""
    return make_retriever(get_settings(), mode, dedup_dieu=dedup_dieu)  # type: ignore[arg-type]


@app.post("/search")
def search(req: SearchRequest) -> dict:
    tinh_trang = TINH_TRANG_MAC_DINH if req.tinh_trang is None else tuple(req.tinh_trang)
    filters = Filters(tinh_trang=tinh_trang, linh_vuc=tuple(req.linh_vuc))
    dedup = get_settings().retrieval_dedup_dieu if req.dedup_dieu is None else req.dedup_dieu
    retriever = _retriever_for_mode(req.mode, dedup)
    t0 = time.perf_counter()
    try:
        chunks = retriever.search(req.query, filters, req.k)
    except EmbedderError as exc:
        raise HTTPException(status_code=503, detail=f"Embedder lỗi: {exc}")
    elapsed_ms = round((time.perf_counter() - t0) * 1000, 1)
    return {
        "mode": req.mode,
        "k": req.k,
        "dedup_dieu": dedup,
        "filters":{"tinh_trang": list(filters.tinh_trang), "linh_vuc": list(filters.linh_vuc),
                    "chi_trong_pham_vi": filters.chi_trong_pham_vi},
        "elapsed_ms": elapsed_ms,
        "hits": [
            {"trich_dan": c.trich_dan, "so_hieu": c.so_hieu, "dieu_so": c.dieu_so, "khoan_so": c.khoan_so,
             "tinh_trang": c.tinh_trang, "score": c.score, "score_retrieval": c.score_retrieval,
             "score_rerank": c.score_rerank, "noi_dung": c.noi_dung}
            for c in chunks
        ],
    }
