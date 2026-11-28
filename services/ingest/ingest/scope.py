"""Read and validate scope files (scope/<ma>.toml): the documents in scope and the effects at Điều (Article) level."""
from __future__ import annotations

import tomllib
from dataclasses import dataclass, field
from pathlib import Path

from ingest.relations import EFFECT_TYPES

SCOPE_DIR = Path(__file__).resolve().parent.parent / "scope"
TRANG_THAI_DIEU = frozenset({"het_hieu_luc", "da_sua_doi", "ngung_hieu_luc"})


class ScopeError(ValueError):
    """Invalid scope file."""


@dataclass(frozen=True)
class ScopeDoc:
    vbpl_id: str
    so_hieu: str
    vai_tro: str
    ten_ngan: str | None = None
    url: str | None = None
    da_xac_minh_dieu: bool = False
    ghi_chu: str = ""


@dataclass(frozen=True)
class ArticleEffect:
    van_ban_bi_tac_dong: str
    van_ban_tac_dong: str
    loai_quan_he: str
    dieu: tuple[str, ...]
    trang_thai_dieu: str
    ghi_chu: str = ""


@dataclass(frozen=True)
class Scope:
    ma: str
    ten: str
    linh_vuc: str
    tu_khoa_slug: tuple[str, ...]
    van_ban: tuple[ScopeDoc, ...]
    tac_dong_dieu: tuple[ArticleEffect, ...] = field(default=())

    @property
    def ids(self) -> frozenset[str]:
        return frozenset(d.vbpl_id for d in self.van_ban)


def load_scope(name: str, scope_dir: Path = SCOPE_DIR) -> Scope:
    path = scope_dir / f"{name}.toml"
    data = tomllib.loads(path.read_text("utf-8-sig"))

    van_ban = tuple(
        ScopeDoc(
            vbpl_id=str(d["vbpl_id"]),
            so_hieu=d["so_hieu"],
            vai_tro=d["vai_tro"],
            ten_ngan=d.get("ten_ngan"),
            url=d.get("url"),
            da_xac_minh_dieu=bool(d.get("da_xac_minh_dieu", False)),
            ghi_chu=d.get("ghi_chu", ""),
        )
        for d in data.get("van_ban", [])
    )
    ids = [d.vbpl_id for d in van_ban]
    if len(ids) != len(set(ids)):
        raise ScopeError(f"{path.name}: duplicate vbpl_id")

    tac_dong = []
    for t in data.get("tac_dong_dieu", []):
        effect = ArticleEffect(
            van_ban_bi_tac_dong=str(t["van_ban_bi_tac_dong"]),
            van_ban_tac_dong=str(t["van_ban_tac_dong"]),
            loai_quan_he=t["loai_quan_he"],
            dieu=tuple(str(x) for x in t["dieu"]),
            trang_thai_dieu=t["trang_thai_dieu"],
            ghi_chu=t.get("ghi_chu", ""),
        )
        if effect.van_ban_bi_tac_dong not in ids:
            raise ScopeError(f"{path.name}: van_ban_bi_tac_dong {effect.van_ban_bi_tac_dong} is not in the scope")
        if effect.trang_thai_dieu not in TRANG_THAI_DIEU:
            raise ScopeError(f"{path.name}: invalid trang_thai_dieu: {effect.trang_thai_dieu}")
        if effect.loai_quan_he not in EFFECT_TYPES:
            raise ScopeError(f"{path.name}: loai_quan_he is not in EFFECT_TYPES: {effect.loai_quan_he}")
        tac_dong.append(effect)

    return Scope(
        ma=data["ma"],
        ten=data["ten"],
        linh_vuc=data["linh_vuc"],
        tu_khoa_slug=tuple(data.get("tu_khoa_slug", [])),
        van_ban=van_ban,
        tac_dong_dieu=tuple(tac_dong),
    )
