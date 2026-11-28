"""Load scope data into Postgres (P1.6).

Document flow: raw vbpl.vn -> parse_provisions -> build_rows (pure function) -> van_ban, dieu_khoan, chunk.
Relation flow: HF dataset (normalized, edges filtered) + manual Điều-level effects in scope/<ma>.toml -> quan_he_van_ban.

Reloading is idempotent: Điều ids and chunks are deterministic (uuid5); for each document, the old Điều rows are deleted and re-inserted in one transaction.
"""
from __future__ import annotations

import json
import logging
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from ingest.chunking import (article_structure, article_uuid, chunk_article, chunk_uuid, make_citation,
                             sha256_text)
from ingest.config import Settings
from ingest.crawl import raw_path_for
from ingest.hf_dataset import load_metadata, load_relationships
from ingest.metadata import (doc_meta_from_page, normalize_doc_type, normalize_status, parse_iso_datetime,
                             parse_vn_date)
from ingest.provisions import Article, ParsedDocument, parse_provisions
from ingest.relations import KEEP_EXTERNAL_TYPES, collapse, edges_touching
from ingest.rsc import RscError, parse_vbpl_page
from ingest.scope import ArticleEffect, Scope, ScopeDoc
from ingest.textnorm import nfc, none_if_blank

log = logging.getLogger(__name__)

# Document statuses that a Điều inherits as-is (no separate effect needed)
_TINH_TRANG_THEO_VAN_BAN = ("con_hieu_luc", "het_hieu_luc", "chua_co_hieu_luc", "ngung_hieu_luc")


class LoadError(RuntimeError):
    """Loading a document or relation failed (missing raw, 0 Điều, vbpl_id mismatch...)."""


@dataclass(frozen=True)
class DocLoadResult:
    vbpl_id: str
    so_dieu: int
    so_chunk: int
    so_canh_bao: int


@dataclass
class RelationLoadResult:
    hf_theo_loai: dict[str, int] = field(default_factory=dict)     # HF dataset edges kept, by type
    bo_theo_loai: dict[str, int] = field(default_factory=dict)     # edges filtered out, by type
    thu_cong: int = 0                                              # number of Điều-level manual effect edges (aggregated)
    stub: int = 0                                                  # number of out-of-scope documents created as stubs


# ---------------------------------------------------------------------------------------------
# Pure functions (no DB access)
# ---------------------------------------------------------------------------------------------

def article_status(doc_tt: str, a: Article, sd: ScopeDoc, effects: dict[str, ArticleEffect]) -> tuple[str, str, str | None]:
    """Status of one Điều: (tinh_trang, tinh_trang_nguon, ghi_chu_hieu_luc).

    Priority: manually verified effect > Điều recorded as repealed in the document > document status.
    An HHL1P document without a verified effect makes every Điều chua_xac_dinh (not wrongly treated as in effect).
    """
    e = effects.get(a.dieu_so)
    if e:
        ghi_chu = nfc(f"{e.loai_quan_he} bởi vbpl {e.van_ban_tac_dong}. {e.ghi_chu}".strip())
        return e.trang_thai_dieu, "thu_cong", ghi_chu
    if a.bi_bai_bo_trong_van_ban:
        return "het_hieu_luc", "trong_van_ban", "Văn bản ghi Điều này đã bị bãi bỏ/hết hiệu lực"
    if doc_tt in _TINH_TRANG_THEO_VAN_BAN:
        return doc_tt, "theo_van_ban", None
    if doc_tt == "het_hieu_luc_mot_phan" and sd.da_xac_minh_dieu:
        return "con_hieu_luc", "theo_van_ban", "Văn bản HHL1P; Điều này không thuộc danh sách bị tác động đã xác minh"
    return "chua_xac_dinh", "theo_van_ban", None


