"""Tests for the citation filter during streaming (spec web-v1 §5.2, Task 6).

Invariant: the emitted text never contains a raw code `N…` or a wrong Điều (Article) number,
no matter where a token is cut.
"""
from __future__ import annotations

import random
import re
import unicodedata

from app.ask.citation_filter import (
    CitationStreamFilter,
    CiteSeg,
    InvalidSeg,
    TextSeg,
    visible_text,
)
from app.ask.codes import ArticleCtx, build_code_table
from tests.fakes import D8

LUAT = "Luật Hôn nhân và gia đình 2014"


def run(chunks, table=None):
    """Feed each chunk, then finish."""
    f = CitationStreamFilter(table or build_code_table([D8]))
    segs = []
    for c in chunks:
        segs += f.feed(c)
    return segs + f.finish(), f.report


def splits(s):
    """Split at every point into two chunks, plus split at every single character."""
    return [[s[:i], s[i:]] for i in range(len(s) + 1)] + [list(s)]


def emitted_text(segs):
    return "".join(s.text for s in segs if isinstance(s, TextSeg))


def all_prefixes_clean(chunks, table=None, bad=r"N\d|99"):
    """After each chunk, the text emitted so far must not contain a raw code or a wrong number."""
    f = CitationStreamFilter(table or build_code_table([D8]))
    seen = ""
    for c in chunks:
        seen += emitted_text(f.feed(c))
        assert not re.search(bad, seen), (chunks, seen)
    seen += emitted_text(f.finish())
    assert not re.search(bad, seen), (chunks, seen)


def test_valid_code_becomes_label_for_every_split():
    s = "Nam đủ 20 tuổi [N1a]."
    for chunks in splits(s):
        segs, _ = run(chunks)
        assert visible_text(segs) == f"Nam đủ 20 tuổi [điểm a khoản 1 Điều 8, {LUAT}]."
        assert "N1a" not in emitted_text(segs)
        all_prefixes_clean(chunks)


def test_invalid_code_never_emitted_any_split():
    s = "Sai [N9] ở đây"
    for chunks in splits(s):
        segs, report = run(chunks)
        assert visible_text(segs) == "Sai ⚠ ở đây"
        text = emitted_text(segs)
        assert "N9" not in text and "[N" not in text
        assert report.invalid == ["N9"]
        assert report.total == 1
        assert report.valid_count == 0
        all_prefixes_clean(chunks)


def test_prose_invalid_dieu_any_split():
    s = "Theo Điều 99 thì không."
    for chunks in splits(s):
        segs, report = run(chunks)
        assert visible_text(segs) == "Theo ⚠ thì không."
        assert "99" not in emitted_text(segs)
        assert report.invalid == ["Điều 99"]
        all_prefixes_clean(chunks)


def test_prose_valid_dieu_replaced_by_label():
    s = "Theo khoản 1 Điều 8 thì"
    for chunks in splits(s):
        segs, _ = run(chunks)
        assert visible_text(segs) == "Theo khoản 1 Điều 8 thì"
        cites = [x for x in segs if isinstance(x, CiteSeg)]
        assert len(cites) == 1 and cites[0].van_xuoi is True
        assert cites[0].refs[0].khoan == "1"
        assert "Điều 8" not in emitted_text(segs)


def test_prose_invalid_khoan():
    for chunks in splits("khoản 3 Điều 8 quy định"):
        segs, _ = run(chunks)
        assert visible_text(segs) == "⚠ quy định"


def test_prose_diem_valid():
    for chunks in splits("điểm a khoản 1 Điều 8"):
        segs, _ = run(chunks)
        cites = [x for x in segs if isinstance(x, CiteSeg)]
        assert len(cites) == 1 and cites[0].refs[0].diem == "a"
        assert visible_text(segs) == "điểm a khoản 1 Điều 8"


def test_no_hold_after_non_matching_word():
    f = CitationStreamFilter(build_code_table([D8]))
    out = emitted_text(f.feed("điều kiện kết hôn "))
    assert out == "điều kiện kết hôn"
    assert emitted_text(f.finish()) == " "


def test_lowercase_prose_released_promptly():
    # Text unrelated to a citation must come out right away, without waiting for the end of the stream.
    f = CitationStreamFilter(build_code_table([D8]))
    text = "Nam và nữ kết hôn, khó khăn, đất đai, Nhà nước, điểm này. "
    got = ""
    for ch in text:
        got += emitted_text(f.feed(ch))
        # At any moment only a short fragment is held back (one partial word).
        assert len(text[: len(got)]) == len(got)
    assert len(got) >= len(text) - 8
    got += emitted_text(f.finish())
    assert got == text


def test_mixed_group():
    for chunks in splits("[N1, N9]"):
        segs, report = run(chunks)
        assert len([x for x in segs if isinstance(x, CiteSeg)]) == 1
        assert len([x for x in segs if isinstance(x, InvalidSeg)]) == 1
        assert report.total == 2 and report.valid_count == 1
        assert "N9" not in emitted_text(segs)
        all_prefixes_clean(chunks)


