"""Benchmark embedder and reranker speed on CPU, calling HTTP (stdlib only).
    docker compose exec embedder python -m app.bench [--url http://127.0.0.1:8001]"""
from __future__ import annotations

import argparse
import json
import time
import urllib.request
from typing import Any

SAMPLE = "Đây là câu văn bản dùng để đo tốc độ của mô hình trên CPU, không mang nội dung pháp lý. "

def _post(base: str, path: str, payload: dict[str, Any]) -> tuple[dict[str, Any], float]:
    """Return (JSON response, actual seconds of the request)."""
    req = urllib.request.Request(base + path, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.perf_counter()
    with urllib.request.urlopen(req, timeout=900) as resp:
        body = json.loads(resp.read().decode("utf-8"))
    return body, time.perf_counter() - t0

def _get(base: str, path: str) -> dict[str, Any]:
    with urllib.request.urlopen(base + path, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))

def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="Benchmark embedder/reranker")
    p.add_argument("--url", default="http://127.0.0.1:8001")
    p.add_argument("--doc-sentences", type=int, default=12)
    p.add_argument("--doc-count", type=int, default=32)
    p.add_argument("--query-count", type=int, default=16)
    p.add_argument("--rerank-docs", type=int, default=20)
    a = p.parse_args(argv)
    base = a.url.rstrip("/")

    doc = SAMPLE * a.doc_sentences
    health = _get(base, "/health")

    # 1. Real token count of the sample document
    tok, _ = _post(base, "/tokens", {"texts": [doc]})
    doc_tokens = tok["counts"][0]

    # 2. Embed long documents (max_length 2048)
    docs = [doc] * a.doc_count
    _, t_doc = _post(base, "/embed", {"texts": docs, "max_length": 2048})
    sec_per_doc = t_doc / a.doc_count
    sec_per_token = t_doc / (a.doc_count * doc_tokens)

    # 3. Embed short queries (1 sample sentence each)
    queries = [SAMPLE] * a.query_count
    _, t_q = _post(base, "/embed", {"texts": queries, "max_length": 512})
    sec_per_query = t_q / a.query_count

    # 4. Rerank 1 query against N documents (max_length 512)
    _, t_rr = _post(base, "/rerank", {"query": SAMPLE.strip(), "documents": [doc] * a.rerank_docs,
                                      "max_length": 512})
    sec_per_pair = t_rr / a.rerank_docs

    result = {
        "health": health,
        "doc_tokens": doc_tokens,
        "embed_doc": {"n": a.doc_count, "tong_giay": round(t_doc, 3),
                      "giay_moi_tai_lieu": round(sec_per_doc, 4),
                      "giay_moi_token": round(sec_per_token, 6)},
        "embed_query": {"n": a.query_count, "tong_giay": round(t_q, 3),
                        "giay_moi_cau": round(sec_per_query, 4)},
        "rerank": {"n_docs": a.rerank_docs, "tong_giay": round(t_rr, 3),
                   "giay_moi_cap": round(sec_per_pair, 4)},
        "uoc_tinh": {
            "index_phut": round(sec_per_token * 80401 / 60, 2),   # 80.401 estimated tokens in Postgres
            "rerank_giay_moi_truy_van": {str(n): round(sec_per_pair * n, 3) for n in (10, 20, 30)},
        },
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
