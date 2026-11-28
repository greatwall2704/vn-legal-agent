"""Rerank score cache for the evaluation set. Only calls the real reranker for pairs not yet in the cache.

The key is sha256(query + NUL + doc). The file is appended line by line, so re-running after an interruption resumes.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from app.retrieval.types import Reranker


def cache_key(query: str, doc: str) -> str:
    return hashlib.sha256((query + "\x00" + doc).encode("utf-8")).hexdigest()


class CachedReranker:
    def __init__(self, inner: Reranker, path: Path) -> None:
        self.inner = inner
        self.path = path
        self.cache: dict[str, float] = {}
        self.hits = 0
        self.misses = 0
        if path.exists():
            with path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if line:
                        obj = json.loads(line)
                        self.cache[obj["k"]] = float(obj["s"])
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def rerank(self, query: str, docs: list[str]) -> list[float]:
        keys = [cache_key(query, d) for d in docs]
        missing = [i for i, k in enumerate(keys) if k not in self.cache]
        self.hits += len(docs) - len(missing)
        if missing:
            new_docs = [docs[i] for i in missing]
            scores = self.inner.rerank(query, new_docs)
            if len(scores) != len(new_docs):
                raise RuntimeError(f"reranker returned {len(scores)} scores for {len(new_docs)} documents")
            with self.path.open("a", encoding="utf-8") as fh:
                for i, s in zip(missing, scores, strict=True):
                    self.cache[keys[i]] = float(s)
                    fh.write(json.dumps({"k": keys[i], "s": float(s)}, ensure_ascii=False) + "\n")
            self.misses += len(missing)
        return [self.cache[k] for k in keys]
