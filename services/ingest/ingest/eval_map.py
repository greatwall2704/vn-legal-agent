"""Map the labels of the sources (Zalo, ALQAC, PBGDPL) to Điều in our own `dieu_khoan` (P2.4, B4.2).

Citations taken from the answer text (PBGDPL) are only SUGGESTIONS. Every item goes through the review file for the project owner to confirm.
"""
from __future__ import annotations

import difflib
import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ingest.textnorm import compact, nfc, slugify

if TYPE_CHECKING:  # avoid an import cycle: eval_sources imports so_hieu_key from this module
    from ingest.eval_sources import RawQuestion


def so_hieu_key(s: str) -> str:
    """'52/2014/qh13', '126/2014/nđ-cp', '126/2014/NĐ-CP' -> cùng một khóa."""
    return re.sub(r"\s+", "", nfc(s).lower().replace("đ", "d"))


# Law name -> document number, ONLY used when the source writes the name instead of the number (added after eval-probe; always flagged for review)
LAW_ALIASES: dict[str, str] = {slugify("Luật Hôn nhân và gia đình 2014"): "52/2014/QH13"}

DOC_PATTERNS: dict[str, re.Pattern[str]] = {
    # The word "và" may be missing: "Luật Hôn nhân gia đình (năm) 2014" (a suggestion; project owner to check)
    "52/2014/QH13": re.compile(r"52/2014/QH13|Luật\s+Hôn\s+nhân\s+(?:và\s+)?gia\s+đình\s+(?:năm\s+)?2014", re.I),
    "126/2014/NĐ-CP": re.compile(r"126/2014/NĐ-CP", re.I),
    "01/2016/TTLT-TANDTC-VKSNDTC-BTP": re.compile(r"01/2016/TTLT-TANDTC-VKSNDTC-BTP", re.I),
}
HNGD_NO_YEAR_RE = re.compile(r"Luật\s+Hôn\s+nhân\s+và\s+gia\s+đình(?!\s+(?:năm\s+)?(?:2014|2000)|\s+số)", re.I)
OLD_LAW_RE = re.compile(r"22/2000/QH10|Luật\s+Hôn\s+nhân\s+(?:và\s+)?gia\s+đình\s+(?:năm\s+)?2000", re.I)
# Context-based inference (task 2b): a Điều right before "Luật này" / "Luật cũng" / "của Luật" (no law name)
SELF_LAW_AFTER_RE = re.compile(r"\s*(?:Luật\s+(?:này|cũng)\b|của\s+Luật(?:\s+(?:này|cũng)\b)?(?=\s*[.,;:)!?]))", re.I)
PAREN_BEFORE_RE = re.compile(r"\(\s*$")     # "(" right before a Điều
PAREN_AFTER_RE = re.compile(r"\s*\)")        # ")" right after a Điều
OTHER_DOC_RE = re.compile(r"Bộ luật|Luật|Nghị định|Thông tư|Nghị quyết|Quyết định|Pháp lệnh")  # CASE-SENSITIVE ("pháp luật" does not match)
ART_RE = re.compile(r"(?:khoản\s+(\d+[a-zđ]?)\s+)?(?:các\s+)?Điều\s+(\d+[a-zđ]?(?:\s*(?:,|và)\s*\d+[a-zđ]?)*)", re.I)
CLAUSE_SPLIT_RE = re.compile(r"(?<=[.;:!?])\s+|\n+")
# Signs of UTF-8 misread as cp1252/latin-1 (e.g. "Ä‘" for "đ", "áº¡" for "ạ", "Ã¡" for "á").
# Fixed 27/11/2026 (architect): the old "Ã." pattern wrongly matched the valid uppercase "XÃ HỘI" and "ĐÃ". The second UTF-8 byte lies in
# 0x80–0xBF; when decoded wrongly it becomes U+0080–U+00BF (latin-1) or the cp1252 characters at 0x80–0x9F ("‘’“”•–—…™š›œŸ"...).
_CP1252_HI = "€‚ƒ„…†‡ˆ‰Š‹ŒŽ‘’“”•–—˜™š›œžŸ"
MOJIBAKE_RE = re.compile(rf"[ÃÄÆ][\u0080-¿{_CP1252_HI}]|á[»º]")
# Another document ("Nghị định", "Thông tư liên tịch"...) right before a document number in scope ("Nghị định số 126/2014/NĐ-CP")
# is part of that same citation, not a different document. Maximum gap (characters) from the end of the type name to the number:
OTHER_DOC_PREFIX_GAP = 20
SIM_KHOP, SIM_LECH = 0.90, 0.60   # >= 0.90 match; 0.60–0.90 "lech_noi_dung" (review); < 0.60 "khac_phien_ban" (dropped). The executor must NOT change this
NGUONG_CAU_HOI_DAI = 350          # word count; above this threshold the flag cau_hoi_dai is set
NGUONG_TRA_CUU_PBGDPL = 60        # word count; PBGDPL questions of at most 60 words are tra_cuu, longer ones are tinh_huong


