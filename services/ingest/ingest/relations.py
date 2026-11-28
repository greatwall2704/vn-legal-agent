"""Normalize relations between documents (HF dataset) into directed edges: source (affecting) -> target (affected).

Convention: nguon = the affecting or newer document (amendment, guidance, based ON...), dich = the affected document.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

import pandas as pd

from ingest.textnorm import nfc

# original label -> (normalized type, whether the AFFECTING document is "doc" (=doc_id) or "other" (=other_doc_id))
# Convention: nguon = the affecting or newer document (amendment, guidance, based ON...), dich = the affected document.
# [XN] confirmed by real examples; [VD] inferred from examples; [GT] hypothesis — check with `ingest rel-labels`.
LABEL_MAP: dict[str, tuple[str, str]] = {
    "Thay thế": ("thay_the", "doc"),                                        # [XN] 36870 -> 6117
    "Quy định chi tiết, hướng dẫn thi hành": ("huong_dan", "doc"),          # [XN] 47412 -> 36870
    "Văn bản HD, QĐ chi tiết": ("huong_dan", "other"),                      # [XN] 36870 -> 47412
    "Văn bản quy định hết hiệu lực 1 phần": ("het_hieu_luc_mot_phan", "other"),  # [XN] 47412 -> 92897
    "Văn bản bổ sung": ("bo_sung", "other"),                                # [VD] 47412 -> 92897
    "Bãi bỏ": ("bai_bo", "doc"),                                            # [VD] 47412 -> 23101
    "Sửa đổi, bổ sung": ("sua_doi_bo_sung", "doc"),                         # [GT]
    "Văn bản sửa đổi": ("sua_doi", "other"),                                # [GT]
    "Văn bản được sửa đổi": ("sua_doi", "doc"),                             # [GT]
    "Văn bản được bổ sung": ("bo_sung", "doc"),                             # [GT]
    "Văn bản hết hiệu lực": ("het_hieu_luc", "doc"),                        # [GT]
    "Văn bản quy định hết hiệu lực": ("het_hieu_luc", "other"),             # [GT]
    "Văn bản bị hết hiệu lực 1 phần": ("het_hieu_luc_mot_phan", "doc"),     # [GT]
    "Văn bản được HD, QĐ chi tiết": ("huong_dan", "doc"),                   # [GT]
    "Hướng dẫn áp dụng": ("huong_dan_ap_dung", "doc"),                      # [GT]
    "Giải thích": ("giai_thich", "doc"),                                    # [GT]
    "Căn cứ": ("can_cu", "doc"),                                            # [GT] direction uncertain
    "Văn bản căn cứ": ("can_cu", "doc"),                                    # [GT] direction uncertain
    "Dẫn chiếu": ("dan_chieu", "doc"),                                      # [GT]
    "Văn bản dẫn chiếu": ("dan_chieu", "doc"),                              # [KN] rel-labels 27/11/2026: doc is newer in 195/197

    "Hợp nhất": ("hop_nhat", "doc"),                                        # [GT] direction uncertain
    "Đính chính": ("dinh_chinh", "doc"),                                    # [GT]
    "Tạm ngưng hiệu lực": ("tam_ngung", "doc"),                             # [GT]
    "Đình chỉ thi hành": ("dinh_chi", "doc"),                               # [GT]
    # Added after checkpoint 3A (27/11/2026). [KN] = checked by issue date; [TQ] = inferred from the naming pattern
    # of the "hết hiệu lực" group ("Văn bản X" -> other is the affecting document; "Văn bản bị X" -> doc is the affecting document).
    "Văn bản đình chỉ 1 phần": ("dinh_chi", "other"),                       # [KN] doc older in 18/18
    "Văn bản đình chỉ": ("dinh_chi", "other"),                              # [KN] doc older in 13/13
    "Văn bản bị đình chỉ 1 phần": ("dinh_chi", "doc"),                      # [TQ] 1 edge, no date
    "Văn bản bị đình chỉ": ("dinh_chi", "doc"),                             # [TQ] 1 edge, no date
    "Công bố": ("cong_bo", "doc"),                                          # [KN] 1 edge; no effect on legal validity
    "Văn bản liên quan khác": ("lien_quan", "doc"),                         # undirected
    "Bản dịch": ("ban_dich", "doc"),                                        # undirected
}
EFFECT_TYPES = frozenset({"sua_doi", "bo_sung", "sua_doi_bo_sung", "thay_the", "bai_bo", "het_hieu_luc",
                          "het_hieu_luc_mot_phan", "dinh_chinh", "tam_ngung", "dinh_chi"})
GUIDANCE_TYPES = frozenset({"huong_dan", "huong_dan_ap_dung", "giai_thich"})
UNDIRECTED_TYPES = frozenset({"lien_quan", "ban_dich", "khac"})
KEEP_EXTERNAL_TYPES = EFFECT_TYPES | GUIDANCE_TYPES | {"hop_nhat"}


def normalize_label(label) -> str:
    return " ".join(nfc(str(label)).split())


@dataclass(frozen=True)
class Edge:
    nguon: str
    dich: str
    loai: str
    nhan_goc: str


def normalize_edge(doc_id, other_doc_id, label) -> Edge:
    lab = normalize_label(label)
    loai, actor = LABEL_MAP.get(lab, ("khac", "doc"))
    if actor == "doc":
        return Edge(str(doc_id), str(other_doc_id), loai, lab)
    return Edge(str(other_doc_id), str(doc_id), loai, lab)


def edges_touching(rels: pd.DataFrame, ids) -> list[Edge]:
    ids = set(ids)
    sub = rels[rels["doc_id"].isin(ids) | rels["other_doc_id"].isin(ids)]
    return [normalize_edge(a, b, l) for a, b, l in sub[["doc_id", "other_doc_id", "relationship"]].itertuples(index=False, name=None) if a != b]


def collapse(edges) -> dict[tuple[str, str, str], list[str]]:
    g: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for e in edges:
        g[(e.nguon, e.dich, e.loai)].add(e.nhan_goc)
    return {k: sorted(v) for k, v in g.items()}


def label_report(rels: pd.DataFrame, meta: pd.DataFrame) -> pd.DataFrame:
    """Label check: for each label, count the pairs where the 'doc' document is newer / older than the 'other' document (by issue date).

    Conclusion is one of: CHƯA ÁNH XẠ (label not in LABEL_MAP), vô hướng (undirected), OK, NGƯỢC? (reversed?), or KHÔNG RÕ (unclear).
    These conclusion values are output codes and stay in Vietnamese.
    """
    dated = meta.drop_duplicates("id")
    ngay = pd.Series(
        pd.to_datetime(dated["ngay_ban_hanh"], format="%d/%m/%Y", errors="coerce").values,
        index=dated["id"].values,
    )
    df = rels[["doc_id", "other_doc_id", "relationship"]].copy()
    df["nhan"] = df["relationship"].map(normalize_label)
    df["ngay_doc"] = df["doc_id"].map(ngay)
    df["ngay_other"] = df["other_doc_id"].map(ngay)
    df["doc_moi"] = df["ngay_doc"] > df["ngay_other"]
    df["doc_cu"] = df["ngay_doc"] < df["ngay_other"]

    rows = []
    for nhan, grp in df.groupby("nhan"):
        moi = int(grp["doc_moi"].sum())
        cu = int(grp["doc_cu"].sum())
        pct = moi / (moi + cu) if (moi + cu) else float("nan")
        if nhan not in LABEL_MAP:
            loai, chieu, ket_luan = "-", "-", "CHƯA ÁNH XẠ"
        else:
            loai, chieu = LABEL_MAP[nhan]
            if loai in UNDIRECTED_TYPES:
                ket_luan = "vô hướng"
            elif chieu == "doc":
                ket_luan = "OK" if pct >= 0.7 else "NGƯỢC?" if pct <= 0.3 else "KHÔNG RÕ"
            else:
                ket_luan = "OK" if pct <= 0.3 else "NGƯỢC?" if pct >= 0.7 else "KHÔNG RÕ"
        rows.append({
            "nhan_goc": nhan, "loai": loai, "chieu": chieu, "n": len(grp),
            "doc_moi_hon": moi, "doc_cu_hon": cu, "pct": round(pct, 3) if pct == pct else None,
            "ket_luan": ket_luan,
        })
    return pd.DataFrame(rows).sort_values("n", ascending=False).reset_index(drop=True)
