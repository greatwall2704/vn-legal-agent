"""HTTP client that calls the embedder service (services/embedder). The model is not loaded inside the api."""
from __future__ import annotations

import time
import unicodedata

import httpx

from app.retrieval.types import HybridVector, SparseVec

RERANK_BATCH = 50      # maximum number of documents per batch sent to /rerank
TOKEN_BATCH = 500      # maximum number of texts per batch sent to /tokens


class EmbedderError(RuntimeError):
    """Error when calling the embedder (network, timeout, HTTP status other than 200)."""


def _nfc(text: str) -> str:
    return unicodedata.normalize("NFC", text)


class HttpEmbedder:
    """Embed dense + sparse vectors over HTTP. Texts are normalised to NFC before sending."""

    def __init__(self, base_url: str, timeout_s: float, request_size: int = 16,
                 client: httpx.Client | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.request_size = request_size
        self.client = client or httpx.Client(timeout=timeout_s)

    def health(self) -> dict:
        try:
            resp = self.client.get(f"{self.base_url}/health", timeout=5)
        except httpx.HTTPError as exc:
            raise EmbedderError(f"không gọi được embedder: {exc}") from exc
        if resp.status_code != 200:
            raise EmbedderError(f"{resp.status_code} {resp.text[:300]}")
        return resp.json()

    def wait_ready(self, timeout_s: int = 300) -> dict:
        """Wait until the embed model has finished loading. On timeout, raise an error with a hint on what to do."""
        deadline = time.monotonic() + timeout_s
        while True:
            try:
                h = self.health()
                if h.get("embed", {}).get("loaded"):
                    return h
            except EmbedderError:
                pass   # the server may not have opened its port yet while the model is loading: retry
            if time.monotonic() >= deadline:
                raise EmbedderError("embedder is not ready yet; see docker compose logs embedder")
            time.sleep(5)

    def model_tag(self) -> str:
        h = self.health()
        return f"{h['embed']['model']}@{h['embed']['revision'][:12]}"

    def rerank_tag(self) -> str:
        h = self.health()
        return f"{h['rerank']['model']}@{h['rerank']['revision'][:12]}"

    def embed(self, texts: list[str], *, max_length: int = 2048) -> list[HybridVector]:
        out: list[HybridVector] = []
        for start in range(0, len(texts), self.request_size):
            batch = [_nfc(t) for t in texts[start:start + self.request_size]]
            data = self._post("/embed", {"texts": batch, "max_length": max_length,
                                         "return_dense": True, "return_sparse": True})["data"]
            for item in data:
                sp = item["sparse"] or {"indices": [], "values": []}
                out.append(HybridVector(
                    dense=item["dense"],
                    sparse=SparseVec(indices=list(sp["indices"]), values=list(sp["values"])),
                    n_tokens=item["n_tokens"],
                    truncated=item["truncated"],
                ))
        return out

    def count_tokens(self, texts: list[str]) -> list[int]:
        counts: list[int] = []
        for start in range(0, len(texts), TOKEN_BATCH):
            batch = [_nfc(t) for t in texts[start:start + TOKEN_BATCH]]
            counts.extend(self._post("/tokens", {"texts": batch})["counts"])
        return counts

    def _post(self, path: str, body: dict) -> dict:
        try:
            resp = self.client.post(f"{self.base_url}{path}", json=body)
        except httpx.HTTPError as exc:
            raise EmbedderError(f"lỗi mạng khi gọi {path}: {exc}") from exc
        if resp.status_code != 200:
            raise EmbedderError(f"{resp.status_code} {resp.text[:300]}")
        return resp.json()


class HttpReranker:
    """Score (query, document) pairs via /rerank, sent in batches."""

    def __init__(self, base_url: str, timeout_s: float, max_length: int = 512,
                 client: httpx.Client | None = None) -> None:
        self.base_url = base_url.rstrip("/")
        self.max_length = max_length
        self.client = client or httpx.Client(timeout=timeout_s)

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        scores: list[float] = []
        q = _nfc(query)
        for start in range(0, len(docs), RERANK_BATCH):
            batch = [_nfc(d) for d in docs[start:start + RERANK_BATCH]]
            try:
                resp = self.client.post(f"{self.base_url}/rerank",
                                        json={"query": q, "documents": batch, "max_length": self.max_length})
            except httpx.HTTPError as exc:
                raise EmbedderError(f"lỗi mạng khi gọi /rerank: {exc}") from exc
            if resp.status_code != 200:
                raise EmbedderError(f"{resp.status_code} {resp.text[:300]}")
            scores.extend(resp.json()["scores"])
        return scores
