"""Retrieval evaluation metrics: rank of the first correct legal basis (căn cứ), MRR, Recall@k and the 95% Wilson interval.

Recall is computed at Article level (Điều) (Q19): a chunk is a hit if it belongs to an Article in the correct legal basis.
"""
from __future__ import annotations

import math
from collections.abc import Sequence


def first_hit_rank(ranked_dieu_ids: Sequence[str], gold: set[str]) -> int | None:
    """Position (from 1) of the first correct Article in the ranked list; None if there is none."""
    for i, d in enumerate(ranked_dieu_ids, start=1):
        if d in gold:
            return i
    return None


def wilson_interval(successes: int, n: int, z: float = 1.96) -> tuple[float, float]:
    """Wilson confidence interval for a success rate. With small n this interval is wider than Wald's and stays within [0, 1]."""
    if n == 0:
        return (0.0, 0.0)
    p = successes / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def summarize(ranks: list[int | None], mrr_cutoff: int = 10) -> dict:
    """Summarise Recall@5, Recall@10, MRR@10 and the CI95 of Recall@5 from the list of ranks (None = not a hit)."""
    n = len(ranks)
    hit5 = sum(1 for r in ranks if r is not None and r <= 5)
    hit10 = sum(1 for r in ranks if r is not None and r <= 10)
    mrr = sum(1 / r for r in ranks if r is not None and r <= mrr_cutoff) / n if n else 0.0
    lo, hi = wilson_interval(hit5, n)
    return {"n": n, "recall@5": hit5 / n if n else 0.0, "recall@10": hit10 / n if n else 0.0,
            "mrr@10": mrr, "recall@5_ci95": [round(lo, 3), round(hi, 3)]}
