"""Merge results by Article (Điều) (task 1 of P2). Pure function, no I/O.

Each Article keeps only its highest-scoring chunk. A chunk without dieu_khoan_id (missing payload) is treated as its own Article.
"""
from __future__ import annotations

from collections.abc import Sequence


def gom_theo_dieu(ung_vien: Sequence[tuple[str, str | None, float]], so_can: int) -> list[tuple[str, float]]:
    """Group candidates by Article, keep the highest-scoring chunk of each Article, sort by score and cut to so_can.

    ung_vien: list of (chunk_id, dieu_khoan_id or None, score) in rank order.
    Returns the merged list of (chunk_id, score). On a tie, the chunk that comes earlier in ung_vien is kept.
    """
    if so_can <= 0:
        return []
    # key -> position in ung_vien of the best chunk for that key
    tot_nhat: dict[tuple[str, str], int] = {}
    for idx, (chunk_id, dieu_khoan_id, _diem) in enumerate(ung_vien):
        khoa = ("dieu", dieu_khoan_id) if dieu_khoan_id else ("chunk", chunk_id)
        hien_tai = tot_nhat.get(khoa)
        if hien_tai is None or ung_vien[idx][2] > ung_vien[hien_tai][2]:
            tot_nhat[khoa] = idx
    chon = sorted(tot_nhat.values(), key=lambda i: (-ung_vien[i][2], i))[:so_can]
    return [(ung_vien[i][0], ung_vien[i][2]) for i in chon]
