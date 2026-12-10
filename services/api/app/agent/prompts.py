"""Prompts and message builders of the analysis stage (facts, issues, analysis)."""
from __future__ import annotations

from app.agent.parse import Issues
from app.ask.codes import nfc
from app.ask.prompts import ANSWER_SYSTEM
from app.llm.types import Message

FACTS_SYSTEM = (
    "Bạn đọc câu hỏi hoặc lời kể của người dùng về pháp luật Hôn nhân và gia đình Việt Nam và liệt kê "
    "các DỮ KIỆN có ý nghĩa pháp lý: ai, quan hệ giữa các bên, thời điểm, sự việc đã xảy ra, tài sản, "
    "con cái, giấy tờ.\n"
    "Quy tắc:\n"
    "1. Chỉ ghi điều người dùng đã nói. Không suy đoán, không thêm điều họ chưa nói.\n"
    "2. Mỗi dữ kiện một dòng, bắt đầu bằng \"- \", ngắn gọn, tối đa 8 dòng.\n"
    "3. Không nêu quy định pháp luật, không trả lời câu hỏi.\n"
    "4. Nếu người dùng chỉ hỏi quy định chung, không có dữ kiện riêng của người cụ thể "
    "(ví dụ \"Tuổi kết hôn là bao nhiêu?\"), chỉ trả về đúng một từ: KHONG_CO"
)

# Kinship terms the models misread (10/12/2026: "thông gia" was taken as a blood relation and the
# marriage wrongly called forbidden). Word meanings only, not legal basis.
KINSHIP_TERMS = (
    "Nghĩa của một số từ chỉ quan hệ gia đình (chỉ là nghĩa từ, không phải căn cứ pháp lý):\n"
    "- Thông gia: quan hệ giữa cha mẹ (và họ hàng) hai bên vợ chồng với nhau. Việc là thông gia tự nó không "
    "tạo ra quan hệ huyết thống hay quan hệ họ hàng giữa con cháu hai bên.\n"
    "- Chị em dâu, anh em rể (cọc chèo): những người cùng làm dâu hoặc cùng làm rể một nhà; không có quan hệ "
    "huyết thống với nhau chỉ vì quan hệ này.\n"
    "- Con dâu, con rể: vợ của con trai, chồng của con gái.\n"
    "- Con riêng: con của vợ hoặc chồng với người khác, không phải con chung của hai vợ chồng.\n"
    "- Cha dượng, mẹ kế: chồng của mẹ, vợ của cha; không phải cha mẹ đẻ.\n"
    "- Anh, chị, em họ: con của anh, chị, em ruột của cha hoặc mẹ (con chú, con bác, con cô, con cậu, con dì).\n"
)

ISSUES_SYSTEM = (
    "Bạn là trợ lý pháp lý về Hôn nhân và gia đình Việt Nam. Từ câu hỏi, các dữ kiện và danh sách Điều "
    "luật đã tìm được (chỉ có tên Điều), hãy xác định các vấn đề pháp lý cần giải quyết.\n"
    "Chỉ trả về DUY NHẤT một đối tượng JSON, không giải thích, theo mẫu:\n"
    "{\"van_de\": [\"...\"], \"doi_chieu\": [\"...\"], \"thieu_du_kien\": [\"...\"], "
    "\"truy_van_bo_sung\": null}\n"
    "Quy tắc:\n"
    "1. van_de: 1 đến 3 câu hỏi pháp lý cụ thể mà câu trả lời phải giải quyết. Nếu người dùng chỉ hỏi "
    "quy định chung, van_de chỉ gồm chính câu hỏi đó.\n"
    "2. doi_chieu: với MỖI vấn đề, một dòng theo mẫu \"<loại quy định cốt lõi cần có> -> <tên Điều "
    "trong danh sách điều chỉnh trực tiếp loại quy định đó, hoặc THIẾU>\". Mô tả loại quy định bằng "
    "nội dung (ví dụ \"căn cứ xác định tài sản chung hay riêng\"), không ghi số Điều theo trí nhớ. Một "
    "Điều chỉ cùng chủ đề hoặc chỉ áp dụng cho trường hợp đặc biệt thì KHÔNG tính là điều chỉnh trực "
    "tiếp (ví dụ Điều về cấp dưỡng không thay cho quy định về ai được nuôi con).\n"
    "3. thieu_du_kien: tối đa 3 dữ kiện người dùng CHƯA nói mà nếu biết thì kết luận sẽ khác (ví dụ "
    "\"tiền mua nhà là tiền chung hay tiền riêng\"). Để danh sách rỗng nếu không thiếu gì quan trọng.\n"
    "4. truy_van_bo_sung: nếu doi_chieu có dòng THIẾU, viết MỘT truy vấn tìm kiếm ngắn bằng thuật ngữ "
    "pháp lý cho loại quy định thiếu quan trọng nhất; nếu không dòng nào THIẾU, để null.\n"
    "5. Không trả lời câu hỏi, không kết luận.\n"
    + KINSHIP_TERMS
)