@dataclass(frozen=True)
class Citation:
    so_hieu: str
    dieu: str
    khoan: str | None
    vi_tri: str        # "truoc" (Điều before the document name) | "sau" (after, less reliable) | "khong_nam" (law without a year)
                       # | "suy_luan" (inferred from the context of the whole answer, always needs review)


def extract_citations(answer: str, allow_no_year: bool = False) -> list[Citation]:
    """SUGGESTED legal bases from a state agency's answer. Not a conclusion: project owner to review."""
    full = nfc(answer)
    # Task 2b: only infer from context when the answer mentions the HN&GĐ 2014 law and does not mention the 2000 law
    ngu_canh_2014 = bool(DOC_PATTERNS["52/2014/QH13"].search(full)) and not OLD_LAW_RE.search(full)
    out: list[Citation] = []
    for clause in CLAUSE_SPLIT_RE.split(full):
        docs: list[tuple[int, int, str, str]] = []           # (start, end, so_hieu, vi_tri_flag)
        for so, rx in DOC_PATTERNS.items():
            docs += [(m.start(), m.end(), so, "") for m in rx.finditer(clause)]
        if allow_no_year or ngu_canh_2014:
            fl_no_year = "suy_luan" if ngu_canh_2014 else "khong_nam"
            docs += [(m.start(), m.end(), "52/2014/QH13", fl_no_year) for m in HNGD_NO_YEAR_RE.finditer(clause)
                     if not any(s <= m.start() < e for s, e, _, _ in docs)]
        events: list[tuple[int, str, object]] = [(s, "doc", (so, fl)) for s, e, so, fl in docs]
        for m in OTHER_DOC_RE.finditer(clause):              # other document: cut the pending chain of Điều
            if any(m.start() < e and s < m.end() for s, e, _, _ in docs):
                continue
            if any(m.end() <= s <= m.end() + OTHER_DOC_PREFIX_GAP for s, _, _, _ in docs):
                continue                                     # "Nghị định số 126/2014/NĐ-CP": prefix of the document number
            events.append((m.start(), "other", None))
        for m in ART_RE.finditer(clause):
            events.append((m.start(), "art", (re.findall(r"\d+[a-zđ]?", m.group(2)), m.group(1))))
        events.sort(key=lambda x: x[0])
        pending: list[tuple[list[str], str | None]] = []
        for _, kind, val in events:
            if kind == "art":
                pending.append(val)  # type: ignore[arg-type]
            elif kind == "other":
                pending = []
            else:
                so, fl = val  # type: ignore[misc]
                for nums, kh in pending:
                    out += [Citation(so, n.lower(), kh if i == 0 else None, fl or "truoc") for i, n in enumerate(nums)]
                pending = []
        uniq_docs = {so for _, _, so, _ in docs}
        if pending and len(uniq_docs) == 1:                   # pending Điều with a single document, e.g. "Luật ... 2014 quy định tại Điều 81"
            so = next(iter(uniq_docs))
            vt = "suy_luan" if any(fl == "suy_luan" for *_, fl in docs) else "sau"
            out += [Citation(so, n.lower(), kh if i == 0 else None, vt) for nums, kh in pending for i, n in enumerate(nums)]
        if ngu_canh_2014:                                     # task 2b: a standalone Điều, not tied to another law name
            has_other = any(kind == "other" for _, kind, _ in events)
            for m in ART_RE.finditer(clause):
                tu_ngoac = bool(PAREN_BEFORE_RE.search(clause[:m.start()]) and PAREN_AFTER_RE.match(clause[m.end():]))
                if not (SELF_LAW_AFTER_RE.match(clause[m.end():]) or (tu_ngoac and not has_other)):
                    continue
                nums = re.findall(r"\d+[a-zđ]?", m.group(2))
                out += [Citation("52/2014/QH13", n.lower(), m.group(1) if i == 0 else None, "suy_luan")
                        for i, n in enumerate(nums)]
    seen, res = set(), []
    for c in out:
        if (c.so_hieu, c.dieu) not in seen:
            seen.add((c.so_hieu, c.dieu))
            res.append(c)
    return res


