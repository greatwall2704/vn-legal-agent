"""Index Postgres chunks into Qdrant. Idempotent (Q16): only embeds new or changed chunks, updates the payload only when
the status changes, and deletes orphan points. Re-running after each data load costs almost nothing."""
from __future__ import annotations

import hashlib
import time
import unicodedata
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from qdrant_client import QdrantClient, models

from app.retrieval.db import INDEX_ROWS_SQL
from app.retrieval.embedder_client import HttpEmbedder
from app.retrieval.qdrant_store import ensure_collection, scroll_payloads, upsert_batch


@dataclass(frozen=True)
class IndexRow:
    chunk_id: str
    embed_text: str
    payload: dict


@dataclass
class SyncPlan:
    to_embed: list[IndexRow] = field(default_factory=list)
    to_update_payload: list[IndexRow] = field(default_factory=list)
    to_delete: list[str] = field(default_factory=list)
    unchanged: int = 0


def nfc(s: str) -> str:
    return unicodedata.normalize("NFC", s)


def build_embed_text(row: Mapping, mode: str) -> str:
    """Text to embed. ngu_canh (context) = short name + Chương (Chapter) + Mục (Section) + content (Q14); noi_dung (content) = content only."""
    if mode == "noi_dung":
        return nfc(row["noi_dung"])
    parts = [row.get("ten_ngan") or row.get("so_hieu") or "", row.get("chuong") or "",
             row.get("muc") or "", row["noi_dung"]]
    return nfc("\n".join(p for p in parts if p))


def build_payload(row: Mapping, text_sha: str, model_tag: str, mode: str) -> dict:
    nhl = row.get("ngay_hieu_luc")
    return {
        "chunk_id": row["chunk_id"], "dieu_khoan_id": row["dieu_khoan_id"], "van_ban_id": int(row["van_ban_id"]),
        "vbpl_id": row["vbpl_id"], "so_hieu": row["so_hieu"], "loai": row["loai"],
        "linh_vuc": list(row["linh_vuc"] or []), "trong_pham_vi": bool(row["trong_pham_vi"]),
        "tinh_trang": row["tinh_trang"], "tinh_trang_van_ban": row["tinh_trang_van_ban"],
        "dieu_so": row["dieu_so"], "khoan_so": row["khoan_so"], "vi_tri": int(row["vi_tri"]),
        "trich_dan": row["trich_dan"], "ngay_hieu_luc": nhl.isoformat() if nhl else None,
        "embed_text_mode": mode, "embed_text_sha256": text_sha, "embed_model": model_tag,
    }


def rows_to_index(db_rows: list[Mapping], mode: str, model_tag: str) -> list[IndexRow]:
    out = []
    for r in db_rows:
        text = build_embed_text(r, mode)
        sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
        out.append(IndexRow(r["chunk_id"], text, build_payload(r, sha, model_tag, mode)))
    return out


def plan_sync(rows: list[IndexRow], existing: dict[str, dict], force: bool = False) -> SyncPlan:
    """Pure function: compares the DB with the payloads currently in Qdrant."""
    plan = SyncPlan()
    for r in rows:
        old = existing.get(r.chunk_id)
        if (force or old is None or old.get("embed_text_sha256") != r.payload["embed_text_sha256"]
                or old.get("embed_model") != r.payload["embed_model"]):
            plan.to_embed.append(r)
        elif old != r.payload:
            plan.to_update_payload.append(r)
        else:
            plan.unchanged += 1
    wanted = {r.chunk_id for r in rows}
    plan.to_delete = sorted(pid for pid in existing if pid not in wanted)
    return plan


def run_index(conn, qclient: QdrantClient, embedder: HttpEmbedder, collection: str, mode: str, *,
              doc_max_length: int, batch_size: int = 16, force: bool = False, recreate: bool = False,
              dry_run: bool = False, log: Callable[[str], None] = print) -> dict:
    """Sync Postgres -> Qdrant. Re-running resumes, because each embed batch is upserted immediately."""
    embedder.wait_ready()
    tag = embedder.model_tag()
    rows = rows_to_index(conn.execute(INDEX_ROWS_SQL).fetchall(), mode, tag)

    if not dry_run:
        ensure_collection(qclient, collection, recreate=recreate)
    existing = scroll_payloads(qclient, collection) if qclient.collection_exists(collection) else {}

    plan = plan_sync(rows, existing, force=force)
    log(f"DB chunks total: {len(rows)} | embed: {len(plan.to_embed)} | update payload: "
        f"{len(plan.to_update_payload)} | delete: {len(plan.to_delete)} | unchanged: {plan.unchanged}")
    stats = {"db": len(rows), "embed": len(plan.to_embed), "update_payload": len(plan.to_update_payload),
             "delete": len(plan.to_delete), "unchanged": plan.unchanged, "truncated": 0, "points": None}
    if dry_run:
        return stats

    total = len(plan.to_embed)
    for start in range(0, total, batch_size):
        batch = plan.to_embed[start:start + batch_size]
        t0 = time.perf_counter()
        vecs = embedder.embed([r.embed_text for r in batch], max_length=doc_max_length)
        stats["truncated"] += sum(1 for v in vecs if v.truncated)
        upsert_batch(qclient, collection, [r.chunk_id for r in batch], [r.payload for r in batch], vecs)
        log(f"embed {min(start + batch_size, total)}/{total} ({time.perf_counter() - t0:.1f} s)")

    for r in plan.to_update_payload:
        qclient.overwrite_payload(collection_name=collection, payload=r.payload, points=[r.chunk_id], wait=True)

    if plan.to_delete:
        qclient.delete(collection_name=collection,
                       points_selector=models.PointIdsList(points=plan.to_delete), wait=True)

    n_points = qclient.count(collection_name=collection, exact=True).count
    stats["points"] = n_points
    if n_points != len(rows):
        raise RuntimeError(f"Number of points ({n_points}) differs from the number of chunks in DB ({len(rows)}) after indexing")
    return stats


def check_index(conn, qclient: QdrantClient, embedder: HttpEmbedder, collection: str, mode: str) -> list[str]:
    """Return the list of problems. Empty means the index matches the DB."""
    if not qclient.collection_exists(collection):
        return [f"collection {collection} does not exist yet"]
    tag = embedder.model_tag()
    rows = rows_to_index(conn.execute(INDEX_ROWS_SQL).fetchall(), mode, tag)
    existing = scroll_payloads(qclient, collection)
    wanted = {r.chunk_id: r for r in rows}

    problems: list[str] = []
    for cid, r in wanted.items():
        old = existing.get(cid)
        if old is None:
            problems.append(f"missing point: {cid}")
        elif (old.get("embed_text_sha256") != r.payload["embed_text_sha256"]
              or old.get("embed_model") != r.payload["embed_model"]):
            problems.append(f"stale embed or different model: {cid}")
        else:
            lech = sorted(k for k in set(old) | set(r.payload) if old.get(k) != r.payload.get(k))
            if lech:
                problems.append(f"payload mismatch {cid}: {', '.join(lech)}")
            if old.get("embed_text_mode") != mode:
                problems.append(f"embed_text_mode differs from {mode}: {cid}")
    for pid in existing:
        if pid not in wanted:
            problems.append(f"orphan point: {pid}")
    return problems