def build_rows(van_ban_id: int, vbpl_id: str, parsed: ParsedDocument, ten_ngan: str, doc_tt: str, sd: ScopeDoc,
               effects: dict[str, ArticleEffect], max_tokens: int) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return (dieu_khoan rows, chunk rows) of one document. Does not write to DB; the same input gives the same output."""
    dieu_rows: list[dict[str, Any]] = []
    chunk_rows: list[dict[str, Any]] = []
    order = 0
    for a in parsed.articles:
        aid = article_uuid(vbpl_id, a.dieu_so, a.lan_xuat_hien)
        st, src, note = article_status(doc_tt, a, sd, effects)
        text = a.text
        dieu_rows.append(dict(
            id=aid, van_ban_id=van_ban_id, thu_tu=a.thu_tu, phan=a.phan, chuong=a.chuong, muc=a.muc,
            dieu_so=a.dieu_so, lan_xuat_hien=a.lan_xuat_hien, dieu_tieu_de=a.tieu_de, noi_dung=text,
            cau_truc=article_structure(a), trich_dan=make_citation(ten_ngan, a.dieu_so), vbpl_prov_id=a.prov_id,
            co_bang=a.co_bang, tinh_trang=st, tinh_trang_nguon=src, ghi_chu_hieu_luc=note,
            noi_dung_sha256=sha256_text(text)))
        for d in chunk_article(a, ten_ngan, max_tokens):
            order += 1
            chunk_rows.append(dict(
                id=chunk_uuid(aid, d.vi_tri), dieu_khoan_id=aid, van_ban_id=van_ban_id, vi_tri=d.vi_tri,
                khoan_so=d.khoan_so, thu_tu=order, noi_dung=d.noi_dung, trich_dan=d.trich_dan,
                so_token_uoc_tinh=d.so_token, noi_dung_sha256=sha256_text(d.noi_dung)))
    return dieu_rows, chunk_rows


# ---------------------------------------------------------------------------------------------
# SQL
# ---------------------------------------------------------------------------------------------

UPSERT_VAN_BAN = """
INSERT INTO van_ban (vbpl_id, so_hieu, ten, ten_ngan, loai, loai_goc, co_quan_ban_hanh, ngay_ban_hanh,
  ngay_hieu_luc, ngay_het_hieu_luc, tinh_trang, tinh_trang_goc, nguon_metadata, trong_pham_vi, linh_vuc,
  nguon_url, raw_path, raw_sha256, loi_mo_dau, vbpl_cap_nhat_luc, crawl_luc)
VALUES (%(vbpl_id)s, %(so_hieu)s, %(ten)s, %(ten_ngan)s, %(loai)s, %(loai_goc)s, %(co_quan_ban_hanh)s,
  %(ngay_ban_hanh)s, %(ngay_hieu_luc)s, %(ngay_het_hieu_luc)s, %(tinh_trang)s, %(tinh_trang_goc)s,
  'vbpl', true, %(linh_vuc)s, %(nguon_url)s, %(raw_path)s, %(raw_sha256)s, %(loi_mo_dau)s,
  %(vbpl_cap_nhat_luc)s, %(crawl_luc)s)
ON CONFLICT (vbpl_id) DO UPDATE SET
  so_hieu = EXCLUDED.so_hieu, ten = EXCLUDED.ten, ten_ngan = EXCLUDED.ten_ngan, loai = EXCLUDED.loai,
  loai_goc = EXCLUDED.loai_goc, co_quan_ban_hanh = EXCLUDED.co_quan_ban_hanh,
  ngay_ban_hanh = EXCLUDED.ngay_ban_hanh, ngay_hieu_luc = EXCLUDED.ngay_hieu_luc,
  ngay_het_hieu_luc = EXCLUDED.ngay_het_hieu_luc, tinh_trang = EXCLUDED.tinh_trang,
  tinh_trang_goc = EXCLUDED.tinh_trang_goc, nguon_metadata = 'vbpl', trong_pham_vi = true,
  linh_vuc = ARRAY(SELECT DISTINCT x FROM unnest(van_ban.linh_vuc || EXCLUDED.linh_vuc) AS x ORDER BY x),
  nguon_url = EXCLUDED.nguon_url, raw_path = EXCLUDED.raw_path, raw_sha256 = EXCLUDED.raw_sha256,
  loi_mo_dau = EXCLUDED.loi_mo_dau, vbpl_cap_nhat_luc = EXCLUDED.vbpl_cap_nhat_luc,
  crawl_luc = EXCLUDED.crawl_luc, cap_nhat_luc = now()
RETURNING id
"""

INSERT_DIEU_KHOAN = """
INSERT INTO dieu_khoan (id, van_ban_id, thu_tu, phan, chuong, muc, dieu_so, lan_xuat_hien, dieu_tieu_de,
  noi_dung, cau_truc, trich_dan, vbpl_prov_id, co_bang, tinh_trang, tinh_trang_nguon, ghi_chu_hieu_luc,
  noi_dung_sha256)
