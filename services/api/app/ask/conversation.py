"""Conversation context for follow-up turns (conversation spec §5.2). All functions are pure, with no DB or LLM access.

Only the displayed answer text (`tra_loi`, which already has the Article name labels) goes into the prompt.
The raw answer `tra_loi_goc` or the raw `N…` codes of an earlier turn are never included.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.ask.codes import nfc
from app.ask.prompts import LUU_Y_LUAT_SU

MAX_LUOT_NGU_CANH: int = 3
MAX_KY_TU_TRA_LOI: int = 600

_TIEU_DE_KHOI = "CÁC LƯỢT TRƯỚC:"
_KHONG_CAN_CU = "(không tìm thấy quy định phù hợp)"
_KHONG_CO_TRA_LOI = "(không có câu trả lời)"
_HAU_TO_LUU_Y = "\n\n" + LUU_Y_LUAT_SU


@dataclass(frozen=True)
class LuotTruoc:
    """A finished turn of the conversation, read from the DB."""

    thu_tu: int
    cau_hoi: str
    cau_hoi_viet_lai: str | None
    trang_thai: str
    # Column `lan_hoi.tra_loi`: displayed text, already ending with the lawyer disclaimer line.
    tra_loi: str


def tom_tat_tra_loi(luot: LuotTruoc) -> str:
    """Summarise the answer of one turn for the context.

    Removes the lawyer disclaimer line and truncates to `MAX_KY_TU_TRA_LOI` characters (adds "…" if truncated).
    A turn whose status is not `xong` returns a placeholder text, not the old content.
    """
    if luot.trang_thai == "khong_can_cu":
        return _KHONG_CAN_CU
    if luot.trang_thai != "xong":
        return _KHONG_CO_TRA_LOI

    text = nfc(luot.tra_loi)
    if text.endswith(_HAU_TO_LUU_Y):
        text = text[: -len(_HAU_TO_LUU_Y)]
    if text.strip() == LUU_Y_LUAT_SU:
        text = ""
    text = text.strip()
    if not text:
        return _KHONG_CO_TRA_LOI
    if len(text) > MAX_KY_TU_TRA_LOI:
        return text[:MAX_KY_TU_TRA_LOI] + "…"
    return text


def build_history_block(turns: list[LuotTruoc]) -> str:
    """Build the "CÁC LƯỢT TRƯỚC" (previous turns) block passed to the rewrite step. `turns` is ordered old → new; empty input returns an empty string."""
    if not turns:
        return ""
    blocks: list[str] = []
    for luot in turns:
        dong = [f"[Lượt {luot.thu_tu}]", f"Hỏi: {nfc(luot.cau_hoi)}"]
        if luot.cau_hoi_viet_lai:
            dong.append(f"Hiểu là: {nfc(luot.cau_hoi_viet_lai)}")
        dong.append(f"Trả lời: {tom_tat_tra_loi(luot)}")
        blocks.append("\n".join(dong))
    return _TIEU_DE_KHOI + "\n" + "\n\n".join(blocks)


def fallback_query(turns: list[LuotTruoc], question: str) -> str:
    """Search query used to find Articles when the rewrite fails: the full question of the latest turn (or its original question) + the current question."""
    if not turns:
        return nfc(question)
    gan_nhat = turns[-1]
    nen = gan_nhat.cau_hoi_viet_lai or gan_nhat.cau_hoi
    return f"{nfc(nen)} {nfc(question)}"


MAX_KY_TU_TIEU_DE: int = 80
_TIEN_TO_TIEU_DE = ("tiêu đề:", "tên:", "tên cuộc hội thoại:")
_DAU_BAO = "\"'“”‘’«»*`"


def clean_title(text: str) -> str | None:
    """Clean the conversation title written by the model: one line, remove quotes, the "Tên:" prefix and the final period.

    If longer than `MAX_KY_TU_TIEU_DE`, cut at a word boundary and add "…". If empty, return None.
    """
    dong = " ".join(nfc(text).split())
    thap = dong.casefold()
    for tien_to in _TIEN_TO_TIEU_DE:
        if thap.startswith(tien_to):
            dong = dong[len(tien_to):].strip()
            break
    dong = dong.strip(_DAU_BAO + " ").rstrip(".").strip(_DAU_BAO + " ")
    if not dong:
        return None
    if len(dong) > MAX_KY_TU_TIEU_DE:
        cat = dong[: MAX_KY_TU_TIEU_DE - 1]
        if " " in cat:
            cat = cat.rsplit(" ", 1)[0]
        dong = cat.rstrip(" ,;:") + "…"
    return dong