def text_similarity(a: str, b: str, cap: int = 3000) -> float:
    a, b = compact(a).lower()[:cap], compact(b).lower()[:cap]
    if not a or not b:
        return 0.0
    return difflib.SequenceMatcher(None, a, b, autojunk=False).ratio()


@dataclass(frozen=True)
class ArticleRef:
    """One Điều in the DB (dieu_khoan), fetched in full for mapping and checking."""
    dieu_khoan_id: str
    tinh_trang: str
    noi_dung: str
    trich_dan: str


@dataclass(frozen=True)
class ArticleIndex:
    linh_vuc: str
    articles: dict[tuple[str, str], ArticleRef]    # (so_hieu, dieu_so) -> ArticleRef
    key_to_so_hieu: dict[str, str]                 # so_hieu_key -> so_hieu of the in-scope document


def load_article_index(conn, linh_vuc: str) -> ArticleIndex:
    """Read every Điều (occurrence 1) of the in-scope documents in the field. Read only; does not write to DB."""
    rows = conn.execute(
        "SELECT v.so_hieu, d.dieu_so, d.id::text, d.tinh_trang, d.noi_dung, d.trich_dan "
        "FROM dieu_khoan d JOIN van_ban v ON v.id = d.van_ban_id "
        "WHERE v.trong_pham_vi AND d.lan_xuat_hien = 1 AND %s = ANY(v.linh_vuc)",
        (linh_vuc,),
    ).fetchall()
    articles = {(so, dieu): ArticleRef(did, tt, nd, td) for so, dieu, did, tt, nd, td in rows}
    # In-scope documents (including those with no Điều yet), to identify the document number correctly
    so_rows = conn.execute(
        "SELECT so_hieu FROM van_ban WHERE trong_pham_vi AND %s = ANY(linh_vuc)", (linh_vuc,)
    ).fetchall()
    key_to_so = {so_hieu_key(so): so for (so,) in so_rows if so}
    return ArticleIndex(linh_vuc=linh_vuc, articles=articles, key_to_so_hieu=key_to_so)


@dataclass
class Candidate:
    """One question after mapping. The fields match one row in hngd-review.jsonl."""
    cid: str
    source: str
    ids: list[str]
    dataset: str
    revision: str
    license: str
    url: str | None
    split: str | None
    cau_hoi: str
    loai: str                    # question type: tra_cuu | tinh_huong
    do_kho: str
    trang_thai: str              # loai | can_kiem | tu_dong_nhan | (khong_con, do merge)
    co: list[str] = field(default_factory=list)          # review flags
    mau_kiem: bool = False
    can_cu: list[dict] = field(default_factory=list)     # {so_hieu, dieu, khoan, tinh_trang, do_khop}
    ly_do_bo: list[str] = field(default_factory=list)
    n_nhan_pvi: int = 0          # number of labels pointing to in-scope documents (before filtering Điều)
    nhan_nguon: list[str] = field(default_factory=list)  # original labels/citations so the reviewer can compare
    doan_nguon: str = ""         # source passage shown in the md
    quyet_dinh: str | None = None
    ghi_chu: str = ""


