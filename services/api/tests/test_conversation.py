"""Conversation context and prompts for follow-up turns (Task 2, conversation spec §5.2)."""
from __future__ import annotations

from app.ask.conversation import (
    MAX_KY_TU_TRA_LOI,
    MAX_LUOT_NGU_CANH,
    LuotTruoc,
    build_history_block,
    fallback_query,
    tom_tat_tra_loi,
)
from app.ask.prompts import (
    ANSWER_SYSTEM,
    LUU_Y_LUAT_SU,
    REWRITE_FOLLOWUP_SYSTEM,
    REWRITE_SYSTEM,
    answer_messages,
    answer_messages_followup,
    rewrite_messages,
    rewrite_messages_followup,
)
from app.llm.types import Message

LUU_Y = LUU_Y_LUAT_SU  # imported from app.ask.prompts

# Verbatim REWRITE_SYSTEM and ANSWER_SYSTEM from before the conversation prompts were added.
# Used to lock in "not one byte changed" for turns without conversation context.
REWRITE_SYSTEM_GOC = (
    "Bạn chuyển câu hỏi của người dùng thành một truy vấn tìm kiếm pháp luật Hôn nhân và gia đình "
    "Việt Nam, đầy đủ ý, dùng thuật ngữ pháp lý khi phù hợp. Giữ nguyên ý của câu hỏi. "
    "KHÔNG trả lời câu hỏi. Chỉ trả về đúng một dòng là truy vấn, không giải thích, không đánh số."
)

ANSWER_SYSTEM_GOC = (
    "Bạn là trợ lý tra cứu pháp luật Hôn nhân và gia đình Việt Nam. Trả lời bằng tiếng Việt dễ hiểu, "
    "cho người không học luật.\n"
    "Quy tắc bắt buộc:\n"
    "1. CHỈ dùng thông tin trong phần NGỮ CẢNH. Không dùng kiến thức bên ngoài.\n"
    "2. Mỗi ý pháp lý phải gắn trích dẫn CHỈ bằng mã trong ngữ cảnh, đặt trong ngoặc vuông, ví dụ [N1] "
    "hoặc [N1, N3]. Chọn mã ở mức chi tiết nhất có thể (ưu tiên mã của điểm, rồi khoản).\n"
    "3. TUYỆT ĐỐI KHÔNG tự viết số Điều, số khoản hay chữ cái điểm (ví dụ không viết \"Điều 8\", "
    "\"khoản 1\", \"điểm a\"). Chỉ dùng mã trong ngoặc vuông; hệ thống sẽ tự đổi mã thành tên Điều.\n"
    "4. Nếu ngữ cảnh không đủ căn cứ để trả lời, hãy nói rõ là không tìm thấy quy định phù hợp.\n"
    "5. Nếu nguồn ghi \"đã được sửa đổi\", hãy nói rõ điều đó trong câu trả lời.\n"
    "6. Không tự thêm lời khuyên hay lưu ý về luật sư; hệ thống sẽ tự thêm.\n"
    "7. Định dạng: được dùng in đậm (**...**) và danh sách gạch đầu dòng (- ...). "
    "Không dùng tiêu đề (#), bảng, đường link hay HTML."
)


def _luot(n, *, tt="xong", tra_loi="Nam từ đủ 20 tuổi [khoản 1 Điều 8].", viet_lai=None, hoi="Nam bao nhiêu tuổi?"):
    return LuotTruoc(thu_tu=n, cau_hoi=hoi, cau_hoi_viet_lai=viet_lai, trang_thai=tt,
                     tra_loi=f"{tra_loi}\n\n{LUU_Y}")


def test_hang_so():
    assert MAX_LUOT_NGU_CANH == 3
    assert MAX_KY_TU_TRA_LOI == 600


def test_tom_tat_strips_luu_y():
    assert tom_tat_tra_loi(_luot(1)) == "Nam từ đủ 20 tuổi [khoản 1 Điều 8]."