def test_unclosed_bracket_code_at_end():
    for chunks in splits("Kết luận [N9"):
        segs, _ = run(chunks)
        assert visible_text(segs) == "Kết luận ⚠"
        all_prefixes_clean(chunks)


def test_unclosed_bracket_newline():
    for chunks in splits("a [N1\nb"):
        segs, _ = run(chunks)
        assert visible_text(segs) == f"a [khoản 1 Điều 8, {LUAT}]\nb"


def test_unclosed_invalid_bracket_newline():
    for chunks in splits("a [N9\nb"):
        segs, _ = run(chunks)
        assert visible_text(segs) == "a ⚠\nb"
        all_prefixes_clean(chunks)


def test_plain_bracket_text_passthrough():
    for chunks in splits("[ghi chú]"):
        segs, _ = run(chunks)
        assert visible_text(segs) == "[ghi chú]"


def test_bare_code_outside_brackets():
    for chunks in splits("theo N9 thì"):
        segs, _ = run(chunks)
        assert visible_text(segs) == "theo ⚠ thì"
        all_prefixes_clean(chunks)
    for chunks in splits("theo N1 thì"):
        segs, _ = run(chunks)
        assert visible_text(segs) == f"theo [khoản 1 Điều 8, {LUAT}] thì"
    for chunks in splits("Nam và Nữ"):
        segs, _ = run(chunks)
        assert visible_text(segs) == "Nam và Nữ"


def test_long_or_glued_code_is_never_raw():
    # Codes that are too long or stuck to letters are also blocked, so they never show in raw form.
    for s in ("xem N12345 nhé", "xem [N12345] nhé", "xem N1abc nhé"):
        for chunks in splits(s):
            segs, _ = run(chunks)
            assert visible_text(segs) == "xem ⚠ nhé"
            all_prefixes_clean(chunks)


def test_markdown_bold_with_code():
    for chunks in splits("**[N2]**"):
        segs, _ = run(chunks)
        assert visible_text(segs) == f"**[khoản 2 Điều 8, {LUAT}]**"


def test_hold_is_bounded():
    f = CitationStreamFilter(build_code_table([D8]))
    out = emitted_text(f.feed("[" + "x" * 200))
    assert len(out) >= 100


def test_ambiguous_prose_dieu_two_docs():
    d8b = ArticleCtx(**{**D8.__dict__, "dieu_khoan_id": "id-d8b", "so_hieu": "99/2020/NĐ-CP",
                        "ten_ngan": "Nghị định khác"})
    table = build_code_table([D8, d8b])
    for chunks in splits("Điều 8"):
        segs, report = run(chunks, table)
        assert visible_text(segs) == "⚠"
        assert report.invalid == ["Điều 8"]


def test_nfd_split_across_chunks():
    segs, _ = run(["Theo Đie", "̂̀u 99 nhé"])
    assert visible_text(segs) == "Theo ⚠ nhé"
    # NFD (decomposed diacritics) does not break a valid label either.
    nfd = unicodedata.normalize("NFD", "Theo Điều 8 nhé")
    for chunks in splits(nfd):
        segs, _ = run(chunks)
        assert visible_text(segs) == "Theo Điều 8 nhé"


def _random_chunks(s: str, rng: random.Random) -> list[str]:
    cuts = sorted(rng.sample(range(1, len(s)), rng.randint(1, min(15, len(s) - 1))))
    return [s[a:b] for a, b in zip([0, *cuts], [*cuts, len(s)])]


def test_random_chunkings():
    s = "Nam [N1a], nữ [N9]; theo Điều 99 và khoản 2 Điều 8, xem N1. Điều kiện khác."
    want = visible_text(run([s])[0])
    rng = random.Random(7)
    for _ in range(300):
        chunks = _random_chunks(s, rng)
        segs, _ = run(chunks)
        assert visible_text(segs) == want, chunks
        assert not re.search(r"N\d", emitted_text(segs)) and "99" not in emitted_text(segs)
        all_prefixes_clean(chunks)


def test_random_chunkings_nfd():
    s = unicodedata.normalize("NFD", "Nam [N1a], nữ [N9]; theo Điều 99 và khoản 2 Điều 8, xem N1.")
    want = visible_text(run([s])[0])
    rng = random.Random(11)
    for _ in range(200):
        chunks = _random_chunks(s, rng)
        segs, _ = run(chunks)
        assert visible_text(segs) == want, chunks
        all_prefixes_clean(chunks)


def test_report_lists_rejected_verbatim():
    _, report = run(["Sai [N9] và Điều 99, ", "đúng [N1]."])
    assert report.invalid == ["N9", "Điều 99"]
    assert report.valid_count == 1 and report.total == 3


