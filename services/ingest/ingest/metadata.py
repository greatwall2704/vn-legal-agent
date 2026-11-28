"""Normalize document metadata taken from the vbpl.vn detail page (initialDoc and JSON-LD)."""
from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import date, datetime

from ingest.rsc import VbplPage
from ingest.textnorm import none_if_blank, nfc, slugify

# vbpl.vn effect-status codes (effStatus.code)
STATUS_BY_CODE = {"CHL": "con_hieu_luc", "HHL": "het_hieu_luc"}

# Status names (key: lowercase, NFC, single spaces)
STATUS_BY_NAME = {
    "còn hiệu lực": "con_hieu_luc",
    "hết hiệu lực": "het_hieu_luc",
    "hết hiệu lực toàn bộ": "het_hieu_luc",
    "hết hiệu lực một phần": "het_hieu_luc_mot_phan",
    "chưa có hiệu lực": "chua_co_hieu_luc",
    "ngưng hiệu lực": "ngung_hieu_luc",
    "ngưng hiệu lực toàn bộ": "ngung_hieu_luc",
    "ngưng hiệu lực một phần": "ngung_hieu_luc_mot_phan",
    "không còn phù hợp": "khong_con_phu_hop",
    "chưa xác định": "chua_xac_dinh",   # present in the HF dataset (3.205 documents)
}

# Document type names (key: lowercase, NFC)
DOC_TYPE_BY_NAME = {
    "hiến pháp": "hien_phap",
    "bộ luật": "bo_luat",
    "luật": "luat",
    "pháp lệnh": "phap_lenh",
    "lệnh": "lenh",
    "nghị quyết": "nghi_quyet",
    "nghị quyết liên tịch": "nghi_quyet_lien_tich",
    "nghị định": "nghi_dinh",
    "quyết định": "quyet_dinh",
    "thông tư": "thong_tu",
    "thông tư liên tịch": "ttlt",
    "chỉ thị": "chi_thi",
    "văn bản hợp nhất": "van_ban_hop_nhat",
}

# legislationLegalForce in JSON-LD (schema.org)
LEGAL_FORCE_TO_STATUS = {
    "InForce": "con_hieu_luc",
    "PartiallyInForce": "het_hieu_luc_mot_phan",
    "NotInForce": "het_hieu_luc",
}


def _lookup_key(s: str) -> str:
    """Lookup key: NFC, lowercase, collapsed whitespace."""
    return " ".join(nfc(s).split()).lower()


def normalize_status(code: str | None, name: str | None) -> str:
    """Map the effect status to an internal code. The HHL1P code (partially expired) takes priority."""
    code_u = (code or "").strip().upper()
    if code_u.startswith("HHL1P"):
        return "het_hieu_luc_mot_phan"
    if code_u in STATUS_BY_CODE:
        return STATUS_BY_CODE[code_u]
    if name:
        key = _lookup_key(name)
        if key in STATUS_BY_NAME:
            return STATUS_BY_NAME[key]
    if code_u or name:
        return "khac"
    return "chua_xac_dinh"


def normalize_doc_type(name: str | None) -> str | None:
    """Normalize the document type name; if it is not in the table, slugify it."""
    if not name:
        return None
    key = _lookup_key(name)
    return DOC_TYPE_BY_NAME.get(key) or slugify(name)


def parse_iso_date(s: str | None) -> date | None:
    """Take the 'yyyy-mm-dd' date part from an ISO string."""
    if not s:
        return None
    try:
        return date.fromisoformat(s[:10])
    except ValueError:
        return None


def parse_iso_datetime(s: str | None) -> datetime | None:
    if not s:
        return None
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def parse_vn_date(s: str | None) -> date | None:
    """Read a date in 'dd/mm/yyyy' form. Return None if the format is wrong."""
    if not s:
        return None
    try:
        return datetime.strptime(s.strip(), "%d/%m/%Y").date()
    except ValueError:
        return None


@dataclass(frozen=True)
class DocMeta:
    vbpl_id: str | None
    so_hieu: str | None
    ten: str | None
    loai: str | None
    loai_goc: str | None
    loai_ma: str | None
    co_quan_ban_hanh: str | None
    ngay_ban_hanh: date | None
    ngay_hieu_luc: date | None
    ngay_het_hieu_luc: date | None
    tinh_trang: str
    tinh_trang_goc: str | None
    tinh_trang_ten: str | None
    vbpl_cap_nhat_luc: datetime | None
    legal_force: str | None
    has_clause_relation: bool


def doc_meta_from_page(page: VbplPage) -> DocMeta:
    d = page.doc
    doc_type = d.get("docType") or {}
    eff_status = d.get("effStatus") or {}
    jsonld = page.jsonld or {}
    return DocMeta(
        vbpl_id=none_if_blank(d.get("id")),
        so_hieu=none_if_blank(d.get("docNum")),
        ten=none_if_blank(d.get("title")),
        loai=normalize_doc_type(none_if_blank(doc_type.get("name"))),
        loai_goc=none_if_blank(doc_type.get("name")),
        loai_ma=none_if_blank(doc_type.get("code")),
        co_quan_ban_hanh=none_if_blank(d.get("agencyName")),
        ngay_ban_hanh=parse_iso_date(d.get("issueDate")),
        ngay_hieu_luc=parse_iso_date(d.get("effFrom")),
        ngay_het_hieu_luc=parse_iso_date(d.get("effTo")),
        tinh_trang=normalize_status(none_if_blank(eff_status.get("code")), none_if_blank(eff_status.get("name"))),
        tinh_trang_goc=none_if_blank(eff_status.get("code")),
        tinh_trang_ten=none_if_blank(eff_status.get("name")),
        vbpl_cap_nhat_luc=parse_iso_datetime(d.get("updatedDate")),
        legal_force=none_if_blank(jsonld.get("legislationLegalForce")),
        has_clause_relation=bool(d.get("hasClauseRelation")),
    )