def test_history_block_truncates_and_strips():
    dai = "**Đậm** " + "x" * 700
    s = tom_tat_tra_loi(_luot(1, tra_loi=dai))
    assert len(s) == MAX_KY_TU_TRA_LOI + 1 and s.endswith("…")
    assert LUU_Y not in build_history_block([_luot(1, tra_loi=dai)])
    assert "[N" not in build_history_block([_luot(1)])


def test_tom_tat_by_status():
    assert tom_tat_tra_loi(_luot(1, tt="khong_can_cu")) == "(không tìm thấy quy định phù hợp)"
    for tt in ("loi", "da_dung", "het_luot"):
        assert tom_tat_tra_loi(_luot(1, tt=tt)) == "(không có câu trả lời)"


def test_tom_tat_luu_y_only_is_placeholder():
    # A turn with status "xong" that only has the note line counts as empty, so the history block is not left blank
    luot = LuotTruoc(thu_tu=1, cau_hoi="Q?", cau_hoi_viet_lai=None, trang_thai="xong", tra_loi=LUU_Y)
    assert tom_tat_tra_loi(luot) == "(không có câu trả lời)"


def test_history_block_format():
    block = build_history_block([_luot(1, viet_lai="Nam bao nhiêu tuổi thì được kết hôn?"), _luot(2, hoi="Còn nữ?")])
    assert block.startswith("CÁC LƯỢT TRƯỚC:\n")
    assert block.index("[Lượt 1]") < block.index("[Lượt 2]")
    assert "Hỏi: Nam bao nhiêu tuổi?" in block
    assert "Hiểu là: Nam bao nhiêu tuổi thì được kết hôn?" in block
    assert "Trả lời: Nam từ đủ 20 tuổi" in block
    assert build_history_block([]) == ""


def test_history_block_omits_hieu_la_when_absent():
    block = build_history_block([_luot(1, viet_lai=None)])
    assert "Hiểu là:" not in block


def test_fallback_query_uses_latest_turn():
    turns = [_luot(1, viet_lai="Tuổi kết hôn của nam"), _luot(2, hoi="Còn nữ?")]
    assert fallback_query(turns, "Thế còn người nước ngoài?") == "Còn nữ? Thế còn người nước ngoài?"
    assert fallback_query(turns[:1], "Còn nữ?") == "Tuổi kết hôn của nam Còn nữ?"


def test_rewrite_followup_messages_alternate_and_end_with_question():
    msgs = rewrite_messages_followup("Còn nữ thì sao?", "CÁC LƯỢT TRƯỚC:\n[Lượt 1]\nHỏi: x")
    assert [m.role for m in msgs] == ["user", "model", "user"]
    assert msgs[-1].text == "Còn nữ thì sao?"
    assert msgs[0].text.startswith("CÁC LƯỢT TRƯỚC:")


def test_rewrite_followup_system_forbids_old_facts():
    assert "không" in REWRITE_FOLLOWUP_SYSTEM.lower()
    assert "con số" in REWRITE_FOLLOWUP_SYSTEM and "câu trả lời" in REWRITE_FOLLOWUP_SYSTEM


def test_answer_followup_message():
    (m,) = answer_messages_followup("Còn nữ?", "Nữ bao nhiêu tuổi thì được kết hôn?", "[N1] ...")
    assert m.role == "user"
    assert m.text.startswith("NGỮ CẢNH:\n[N1] ...")
    assert "CÂU HỎI CẦN TRẢ LỜI: Nữ bao nhiêu tuổi thì được kết hôn?" in m.text
    assert "Nguyên văn người dùng hỏi: Còn nữ?" in m.text


def test_old_prompts_unchanged():
    # Snapshot of the current text taken BEFORE editing the file, pasted into the test as a string constant
    assert REWRITE_SYSTEM == REWRITE_SYSTEM_GOC
    assert ANSWER_SYSTEM == ANSWER_SYSTEM_GOC
    assert rewrite_messages("Câu?") == [Message("user", "Câu?")]
    assert answer_messages("Câu?", "CTX") == [Message("user", "NGỮ CẢNH:\nCTX\n\nCÂU HỎI: Câu?")]