VALUES (%(id)s, %(van_ban_id)s, %(thu_tu)s, %(phan)s, %(chuong)s, %(muc)s, %(dieu_so)s, %(lan_xuat_hien)s,
  %(dieu_tieu_de)s, %(noi_dung)s, %(cau_truc)s, %(trich_dan)s, %(vbpl_prov_id)s, %(co_bang)s,
  %(tinh_trang)s, %(tinh_trang_nguon)s, %(ghi_chu_hieu_luc)s, %(noi_dung_sha256)s)
"""

INSERT_CHUNK = """
INSERT INTO chunk (id, dieu_khoan_id, van_ban_id, vi_tri, khoan_so, thu_tu, noi_dung, trich_dan,
  so_token_uoc_tinh, noi_dung_sha256)
VALUES (%(id)s, %(dieu_khoan_id)s, %(van_ban_id)s, %(vi_tri)s, %(khoan_so)s, %(thu_tu)s, %(noi_dung)s,
  %(trich_dan)s, %(so_token_uoc_tinh)s, %(noi_dung_sha256)s)
"""

UPSERT_STUB = """
INSERT INTO van_ban (vbpl_id, so_hieu, ten, loai, loai_goc, co_quan_ban_hanh, ngay_ban_hanh, ngay_hieu_luc,
  ngay_het_hieu_luc, tinh_trang, tinh_trang_goc, nguon_metadata, trong_pham_vi)
VALUES (%(vbpl_id)s, %(so_hieu)s, %(ten)s, %(loai)s, %(loai_goc)s, %(co_quan_ban_hanh)s, %(ngay_ban_hanh)s,
  %(ngay_hieu_luc)s, %(ngay_het_hieu_luc)s, %(tinh_trang)s, %(tinh_trang_goc)s, 'hf_dataset', false)
ON CONFLICT (vbpl_id) DO UPDATE SET
  so_hieu = EXCLUDED.so_hieu, ten = EXCLUDED.ten, loai = EXCLUDED.loai, loai_goc = EXCLUDED.loai_goc,
  co_quan_ban_hanh = EXCLUDED.co_quan_ban_hanh, ngay_ban_hanh = EXCLUDED.ngay_ban_hanh,
  ngay_hieu_luc = EXCLUDED.ngay_hieu_luc, ngay_het_hieu_luc = EXCLUDED.ngay_het_hieu_luc,
  tinh_trang = EXCLUDED.tinh_trang, tinh_trang_goc = EXCLUDED.tinh_trang_goc, cap_nhat_luc = now()
WHERE van_ban.nguon_metadata = 'hf_dataset'
"""

INSERT_QUAN_HE = """
INSERT INTO quan_he_van_ban (nguon_id, dich_id, loai, nhan_goc, pham_vi, nguon_du_lieu, da_xac_minh, ghi_chu)
VALUES (%(nguon_id)s, %(dich_id)s, %(loai)s, %(nhan_goc)s::text[], %(pham_vi)s, %(nguon_du_lieu)s,
  %(da_xac_minh)s, %(ghi_chu)s)
