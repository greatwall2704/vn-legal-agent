"""Citation code table built from `dieu_khoan.cau_truc` (spec web-v1 §5.2).

Coding rules:
- Each clause (khoản) gets the code `N{k}`, and each point (điểm) inside a clause gets `N{k}{letter}`.
- An Article (Điều) without clauses gets one code `N{k}` for the whole Article.
- `k` increases continuously across the whole context, in the order of the input Articles (rerank order).
- The `mo_dau` (introductory text) of an Article that has clauses gets no code.

The model cites only by code. The `api` turns codes into readable labels before sending them to the browser.
All Vietnamese strings go through `nfc()` before being matched or used in labels.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field, replace

from app.retrieval.types import Chunk

# Code written by the user or the model: N, clause number, and (optional) one point letter, including "đ".
_MA_RE = re.compile(r"[Nn](\d+)([^\W\d_]?)")


def nfc(text: str) -> str:
    """Normalise Unicode to NFC (the project convention for Vietnamese text)."""
    return unicodedata.normalize("NFC", text)


def nhan_dieu(a: ArticleCtx) -> str:
    """Short label of an Article for the UI, for example "Điều 8, Luật Hôn nhân và gia đình 2014"."""
    ten = a.ten_ngan if a.ten_ngan.strip() else a.so_hieu
    return f"Điều {nfc(a.dieu_so)}, {nfc(ten)}"


def with_scores(articles: list[ArticleCtx], chunks: list[Chunk]) -> list[ArticleCtx]:
    """Copy each Article with the scores of its first chunk. `chunks` are sorted by descending score."""
    first_chunk: dict[str, Chunk] = {}
    for c in chunks:
        first_chunk.setdefault(c.dieu_khoan_id, c)
    return [
        replace(
            a,
            diem_rerank=first_chunk[a.dieu_khoan_id].score_rerank,
            diem_tim=first_chunk[a.dieu_khoan_id].score_retrieval,
        )
        for a in articles
    ]


def article_items(articles: list[ArticleCtx]) -> list[dict]:
    """Per-Article entries sent to the browser in the `dieu` SSE event."""
    return [
        {
            "dieu_khoan_id": a.dieu_khoan_id,
            "nhan": nhan_dieu(a),
            "tieu_de": a.tieu_de,
            "tinh_trang": a.tinh_trang,
            "diem_rerank": a.diem_rerank,
            "diem_tim": a.diem_tim,
        }
        for a in articles
    ]


def clean_effect_note(text: str | None) -> str | None:
    """`ghi_chu_hieu_luc` without its internal "sua_doi bởi vbpl N." prefix and "Chủ dự án xác nhận..." suffix."""
    if not text:
        return text
    return re.sub(r"^\w+ bởi vbpl \d+\.\s*|\.?\s*Chủ dự án.*$", "", nfc(text))


@dataclass(frozen=True)
class ArticleCtx:
    """One Article (Điều) loaded from the DB, after rerank and grouping by Article."""

    dieu_khoan_id: str
    so_hieu: str
    ten_ngan: str
    dieu_so: str
    tieu_de: str
    noi_dung: str
    cau_truc: dict
    tinh_trang: str
    ghi_chu_hieu_luc: str | None
    trich_dan: str
    nguon_url: str | None
    diem_rerank: float | None = None
    diem_tim: float | None = None


@dataclass(frozen=True)
class CodeRef:
    """One entry in the code table: an Article (Điều), a clause (khoản) or a point (điểm)."""

    dieu_khoan_id: str
    dieu_so: str
    ten_ngan: str
    khoan: str | None = None
    diem: str | None = None
    code: str | None = None
    # Abbreviated name of the document shown on the citation card ("TTLT 01/2016"). None for Luật/Bộ luật (D-21).
    viet_tat: str | None = None

    def label(self, with_doc: bool = True) -> str:
        """Display label, for example "điểm a khoản 1 Điều 8, Luật Hôn nhân và gia đình 2014" (point a of clause 1 of Article 8, Law on Marriage and Family 2014)."""
        if self.diem is not None:
            nhan = f"điểm {self.diem} khoản {self.khoan} Điều {self.dieu_so}"
        elif self.khoan is not None:
            nhan = f"khoản {self.khoan} Điều {self.dieu_so}"
        else:
            nhan = f"Điều {self.dieu_so}"
        if with_doc:
            return f"{nhan}, {self.ten_ngan}"
        return nhan

    def to_public(self) -> dict[str, str | None]:
        """Form sent to the browser. The raw `code` is not included."""
        return {
            "nhan": self.label(),
            "nhan_ngan": self.label(with_doc=False),
            "ten_viet_tat": self.viet_tat,
            "dieu_khoan_id": self.dieu_khoan_id,
            "khoan": self.khoan,
            "diem": self.diem,
        }


@dataclass
class CodeTable:
    """Code table for one question. The insertion order of `entries` is the code order in the context."""

    entries: dict[str, CodeRef] = field(default_factory=dict)
    articles: list[ArticleCtx] = field(default_factory=list)

    def lookup(self, code: str) -> CodeRef | None:
        """Look up a code. Accepts upper/lower case and leading zeros (`n1A` → `N1a`, `N01` → `N1`)."""
        m = _MA_RE.fullmatch(nfc(code).strip())
        if m is None:
            return None
        key = f"N{int(m.group(1))}{m.group(2).lower()}"
        return self.entries.get(key)

    def find_article(self, dieu_so: str) -> list[ArticleCtx]:
        """Articles in the context whose Article number matches, case-insensitive."""
        key = nfc(dieu_so).strip().casefold()
        return [a for a in self.articles if nfc(a.dieu_so).casefold() == key]

    def ref_for(self, art: ArticleCtx, khoan: str | None, diem: str | None) -> CodeRef | None:
        """Entry matching (Article, clause, point) if the structure really exists, otherwise None.

        `khoan=None` returns the Article-level entry. An Article with clauses has no code at this level.
        An Article without clauses returns exactly the entry whose code covers the whole Article.
        """
        dieu_khoan_id = art.dieu_khoan_id
        if khoan is None:
            if diem is not None:
                return None
            if _khoan_cua(art):
                return CodeRef(
                    dieu_khoan_id, nfc(art.dieu_so), _ten_hien_thi(art), viet_tat=viet_tat(art.so_hieu)
                )
            return self._tim_ref(dieu_khoan_id, None, None)
        return self._tim_ref(dieu_khoan_id, nfc(khoan), nfc(diem) if diem is not None else None)

    def _tim_ref(self, dieu_khoan_id: str, khoan: str | None, diem: str | None) -> CodeRef | None:
        for ref in self.entries.values():
            if ref.dieu_khoan_id == dieu_khoan_id and ref.khoan == khoan and ref.diem == diem:
                return ref
        return None


def _khoan_cua(art: ArticleCtx) -> list[dict]:
    """List of clauses of an Article, empty if the Article has no clauses."""
    return list(art.cau_truc.get("khoan") or [])


def _ten_hien_thi(art: ArticleCtx) -> str:
    """Document name shown in the label. Uses the document number (số hiệu) when `ten_ngan` is empty in the DB."""
    return nfc(art.ten_ngan) if art.ten_ngan.strip() else nfc(art.so_hieu)


# Document number formats "126/2014/NĐ-CP", "01/2016/TTLT-TANDTC-...", "52/2014/QH13": number, year, type code.
_SO_HIEU_RE = re.compile(r"(\d+)/(\d{4})/([^\W\d_]+)")


def viet_tat(so_hieu: str) -> str | None:
    """Abbreviated name for the citation card (D-21): "NĐ 126/2014", "TTLT 01/2016", "TT 34/2017".

    Luật and Bộ luật (type codes starting with "QH") return None: the card only shows "khoản 1 Điều 8".
    A document number that does not match the pattern is used as-is, so that non-Luật documents always have a name on the card.
    """
    s = nfc(so_hieu).strip()
    m = _SO_HIEU_RE.match(s)
    if m is None:
        return s or None
    loai = m.group(3)
    if loai.startswith("QH"):
        return None
    return f"{loai} {m.group(1)}/{m.group(2)}"


def build_code_table(articles: list[ArticleCtx]) -> CodeTable:
    """Assign codes continuously across all Articles, in input order."""
    entries: dict[str, CodeRef] = {}
    k = 0
    for art in articles:
        ten = _ten_hien_thi(art)
        vt = viet_tat(art.so_hieu)
        dieu_so = nfc(art.dieu_so)
        khoans = _khoan_cua(art)
        if not khoans:
            k += 1
            ma = f"N{k}"
            entries[ma] = CodeRef(art.dieu_khoan_id, dieu_so, ten, None, None, ma, vt)
            continue
        for khoan in khoans:
            k += 1
            so_khoan = nfc(str(khoan["so"]))
            ma = f"N{k}"
            entries[ma] = CodeRef(art.dieu_khoan_id, dieu_so, ten, so_khoan, None, ma, vt)
            for diem in khoan.get("diem") or []:
                chu = nfc(str(diem["so"])).lower()
                ma_diem = f"N{k}{chu}"
                entries[ma_diem] = CodeRef(art.dieu_khoan_id, dieu_so, ten, so_khoan, chu, ma_diem, vt)
    return CodeTable(entries=entries, articles=list(articles))


def build_context(table: CodeTable) -> str:
    """Context given to the model. One block per Article; each clause and point starts its line with its code."""
    blocks: list[str] = []
    for i, art in enumerate(table.articles, start=1):
        ten = _ten_hien_thi(art)
        tieu_de = nfc(art.tieu_de)
        dong: list[str] = [f"Nguồn {i}: {tieu_de} ({ten}) — tình trạng: {art.tinh_trang}"]
        if art.tinh_trang == "da_sua_doi":
            dong.append("Điều này đã được sửa đổi, bổ sung; nội dung dưới đây là nguyên văn gốc.")
            if art.ghi_chu_hieu_luc:
                # The original text is outdated where amended, so give the model the amendment itself.
                dong.append(
                    f"Nội dung sửa đổi: {clean_effect_note(art.ghi_chu_hieu_luc)}. Khi trả lời, áp dụng nội dung sửa đổi này thay cho phần "
                    "nguyên văn tương ứng; không dùng phần đã bị bãi bỏ hoặc thay thế."
                )

        khoans = _khoan_cua(art)
        if not khoans:
            # Drop the first line of noi_dung, because it is the Article heading.
            ma = table.ref_for(art, None, None)
            than = nfc(art.noi_dung).split("\n")[1:]
            noi = "\n".join(d for d in than if d.strip())
            dong.append(f"[{ma.code}] {noi}")
        else:
            for mo in art.cau_truc.get("mo_dau") or []:
                if nfc(mo).strip():
                    dong.append(nfc(mo).strip())
            for khoan in khoans:
                so_khoan = nfc(str(khoan["so"]))
                ma = table.ref_for(art, so_khoan, None)
                diems = khoan.get("diem") or []
                noi_diem = {nfc(d["noi_dung"]).strip() for d in diems}
                # A line that is verbatim identical to a point is not repeated in the clause line.
                dong_khoan = [
                    d for d in nfc(khoan["noi_dung"]).split("\n")
                    if d.strip() and d.strip() not in noi_diem
                ]
                dong.append(f"[{ma.code}] " + "\n".join(dong_khoan))
                for d in diems:
                    ma_diem = table.ref_for(art, so_khoan, nfc(str(d["so"])).lower())
                    dong.append(f"[{ma_diem.code}] {nfc(d['noi_dung']).strip()}")
        blocks.append("\n".join(dong))
    return "\n\n".join(blocks)