def _body(noi_dung: str) -> str:
    """Remove the heading line (the first line of noi_dung is the Điều heading)."""
    return "\n".join(noi_dung.split("\n")[1:])


def _resolve_so_hieu(law: str, idx: ArticleIndex, flags: list[str]) -> str | None:
    """Convert the law_id label into an in-scope document number. Return None if it is not in scope."""
    so = idx.key_to_so_hieu.get(so_hieu_key(law))
    if so is not None:
        return so
    alias = LAW_ALIASES.get(slugify(law))
    if alias is not None:
        so = idx.key_to_so_hieu.get(so_hieu_key(alias))
        if so is not None:
            flags.append("ten_luat_khong_so_hieu")
            return so
    return None


def _nguon_url(rq: "RawQuestion", repo: str, revision: str) -> str | None:
    if rq.source == "pbgdpl":
        return rq.extra.get("source_url")
    return f"https://huggingface.co/datasets/{repo}/tree/{revision}"


def map_question(rq: "RawQuestion", idx: ArticleIndex, pbgdpl_no_year: bool) -> Candidate:
    """Map one raw question to a Candidate. Pure function: does not read the DB and does not write files."""
    from ingest.eval_sources import SOURCES  # local import: eval_sources imports this module at the top of its file

    meta = SOURCES[rq.source]
    cau_hoi = nfc(rq.text)
    flags: list[str] = []
    ly_do_bo: list[str] = []
    nhan_nguon: list[str] = []
    doan_nguon = ""
    article_text: dict[str, str] = rq.extra.get("article_text", {})

    # 1. Get the raw list of labels (law, dieu, khoan, vi_tri). PBGDPL: citations from the answer
    raw: list[tuple[str, str, str | None, str | None]] = []
    if rq.source == "pbgdpl":
        answer = nfc(rq.extra.get("answer_text", ""))
        cites = extract_citations(answer, allow_no_year=pbgdpl_no_year)
        for c in cites:
            raw.append((c.so_hieu, c.dieu, c.khoan, c.vi_tri))
            nhan_nguon.append(f"{c.so_hieu} Điều {c.dieu}" + (f" khoản {c.khoan}" if c.khoan else "")
                              + f" [{c.vi_tri}]")
        if cites:
            m = re.search(rf"Điều\s+{re.escape(cites[0].dieu)}\b", answer, re.I)
            pos = m.start() if m else 0
            doan_nguon = answer[max(0, pos - 300): pos + 300]
        if OLD_LAW_RE.search(answer) and not DOC_PATTERNS["52/2014/QH13"].search(answer):
            flags.append("luat_cu_2000")
        if any(c.vi_tri == "sau" for c in cites):
            flags.append("gan_sau")
        if any(c.vi_tri == "suy_luan" for c in cites):       # task 2c: inferred from context, suggestion only
            flags.append("suy_luan")
        if any(c.vi_tri == "khong_nam" for c in cites):
            flags.append("khong_ro_nam_luat")
        date_sent = str(rq.extra.get("date_sent") or "")
        if date_sent and date_sent < "2015-01-01":
            flags.append("truoc_hieu_luc_2014")
        if MOJIBAKE_RE.search(answer):
            flags.append("mojibake")
    else:
        for lb in rq.labels:
            raw.append((lb.law_id, lb.dieu, lb.khoan, None))
            nhan_nguon.append(f"{lb.law_id} Điều {lb.dieu}" + (f" khoản {lb.khoan}" if lb.khoan else ""))
        if rq.labels:
            first = rq.labels[0]
            doan_nguon = article_text.get(f"{first.law_id}+{first.dieu}", "")

    if MOJIBAKE_RE.search(cau_hoi):
        flags.append("mojibake")
    if len(cau_hoi.split()) > NGUONG_CAU_HOI_DAI:
        flags.append("cau_hoi_dai")

    # 2. Map each label
    kept: list[dict] = []
    dropped = 0
    n_pvi = 0
    for law, dieu, khoan, vi_tri in raw:
        label_flags: list[str] = []
        so = _resolve_so_hieu(law, idx, label_flags)
        flags.extend(label_flags)
        if so is None:
            dropped += 1
            ly_do_bo.append(f"ngoai_pham_vi:{law}")
            continue
        n_pvi += 1
        ref = idx.articles.get((so, dieu))
        if ref is None:
            dropped += 1
            ly_do_bo.append(f"khong_thay_dieu:{so} Điều {dieu}")
            continue
        if ref.tinh_trang == "het_hieu_luc":
            dropped += 1
            ly_do_bo.append(f"het_hieu_luc:{so} Điều {dieu}")
            continue
        if ref.tinh_trang not in ("con_hieu_luc", "da_sua_doi", "chua_xac_dinh"):
            dropped += 1
            ly_do_bo.append(f"tinh_trang_khong_dung:{so} Điều {dieu} ({ref.tinh_trang})")
            continue
        do_khop: float | None = None
        src_text = article_text.get(f"{law}+{dieu}")
        if src_text:
            sim = text_similarity(src_text, _body(ref.noi_dung))
            do_khop = round(sim, 3)
            if sim < SIM_LECH:
                dropped += 1
                ly_do_bo.append(f"khac_phien_ban:{so} Điều {dieu} ({do_khop})")
                flags.append("khac_phien_ban")
                continue
            if sim < SIM_KHOP:
                flags.append("lech_noi_dung")
        if ref.tinh_trang == "chua_xac_dinh":
            flags.append("chua_xac_dinh")
        if ref.tinh_trang == "da_sua_doi":
            flags.append("da_sua_doi")
        entry = {"so_hieu": so, "dieu": dieu, "khoan": khoan, "tinh_trang": ref.tinh_trang, "do_khop": do_khop}
        if vi_tri and vi_tri != "truoc":
            entry["vi_tri"] = vi_tri
        kept.append(entry)

    if dropped and kept:
        flags.append("mot_phan_ngoai_pham_vi")

    # 3. Status
    # Zalo/ALQAC: khac_phien_ban is only grounds for dropping when it is the only label (plan B4.2)
    loai_flags = {"luat_cu_2000", "truoc_hieu_luc_2014", "mojibake"}
    if rq.source != "pbgdpl" and len(raw) == 1 and "khac_phien_ban" in flags:
        loai_flags.add("khac_phien_ban")
    if not kept:
        ly_do_bo.append("khong_con_can_cu")
        trang_thai = "loai"
    elif loai_flags.intersection(flags):
        trang_thai = "loai"
    elif flags:
        trang_thai = "can_kiem"
    else:
        trang_thai = "tu_dong_nhan"

    # 4. Type and difficulty
    if rq.source == "pbgdpl":
        loai = "tra_cuu" if len(cau_hoi.split()) <= NGUONG_TRA_CUU_PBGDPL else "tinh_huong"
        do_kho = "kho" if len(kept) > 1 else "trung_binh"
    elif rq.source == "alqac":
        loai, do_kho = "tra_cuu", "de"
    else:
        loai, do_kho = "tra_cuu", "trung_binh"

    return Candidate(
        cid=rq.cid, source=rq.source, ids=[rq.qid], dataset=meta["repo"], revision=meta["revision"],
        license=meta["license"], url=_nguon_url(rq, meta["repo"], meta["revision"]), split=rq.split,
        cau_hoi=cau_hoi, loai=loai, do_kho=do_kho, trang_thai=trang_thai,
        co=sorted(set(flags)), can_cu=kept, ly_do_bo=ly_do_bo, n_nhan_pvi=n_pvi,
        nhan_nguon=nhan_nguon, doan_nguon=doan_nguon,
    )
