"""Tests question normalization for grouping history (Task 7)."""
from __future__ import annotations

import unicodedata

from app.web.normalize import normalize_question


def test_same_question_variants() -> None:
    a = normalize_question("Con trai 19 tuổi có được kết hôn không?")
    assert a == "con trai 19 tuổi có được kết hôn không"
    assert normalize_question("  con trai 19 tuổi \t có được kết hôn KHÔNG ?? ") == a
    assert normalize_question(unicodedata.normalize("NFD", "Con trai 19 tuổi có được kết hôn không?")) == a


def test_internal_punctuation_kept() -> None:
    assert normalize_question("Điều 8, khoản 1?") == "điều 8, khoản 1"
    assert normalize_question("tuổi, kết hôn") != normalize_question("tuổi kết hôn")


def test_only_punctuation_is_empty() -> None:
    assert normalize_question(" ?!… ") == ""
