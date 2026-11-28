"""Qdrant operations: create collection, payload index, filter, upsert. The vector schema is defined only here (Q12)."""
from __future__ import annotations

from typing import Sequence

from qdrant_client import QdrantClient, models

from app.retrieval.types import Filters, HybridVector, SparseVec

DENSE, SPARSE, DENSE_DIM = "dense", "sparse", 1024

PAYLOAD_INDEXES: dict[str, models.PayloadSchemaType] = {
    "tinh_trang": models.PayloadSchemaType.KEYWORD,
    "linh_vuc": models.PayloadSchemaType.KEYWORD,
    "so_hieu": models.PayloadSchemaType.KEYWORD,
    "trong_pham_vi": models.PayloadSchemaType.BOOL,
    "van_ban_id": models.PayloadSchemaType.INTEGER,
}


class CollectionMismatchError(RuntimeError):
    """The collection already exists but its vector configuration differs from what is expected."""


def ensure_collection(client: QdrantClient, name: str, recreate: bool = False) -> bool:
    """Create the collection if it does not exist yet (returns True). If it exists, check its configuration."""
    if recreate and client.collection_exists(name):
        client.delete_collection(name)
    if not client.collection_exists(name):
        client.create_collection(
            collection_name=name,
            vectors_config={DENSE: models.VectorParams(size=DENSE_DIM, distance=models.Distance.COSINE)},
            # Do NOT use Modifier.IDF: the sparse weights of bge-m3 are already learned
            sparse_vectors_config={SPARSE: models.SparseVectorParams()},
        )
        for field, schema in PAYLOAD_INDEXES.items():
            client.create_payload_index(collection_name=name, field_name=field, field_schema=schema, wait=True)
        return True
    params = client.get_collection(name).config.params
    vectors = params.vectors if isinstance(params.vectors, dict) else {}
    dense = vectors.get(DENSE)
    if (dense is None or dense.size != DENSE_DIM or dense.distance != models.Distance.COSINE
            or SPARSE not in (params.sparse_vectors or {})):
        raise CollectionMismatchError(f"Collection {name} differs from the expected configuration; re-run with --recreate")
    return False


def build_filter(f: Filters) -> models.Filter | None:
    must: list[models.Condition] = []
    if f.chi_trong_pham_vi:
        must.append(models.FieldCondition(key="trong_pham_vi", match=models.MatchValue(value=True)))
    if f.tinh_trang:
        must.append(models.FieldCondition(key="tinh_trang", match=models.MatchAny(any=list(f.tinh_trang))))
    if f.linh_vuc:
        must.append(models.FieldCondition(key="linh_vuc", match=models.MatchAny(any=list(f.linh_vuc))))
    if f.so_hieu:
        must.append(models.FieldCondition(key="so_hieu", match=models.MatchAny(any=list(f.so_hieu))))
    return models.Filter(must=must) if must else None


def to_qdrant_sparse(v: SparseVec) -> models.SparseVector:
    return models.SparseVector(indices=list(v.indices), values=list(v.values))


def scroll_payloads(client: QdrantClient, name: str) -> dict[str, dict]:
    """Read all payloads (not vectors) to compare with Postgres during indexing."""
    out: dict[str, dict] = {}
    offset = None
    while True:
        points, offset = client.scroll(collection_name=name, limit=256, offset=offset,
                                       with_payload=True, with_vectors=False)
        for p in points:
            out[str(p.id)] = dict(p.payload or {})
        if offset is None:
            return out


def upsert_batch(client: QdrantClient, name: str, ids: Sequence[str], payloads: Sequence[dict],
                 vectors: Sequence[HybridVector]) -> None:
    client.upsert(collection_name=name, wait=True, points=[
        models.PointStruct(id=i, payload=p, vector={DENSE: v.dense, SPARSE: to_qdrant_sparse(v.sparse)})
        for i, p, v in zip(ids, payloads, vectors, strict=True)])