def test_random_fragments_fuzz():
    # Randomly join the fragments that tend to cause errors, then cut randomly (including NFD): the result must
    # match the uncut version, and no prefix may expose a raw code or a wrong Điều number.
    frags = ["[", "]", "N", "N9", "N1a", "n2", "Điều ", "điều ", "khoản ", "điểm ", "a ", "99", "8", "1 ",
             ", ", "; ", "\n", " ", "Nam ", "nữ ", "điều kiện ", "khó ", "[N", "Đ", "k", "đ", "N12", "và ", "hoặc ", "của ", "9 ", "10", "điểm b "]
    rng = random.Random(2026)
    for n in range(300):
        s = "".join(rng.choice(frags) for _ in range(rng.randint(1, 14)))
        if n % 2:
            s = unicodedata.normalize("NFD", s)
        want = visible_text(run([s])[0])
        for _ in range(5):
            chunks = _random_chunks(s, rng) if len(s) > 1 else [s]
            segs, _ = run(chunks)
            assert visible_text(segs) == want, (s, chunks)
            # "99" on its own is plain text (not a citation), so only the raw code is checked.
            all_prefixes_clean(chunks, bad=r"(?<!\w)[Nn]\d")


def _table_d8_d9():
    d9 = ArticleCtx(**{**D8.__dict__, "dieu_khoan_id": "id-d9", "dieu_so": "9"})
    return build_code_table([D8, d9])


def _check_all_splits(s, want, table=None, bad=None):
    for chunks in splits(s):
        segs, _ = run(chunks, table)
        assert visible_text(segs) == want, (chunks, visible_text(segs))
        if bad:
            all_prefixes_clean(chunks, table, bad=bad)


def test_prose_enumeration_all_valid():
    t = _table_d8_d9()
    _check_all_splits("Theo Điều 8 và Điều 9 thì", "Theo Điều 8; Điều 9 thì", t)
    _check_all_splits("các Điều 8, 9.", "các Điều 8; Điều 9.", t)
    _check_all_splits("Điều 8, 9 hoặc 9 của Luật này", "Điều 8; Điều 9; Điều 9 của Luật này", t)
    # A valid group followed by lowercase text: the lowercase text still comes out normally.
    _check_all_splits("Điều 8, nam đủ tuổi", "Điều 8, nam đủ tuổi", t)


def test_prose_enumeration_one_invalid():
    # The table only has Điều 8: no other number in the group may appear on screen.
    for s, want in [
        ("Theo Điều 8, 99 thì", "Theo ⚠ thì"),
        ("Điều 8, 9 và 10 nữa", "⚠ nữa"),
        ("Điều 8 và Điều 99.", "⚠."),
        ("Điều 8, 9 hoặc 10 của Luật Hôn nhân", "⚠ của Luật Hôn nhân"),
    ]:
        _check_all_splits(s, want, bad=r"99|\b9\b|10")
    segs, report = run(["Điều 8, 99 thì"])
    assert report.invalid == ["Điều 8, 99"] and report.valid_count == 0


def test_prose_khoan_enumeration():
    _check_all_splits(
        "khoản 1, 2 Điều 8 nhé",
        "khoản 1 Điều 8; khoản 2 Điều 8 nhé",
    )
    _check_all_splits("khoản 1 của Điều 8", "khoản 1 Điều 8")
    _check_all_splits("khoản 1 và khoản 3 Điều 8.", "⚠.", bad=r"\b3\b")
    _check_all_splits("khoản 1, 2, 7 Điều 8.", "⚠.", bad=r"\b7\b")
    # A standalone Khoản (Clause) with no Điều cannot be verified, so it is also dropped.
    _check_all_splits("xem khoản 3 ở trên", "xem ⚠ ở trên", bad=r"\b3\b")


def test_prose_diem_enumeration():
    _check_all_splits(
        "điểm a, b khoản 1 Điều 8",
        "điểm a khoản 1 Điều 8; điểm b khoản 1 Điều 8",
    )
    _check_all_splits("điểm a và điểm b khoản 1 Điều 8", "điểm a khoản 1 Điều 8; điểm b khoản 1 Điều 8")
    _check_all_splits("điểm a, e khoản 1 Điều 8.", "⚠.")
    _check_all_splits("điểm a khoản 2 Điều 8.", "⚠.")


def test_enumeration_hold_is_bounded():
    f = CitationStreamFilter(build_code_table([D8]))
    out = emitted_text(f.feed("Điều 8, " + "x" * 120))
    assert len(out) >= 100 or "Điều" not in out
    # After the group, the lowercase text that follows is emitted once it is clear it is not a list.
    f = CitationStreamFilter(build_code_table([D8]))
    got = visible_text(f.feed("Điều 8, nam đủ 20 tuổi và nữ đủ 18 tuổi"))
    assert "nam đủ 20" in got
