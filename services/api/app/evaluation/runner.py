"""Run retrieval evaluation: build filters, embed the questions once, run each config and compute the metrics.

Denominator: questions with a valid legal basis (căn cứ) according to status_mode. Questions whose legal basis is no longer valid are excluded and the reason is recorded.
"""
from __future__ import annotations

import time
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from qdrant_client import QdrantClient

from app.config import Settings
from app.evaluation.dataset import EvalItem, load_items, resolve_gold
from app.evaluation.metrics import first_hit_rank, summarize
from app.evaluation.rerank_cache import CachedReranker
from app.retrieval import db
from app.retrieval.embedder_client import HttpEmbedder, HttpReranker
from app.retrieval.factory import make_retriever
from app.retrieval.types import TINH_TRANG_MAC_DINH, Filters, HybridVector

CONFIG_NAMES: tuple[str, ...] = ("dense", "sparse", "hybrid", "hybrid_rerank")
STATUS_MODES: tuple[str, ...] = ("mac_dinh", "tat_ca")
LINH_VUC_HNGD = ("hon_nhan_gia_dinh",)
TOP_K = 10


@dataclass
class Prepared:
    item: EvalItem
    gold: dict[str, tuple[str, str]]     # dieu_khoan_id -> (so_hieu, tinh_trang), all legal basis entries in the DB
    gold_eff: set[str]                   # correct legal basis after applying status_mode


def _prepare(items: list[EvalItem], gold: dict[str, dict[str, tuple[str, str]]],
             status_mode: str) -> tuple[list[Prepared], list[dict]]:
    """Split the denominator. Return (questions included in the evaluation, questions excluded with their reasons)."""
    included: list[Prepared] = []
    excluded: list[dict] = []
    for it in items:
        g = gold[it.id]
        if status_mode == "mac_dinh":
            eff = {dk for dk, (_, tt) in g.items() if tt in TINH_TRANG_MAC_DINH}
            if not eff:
                trang = "; ".join(sorted({f"{s} ({tt})" for s, tt in g.values()}))
                excluded.append({"id": it.id, "ly_do": f"legal basis no longer in valid effect: {trang}",
                                 "loai": it.loai, "tap": it.tap, "nguon": it.nguon})
                continue
        else:
            eff = set(g)
        included.append(Prepared(item=it, gold=g, gold_eff=eff))
    return included, excluded