"""


# ---------------------------------------------------------------------------------------------
# Loading documents
# ---------------------------------------------------------------------------------------------

def _read_raw_meta(raw: Path) -> dict[str, Any]:
    meta_path = raw.with_name(f"{raw.stem}.meta.json")
    if not meta_path.exists():
        raise LoadError(f"missing {meta_path.name}; rerun crawl with --force")
    return json.loads(meta_path.read_text(encoding="utf-8"))


def load_document(conn: psycopg.Connection, settings: Settings, scope: Scope, sd: ScopeDoc) -> DocLoadResult:
    """Load one in-scope document from raw. On error, raise LoadError and write nothing (the transaction is rolled back)."""
    raw = raw_path_for(settings, sd.vbpl_id)
    if not raw.exists():
        raise LoadError(f"no {raw} yet; run `docker compose run --rm ingest crawl --scope {scope.ma}` first")
    try:
        page = parse_vbpl_page(raw.read_text(encoding="utf-8"))
    except RscError as exc:
        raise LoadError(f"RSC decoding error: {exc}") from exc
    meta = doc_meta_from_page(page)
    if meta.vbpl_id != sd.vbpl_id:
        raise LoadError(f"raw has vbpl_id {meta.vbpl_id}, which differs from scope {sd.vbpl_id}")

    parsed = parse_provisions(page.content_html or "")
    if not parsed.articles:
        raise LoadError(f"0 Điều extracted from raw; warnings: {parsed.warnings[:3]}")
    for w in parsed.warnings:
        log.warning("%s: %s", sd.vbpl_id, w)

    raw_meta = _read_raw_meta(raw)
    ten_ngan = nfc(sd.ten_ngan or " ".join(x for x in (meta.loai_goc, meta.so_hieu) if x))
    effects = {d: e for e in scope.tac_dong_dieu if e.van_ban_bi_tac_dong == sd.vbpl_id for d in e.dieu}

    van_ban_params = dict(
        vbpl_id=sd.vbpl_id, so_hieu=meta.so_hieu or sd.so_hieu, ten=meta.ten, ten_ngan=ten_ngan,
        loai=meta.loai, loai_goc=meta.loai_goc, co_quan_ban_hanh=meta.co_quan_ban_hanh,
        ngay_ban_hanh=meta.ngay_ban_hanh, ngay_hieu_luc=meta.ngay_hieu_luc,
        ngay_het_hieu_luc=meta.ngay_het_hieu_luc, tinh_trang=meta.tinh_trang, tinh_trang_goc=meta.tinh_trang_goc,
        linh_vuc=[scope.linh_vuc], nguon_url=raw_meta.get("final_url") or raw_meta.get("url"),
        raw_path=f"raw/vbpl/{raw.name}", raw_sha256=raw_meta.get("sha256"),
        loi_mo_dau="\n".join(parsed.preamble), vbpl_cap_nhat_luc=meta.vbpl_cap_nhat_luc,
        crawl_luc=parse_iso_datetime(raw_meta.get("fetched_at")),
    )

    with conn.transaction():
        van_ban_id = conn.execute(UPSERT_VAN_BAN, van_ban_params).fetchone()[0]
        conn.execute("DELETE FROM dieu_khoan WHERE van_ban_id = %s", (van_ban_id,))   # chunks are deleted via CASCADE
        dieu_rows, chunk_rows = build_rows(van_ban_id, sd.vbpl_id, parsed, ten_ngan, meta.tinh_trang, sd, effects,
                                           settings.chunk_max_tokens)
        with conn.cursor() as cur:
            cur.executemany(INSERT_DIEU_KHOAN, [{**r, "cau_truc": Jsonb(r["cau_truc"])} for r in dieu_rows])
            cur.executemany(INSERT_CHUNK, chunk_rows)

    return DocLoadResult(sd.vbpl_id, len(dieu_rows), len(chunk_rows), len(parsed.warnings))


# ---------------------------------------------------------------------------------------------
# Loading relations
# ---------------------------------------------------------------------------------------------

def _stub_params(vid: str, by_id) -> dict[str, Any]:
    """Parameters for the stub UPSERT of an out-of-scope document, taken from HF metadata. If it is not in HF, every column is NULL."""
    if vid not in by_id.index:
        return dict(vbpl_id=vid, so_hieu=None, ten=None, loai=None, loai_goc=None, co_quan_ban_hanh=None,
                    ngay_ban_hanh=None, ngay_hieu_luc=None, ngay_het_hieu_luc=None,
                    tinh_trang="chua_xac_dinh", tinh_trang_goc=None)
    r = by_id.loc[vid]
    loai_goc = none_if_blank(r["loai_van_ban"])
    ten_tt = none_if_blank(r["tinh_trang_hieu_luc"])
    return dict(
        vbpl_id=vid, so_hieu=none_if_blank(r["so_ky_hieu"]), ten=none_if_blank(r["title"]),
        loai=normalize_doc_type(loai_goc), loai_goc=loai_goc, co_quan_ban_hanh=none_if_blank(r["co_quan_ban_hanh"]),
        ngay_ban_hanh=parse_vn_date(none_if_blank(r["ngay_ban_hanh"])),
        ngay_hieu_luc=parse_vn_date(none_if_blank(r["ngay_co_hieu_luc"])),
        ngay_het_hieu_luc=parse_vn_date(none_if_blank(r["ngay_het_hieu_luc"])),
        tinh_trang=normalize_status(None, ten_tt), tinh_trang_goc=ten_tt,
    )


def _manual_edges(scope: Scope) -> dict[tuple[str, str, str], dict[str, Any]]:
    """Group [[tac_dong_dieu]] entries by (effect-source document, affected document, type): merge the Điều and the notes."""
    gom: dict[tuple[str, str, str], dict[str, Any]] = {}
    for t in scope.tac_dong_dieu:
        item = gom.setdefault((t.van_ban_tac_dong, t.van_ban_bi_tac_dong, t.loai_quan_he),
                              {"dieu": [], "ghi_chu": []})
        item["dieu"] += [d for d in t.dieu if d not in item["dieu"]]
        if t.ghi_chu and t.ghi_chu not in item["ghi_chu"]:
            item["ghi_chu"].append(t.ghi_chu)
    return gom


def load_relations(conn: psycopg.Connection, settings: Settings, scope: Scope) -> RelationLoadResult:
    """Load the relation edges of the scope. Delete the old hf/thu_cong edges with an endpoint in scope, then re-insert them (idempotent)."""
    rels = load_relationships(settings)
    meta = load_metadata(settings)

    collapsed = collapse(edges_touching(rels, scope.ids))
    kept: dict[tuple[str, str, str], list[str]] = {}
    bo: dict[str, int] = defaultdict(int)
    for (nguon, dich, loai), nhan in collapsed.items():
        if (nguon in scope.ids and dich in scope.ids) or loai in KEEP_EXTERNAL_TYPES:
            kept[(nguon, dich, loai)] = nhan
        else:
            bo[loai] += 1

    manual = _manual_edges(scope)
    needed = ({x for k in kept for x in k[:2]} | set(scope.ids)
              | {k[0] for k in manual} | {k[1] for k in manual})
    stubs = sorted(needed - set(scope.ids))
    by_id = meta.drop_duplicates("id").set_index("id")

    result = RelationLoadResult(bo_theo_loai=dict(sorted(bo.items())), stub=len(stubs))
    hf_count: dict[str, int] = defaultdict(int)

    with conn.transaction():
        with conn.cursor() as cur:
            for vid in stubs:
                cur.execute(UPSERT_STUB, _stub_params(vid, by_id))
            id_map = dict(cur.execute("SELECT vbpl_id, id FROM van_ban WHERE vbpl_id = ANY(%s)",
                                      (sorted(needed),)).fetchall())
            thieu = sorted(v for v in scope.ids if v not in id_map)
            if thieu:
                raise LoadError(f"documents in scope not yet in DB: {thieu}; run `load` first")

            db_ids = [id_map[v] for v in scope.ids]
            cur.execute("DELETE FROM quan_he_van_ban WHERE nguon_du_lieu IN ('hf_relationships','thu_cong') "
                        "AND (nguon_id = ANY(%s) OR dich_id = ANY(%s))", (db_ids, db_ids))

            for (nguon, dich, loai), nhan in sorted(kept.items()):
                cur.execute(INSERT_QUAN_HE, dict(
                    nguon_id=id_map[nguon], dich_id=id_map[dich], loai=loai, nhan_goc=nhan, pham_vi=None,
                    nguon_du_lieu="hf_relationships", da_xac_minh=False, ghi_chu=None))
                hf_count[loai] += 1

            for (nguon, dich, loai), item in sorted(manual.items()):
                pham_vi = nfc(", ".join(f"Điều {d}" for d in item["dieu"]))
                cur.execute(INSERT_QUAN_HE, dict(
                    nguon_id=id_map[nguon], dich_id=id_map[dich], loai=loai, nhan_goc=[], pham_vi=pham_vi,
                    nguon_du_lieu="thu_cong", da_xac_minh=True,
                    ghi_chu=nfc("; ".join(item["ghi_chu"])) or None))

            # The edge's effective date comes from the effect-source document, if the edge has no date yet
            cur.execute("UPDATE quan_he_van_ban q SET ngay_hieu_luc = v.ngay_hieu_luc FROM van_ban v "
                        "WHERE v.id = q.nguon_id AND q.ngay_hieu_luc IS NULL")

    result.hf_theo_loai = dict(sorted(hf_count.items()))
    result.thu_cong = len(manual)
    return result
