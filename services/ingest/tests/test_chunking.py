"""Test chunk splitting by Khoản, citations and deterministic uuids."""
import uuid

from ingest.chunking import (
    article_uuid,
    chunk_article,
    chunk_uuid,
    estimate_tokens,
)
from ingest.provisions import Article, Clause

LUAT_HNGD = "Luật Hôn nhân và gia đình 2014"


def _article_by_no(parsed_doc, vbpl_id, dieu_so):
    return next(a for a in parsed_doc(vbpl_id).articles if a.dieu_so == dieu_so)


def test_dieu8_single_chunk(parsed_doc):
    a = _article_by_no(parsed_doc, 36870, "8")
    chunks = chunk_article(a, LUAT_HNGD)
    assert len(chunks) == 1
    assert chunks[0].trich_dan == "Điều 8 Luật Hôn nhân và gia đình 2014"
    assert chunks[0].khoan_so is None


def test_dieu3_split_by_clause(parsed_doc):
    a = _article_by_no(parsed_doc, 36870, "3")
    chunks = chunk_article(a, LUAT_HNGD)
    assert len(chunks) == len(a.clauses) >= 2
    for ch in chunks:
        assert ch.noi_dung.startswith(a.heading + "\n" + a.intro[0])
    assert chunks[0].trich_dan.startswith("khoản 1 Điều 3")


def test_long_article_without_clauses_is_one_chunk():
    a = Article(dieu_so="1", heading="Điều 1. Dài", tieu_de="Dài", prov_id=None, thu_tu=1,
                intro=[" ".join(["từ"] * 600)])
    chunks = chunk_article(a, LUAT_HNGD)
    assert len(chunks) == 1
    assert chunks[0].so_token > 512


def test_long_intro_gets_own_chunk():
    intro = " ".join(["từ"] * 200)          # > 128 estimated tokens -> not merged into the prefix
    a = Article(dieu_so="2", heading="Điều 2. Mở", tieu_de="Mở", prov_id=None, thu_tu=1, intro=[intro],
                clauses=[Clause("1", None, ["1. " + " ".join(["a"] * 40)]),
                         Clause("2", None, ["2. " + " ".join(["b"] * 40)])])
    chunks = chunk_article(a, LUAT_HNGD, max_tokens=100)
    assert chunks[0].vi_tri == 0
    assert chunks[0].khoan_so is None
    assert [c.vi_tri for c in chunks] == [0, 1, 2]


def test_uuid_is_deterministic():
    a1 = article_uuid("36870", "8", 1)
    assert a1 == article_uuid("36870", "8", 1)
    assert a1 != article_uuid("36870", "8", 2)
    assert isinstance(a1, uuid.UUID)
    c1 = chunk_uuid(a1, 0)
    assert c1 == chunk_uuid(a1, 0)
    assert c1 != chunk_uuid(a1, 1)


def test_estimate_tokens_known_value():
    assert estimate_tokens("Điều 8. Điều kiện kết hôn") == 10