def _percentile(sorted_vals: list[float], q: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = min(len(sorted_vals) - 1, int(round(q * (len(sorted_vals) - 1))))
    return sorted_vals[idx]


def _check_collection(qclient: QdrantClient, collection: str, text_mode: str) -> int:
    """Check that the collection exists and was indexed with the right text_mode. Return the number of points."""
    if not qclient.collection_exists(collection):
        raise ValueError(f"collection '{collection}' does not exist yet; run `python -m app.cli index` first")
    points, _ = qclient.scroll(collection_name=collection, limit=1, with_payload=True, with_vectors=False)
    if points:
        mode_da_index = (points[0].payload or {}).get("embed_text_mode")
        if mode_da_index != text_mode:
            raise ValueError(f"collection '{collection}' was indexed with text_mode={mode_da_index}, "
                             f"not {text_mode}")
    return qclient.count(collection_name=collection, exact=True).count


def _group_summaries(recs: list[dict], prepared: dict[str, Prepared]) -> dict[str, dict]:
    """Metrics by type, difficulty, source, split and document (only the correct legal basis of that document)."""
    nhom: dict[str, dict[str, list[int | None]]] = {k: defaultdict(list) for k in
                                                     ("loai", "do_kho", "nguon", "tap", "so_hieu")}
    for r in recs:
        p = prepared[r["id"]]
        it = p.item
        nhom["loai"][it.loai].append(r["rank"])
        nhom["do_kho"][it.do_kho].append(r["rank"])
        nhom["nguon"][it.nguon].append(r["rank"])
        nhom["tap"][it.tap].append(r["rank"])
        # By document: only count the Articles of that document within the correct, valid legal basis
        for so_hieu in sorted({s for s, _ in (p.gold[dk] for dk in p.gold_eff)}):
            gold_vb = {dk for dk in p.gold_eff if p.gold[dk][0] == so_hieu}
            ranked = [t["dieu_khoan_id"] for t in r["top"]]
            nhom["so_hieu"][so_hieu].append(first_hit_rank(ranked, gold_vb))
    return {k: {g: summarize(v) for g, v in sorted(d.items())} for k, d in nhom.items()}


def run_eval(settings: Settings, files: list[Path], configs: list[str], tap: str, status_mode: str,
             collection: str, text_mode: str, rerank_candidates: int, *, draft: bool = False,
             commit: str = "chua_commit", limit: int | None = None,
             log: Callable[[str], None] = print, dedup_dieu: bool = False) -> dict:
    """Run the configs on the evaluation set. Return a dict with enough data to write the report (JSON and Markdown)."""
    if status_mode not in STATUS_MODES:
        raise ValueError(f"status_mode must be one of {STATUS_MODES}")
    for c in configs:
        if c not in CONFIG_NAMES:
            raise ValueError(f"config '{c}' is invalid; choose from {CONFIG_NAMES}")
    if tap not in ("dev", "test", "all"):
        raise ValueError("tap must be dev, test or all")

    t_start = time.time()
    load = load_items(files)
    items = [it for it in load.items if tap == "all" or it.tap == tap]
    if limit is not None:
        items = items[:limit]
    if not items:
        raise ValueError("no questions left after filtering by tap/limit")

    qclient = QdrantClient(url=settings.qdrant_url, timeout=60)
    n_points = _check_collection(qclient, collection, text_mode)

    with db.connect(settings) as conn:
        gold = resolve_gold(conn, items)
    included, excluded = _prepare(items, gold, status_mode)
    if not included:
        raise ValueError("all questions were excluded; there is no denominator")
    prepared = {p.item.id: p for p in included}

    filters = Filters(tinh_trang=TINH_TRANG_MAC_DINH if status_mode == "mac_dinh" else (),
                      linh_vuc=LINH_VUC_HNGD)

    embedder = HttpEmbedder(settings.embedder_url, settings.embedder_timeout_s, settings.embedder_request_size)
    embedder.wait_ready()
    health = embedder.health()
    embed_tag = embedder.model_tag()
    rerank_tag = embedder.rerank_tag()
    rerank_rev12 = health["rerank"]["revision"][:12]
    log(f"Embedding {len(included)} questions once (max_length={settings.query_max_length})")
    t_embed = time.perf_counter()
    hvs: list[HybridVector] = embedder.embed([p.item.cau_hoi for p in included],
                                             max_length=settings.query_max_length)
    embed_s = time.perf_counter() - t_embed

    results: dict[str, dict] = {}
    for cfg in configs:
        log(f"Running config {cfg} on {len(included)} questions")
        cache_info: dict | None = None
        if cfg == "hybrid_rerank":
            cache_path = settings.data_dir / "eval" / "cache" / \
                f"rerank-{rerank_rev12}-{settings.rerank_max_length}.jsonl"
            rr = CachedReranker(HttpReranker(settings.embedder_url, settings.embedder_timeout_s,
                                             max_length=settings.rerank_max_length), cache_path)
            retriever = make_retriever(settings, "hybrid_rerank", collection=collection, text_mode=text_mode,
                                       rerank_candidates=rerank_candidates, reranker=rr, dedup_dieu=dedup_dieu)
        else:
            retriever = make_retriever(settings, cfg, collection=collection, text_mode=text_mode,  # type: ignore[arg-type]
                                       dedup_dieu=dedup_dieu)

        recs: list[dict] = []
        t_cfg = time.perf_counter()
        for i, (p, hv) in enumerate(zip(included, hvs, strict=True), start=1):
            t0 = time.perf_counter()
            if cfg == "hybrid_rerank":
                chunks = retriever.search_vector(p.item.cau_hoi, hv, filters, TOP_K)  # type: ignore[attr-defined]
            else:
                chunks = retriever.search_vector(hv, filters, TOP_K)  # type: ignore[attr-defined]
            ms = (time.perf_counter() - t0) * 1000
            ranked = [c.dieu_khoan_id for c in chunks]
            rank = first_hit_rank(ranked, p.gold_eff)
            recall_full = len(p.gold_eff & set(ranked)) / len(p.gold_eff)
            recs.append({
                "id": p.item.id, "rank": rank, "recall10_full": recall_full, "ms": round(ms, 1),
                "cau_hoi": p.item.cau_hoi, "can_cu": [list(c) for c in p.item.can_cu],
                "gold": sorted(p.gold_eff),
                "top": [{"dieu_khoan_id": c.dieu_khoan_id, "so_hieu": c.so_hieu, "trich_dan": c.trich_dan,
                         "tinh_trang": c.tinh_trang, "score": round(c.score, 4)} for c in chunks],
            })
            if i % 10 == 0 or i == len(included):
                log(f"  {cfg}: {i}/{len(included)}")
        wall_s = time.perf_counter() - t_cfg
        if cfg == "hybrid_rerank":
            cache_info = {"file": str(cache_path), "hit": rr.hits, "miss": rr.misses}

        ranks = [r["rank"] for r in recs]
        ms_sorted = sorted(r["ms"] for r in recs)
        tong = summarize(ranks)
        tong["recall10_full_mean"] = round(sum(r["recall10_full"] for r in recs) / len(recs), 4)
        tong["p50_ms"] = round(_percentile(ms_sorted, 0.5), 1)
        tong["p95_ms"] = round(_percentile(ms_sorted, 0.95), 1)
        results[cfg] = {"tong": tong, "nhom": _group_summaries(recs, prepared), "records": recs,
                        "wall_s": round(wall_s, 1), "cache": cache_info}

    primary = "hybrid_rerank" if "hybrid_rerank" in configs else configs[-1]
    return {
        "meta": {
            "thoi_gian": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(t_start)),
            "tong_thoi_gian_s": round(time.time() - t_start, 1),
            "commit": commit, "collection": collection, "n_points": n_points,
            "text_mode": text_mode, "embed_model": embed_tag, "rerank_model": rerank_tag,
            "doc_max_length": settings.doc_max_length, "query_max_length": settings.query_max_length,
            "rerank_max_length": settings.rerank_max_length, "rerank_candidates": rerank_candidates,
            "status_mode": status_mode, "tap": tap, "draft": draft, "limit": limit,
            "files": [str(f) for f in files], "embed_s": round(embed_s, 1),
            "linh_vuc": list(LINH_VUC_HNGD), "tinh_trang_loc": list(filters.tinh_trang),
            "top_k": TOP_K, "n": len(included), "primary": primary, "dedup_dieu": dedup_dieu,
        },
        "loai_bo": excluded,
        "bo_qua_khi_doc": load.bo_qua,
        "tong_dong_file": load.tong_dong,
        "so_cau_theo_tap": {t: sum(1 for it in load.items if it.tap == t) for t in ("dev", "test")},
        "cau_hoi": [{"id": p.item.id, "cau_hoi": p.item.cau_hoi, "loai": p.item.loai, "do_kho": p.item.do_kho,
                     "tap": p.item.tap, "nguon": p.item.nguon} for p in included],
        "configs": results,
    }