ANALYSIS_SYSTEM = ANSWER_SYSTEM + (
    "\nCách trình bày:\n"
    "8. Nếu phần DỮ KIỆN ghi \"Không có dữ kiện riêng\", trả lời ngắn gọn, trực tiếp, KHÔNG dùng các mục "
    "ở quy tắc 9, nhưng vẫn nêu đủ các điều kiện, ngoại lệ (\"nhưng\", \"trừ trường hợp\") của quy định "
    "được trích có liên quan đến câu hỏi.\n"
    "9. Nếu có dữ kiện, trình bày theo các mục in đậm, đúng thứ tự: **Dữ kiện**, **Vấn đề pháp lý**, "
    "**Quy định áp dụng**, **Phân tích**, **Kết luận và hướng xử lý**. Mục Quy định áp dụng nêu nội "
    "dung quy định kèm mã trích dẫn. Nếu không có phần VẤN ĐỀ PHÁP LÝ, tự nêu vấn đề từ câu hỏi.\n"
    "10. Nếu có phần THIẾU DỮ KIỆN, chia phần Phân tích và Kết luận thành tối đa 3 trường hợp, mỗi "
    "trường hợp bắt đầu bằng chữ \"Nếu\" và nêu ngay dữ kiện giả định (ví dụ \"Nếu tiền mua nhà là tiền "
    "riêng của chồng, ...\"), không viết dấu \"…\" sau chữ \"Nếu\". Kết thúc bằng một câu đề nghị người "
    "dùng cho biết các dữ kiện còn thiếu.\n"
    "11. Vấn đề nào ngữ cảnh không có căn cứ thì nói rõ chưa tìm thấy quy định cho vấn đề đó, không suy đoán.\n"
    "12. DỮ KIỆN, VẤN ĐỀ PHÁP LÝ và THIẾU DỮ KIỆN chỉ để định hướng; mọi căn cứ pháp lý chỉ lấy từ NGỮ CẢNH.\n"
    # 10/12/2026: Điều 31 (sole home owned by one spouse) was read as "needs the other spouse's consent" 3/3 times
    "13. Khi một quy định gồm quy tắc chung và câu \"Trong trường hợp...\" (hoặc \"trừ trường hợp...\") dành "
    "riêng cho một tình huống, xác định tình huống trong câu hỏi thuộc vế nào. Nếu thuộc đúng trường hợp "
    "riêng thì áp dụng vế riêng đó thay cho quy tắc chung, không cộng gộp hai vế.\n"
    + KINSHIP_TERMS
)


def _bullets(title: str, items: list[str]) -> str:
    return f"{title}:\n" + "\n".join(f"- {nfc(item)}" for item in items)


def _facts_section(facts: list[str] | None) -> str:
    if not facts:
        return "DỮ KIỆN: Không có dữ kiện riêng."
    return _bullets("DỮ KIỆN", facts)


def _question_lines(question: str, full_question: str | None) -> str:
    if full_question is None:
        return f"CÂU HỎI: {nfc(question)}"
    return f"CÂU HỎI: {nfc(question)}\nCÂU HỎI CẦN TRẢ LỜI: {nfc(full_question)}"


def facts_messages(question: str, full_question: str | None) -> list[Message]:
    if full_question is None:
        return [Message("user", nfc(question))]
    text = f"CÂU HỎI CẦN TRẢ LỜI: {nfc(full_question)}\n(Nguyên văn người dùng hỏi: {nfc(question)})"
    return [Message("user", text)]


def issues_messages(
    question: str,
    full_question: str | None,
    facts: list[str] | None,
    titles: list[str],
) -> list[Message]:
    sections = [
        _question_lines(question, full_question),
        _facts_section(facts),
        _bullets("CÁC ĐIỀU ĐÃ TÌM ĐƯỢC", titles),
    ]
    return [Message("user", "\n\n".join(sections))]


def analysis_messages(
    question: str,
    full_question: str | None,
    context: str,
    facts: list[str] | None,
    issues: Issues | None,
) -> list[Message]:
    sections = [f"NGỮ CẢNH:\n{nfc(context)}", _question_lines(question, full_question), _facts_section(facts)]
    if issues is not None and issues.van_de:
        sections.append(_bullets("VẤN ĐỀ PHÁP LÝ", issues.van_de))
    if facts and issues is not None and issues.thieu_du_kien:  # concise answer (rule 8) must not ask for facts
        sections.append(_bullets("THIẾU DỮ KIỆN", issues.thieu_du_kien))
    return [Message("user", "\n\n".join(sections))]
