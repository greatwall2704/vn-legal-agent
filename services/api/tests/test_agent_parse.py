"""Tests the prompt builders and output parsers of the analysis stage (Task 2)."""
from __future__ import annotations

from app.agent.parse import KHONG_CO, Issues, parse_facts, parse_issues
from app.agent.prompts import ANALYSIS_SYSTEM, ISSUES_SYSTEM, KINSHIP_TERMS, analysis_messages
from app.ask.prompts import ANSWER_SYSTEM


def test_parse_facts_lines() -> None:
    assert parse_facts("- A\n• B\n1. C\n\n") == ["A", "B", "C"]


def test_parse_facts_keeps_numbers_and_bold() -> None:
    assert parse_facts("- 1.5 tỷ") == ["1.5 tỷ"]
    assert parse_facts("10.000.000 đồng") == ["10.000.000 đồng"]
    assert parse_facts("1. 1.5 tỷ") == ["1.5 tỷ"]
    assert parse_facts("**Chồng**") == ["**Chồng**"]
    assert parse_facts("-5 độ") == ["-5 độ"]


def test_parse_facts_khong_co() -> None:
    assert parse_facts("KHONG_CO") == []
    assert parse_facts(" KHONG_CO.\n") == []


def test_parse_facts_empty() -> None:
    assert parse_facts("  ") is None


def test_parse_facts_caps_at_eight_lines() -> None:
    text = "\n".join(f"- F{i}" for i in range(10))
    assert parse_facts(text) == [f"F{i}" for i in range(8)]


def test_khong_co_constant() -> None:
    assert KHONG_CO == "KHONG_CO"


def test_parse_issues_valid() -> None:
    text = '{"van_de": ["V1"], "thieu_du_kien": ["T1"], "truy_van_bo_sung": "tuổi kết hôn"}'
    assert parse_issues(text) == Issues(["V1"], ["T1"], "tuổi kết hôn")


def test_parse_issues_fenced_and_prose() -> None:
    text = 'Đây là kết quả:\n```json\n{"van_de": ["x"], "thieu_du_kien": [], "truy_van_bo_sung": null}\n```'
    assert parse_issues(text) == Issues(["x"], [], None)


def test_parse_issues_caps_and_cleans() -> None:
    text = (
        '{"van_de": ["a", "", "b", "c", "d"], "thieu_du_kien": ["", "t1", "t2", "t3", "t4"], '
        '"truy_van_bo_sung": "  "}'
    )
    assert parse_issues(text) == Issues(["a", "b", "c"], ["t1", "t2", "t3"], None)


def test_parse_issues_invalid() -> None:
    assert parse_issues("không phải json") is None
    assert parse_issues('{"van_de": "x"}') is None
    assert parse_issues('{"van_de": [1]}') is None


def test_analysis_messages_sections() -> None:
    msgs = analysis_messages("Q?", None, "CTX", ["F1"], Issues(["V1"], ["T1"], None))
    assert len(msgs) == 1
    text = msgs[0].text
    assert "NGỮ CẢNH:" in text
    assert "DỮ KIỆN:\n- F1" in text
    assert "VẤN ĐỀ PHÁP LÝ:\n- V1" in text
    assert "THIẾU DỮ KIỆN:\n- T1" in text


def test_parse_issues_null_thieu() -> None:
    r = parse_issues('{"van_de": ["x"], "thieu_du_kien": null, "truy_van_bo_sung": null}')
    assert r is not None and r.thieu_du_kien == []


def test_analysis_messages_no_facts_drops_thieu() -> None:
    text = analysis_messages("Q?", None, "CTX", [], Issues(["V1"], ["T1"], None))[0].text
    assert "THIẾU DỮ KIỆN" not in text


def test_analysis_messages_no_facts() -> None:
    for facts in ([], None):
        text = analysis_messages("Q?", None, "CTX", facts, None)[0].text
        assert "DỮ KIỆN: Không có dữ kiện riêng." in text


def test_analysis_system_keeps_answer_rules() -> None:
    assert ANALYSIS_SYSTEM.startswith(ANSWER_SYSTEM)


def test_kinship_terms_in_issues_and_analysis_prompts() -> None:
    assert "Thông gia" in KINSHIP_TERMS
    assert ISSUES_SYSTEM.endswith(KINSHIP_TERMS)
    assert ANALYSIS_SYSTEM.endswith(KINSHIP_TERMS)
