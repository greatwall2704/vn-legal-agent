"""Test RSC decoding on three real fixtures and on a synthetic payload."""
import json

import pytest

from ingest.rsc import RscError, parse_vbpl_page, resolve_ref


@pytest.mark.parametrize(
    ("vbpl_id", "doc_num", "eff_code", "article_count", "legal_force"),
    [
        (36870, "52/2014/QH13", "CHL", 133, "InForce"),
        (47412, "126/2014/NĐ-CP", "HHL1P", 67, "PartiallyInForce"),
        (97615, "01/2016/TTLT-TANDTC-VKSNDTC-BTP", "CHL", 9, "InForce"),
    ],
)
def test_fixture_pages_decode(page_html, vbpl_id, doc_num, eff_code, article_count, legal_force):
    page = parse_vbpl_page(page_html(vbpl_id))
    assert str(page.doc["id"]) == str(vbpl_id)
    assert page.doc["docNum"] == doc_num
    assert page.doc["effStatus"]["code"] == eff_code
    assert page.content_html is not None
    assert page.content_html.count('class="prov-article"') == article_count
    assert page.jsonld is not None
    assert page.jsonld["legislationLegalForce"] == legal_force


def _build_html(text: str) -> str:
    """Build HTML with Vietnamese text passing through two push tags, cut at byte 40 (not in the middle of a character)."""
    n = len(text.encode("utf-8"))
    flight = (
        '0:["$","div",null,{}]\n'
        f"2b:T{n:x},{text}"
        'd:{"initialDoc":{"id":"1","documentContent":{"content":"$2b"}}}\n'
    )
    prefix = flight.encode("utf-8")[:40].decode("utf-8", errors="ignore")
    rest = flight[len(prefix):]
    assert flight.startswith(prefix)
    scripts = [
        f"<script>self.__next_f.push({json.dumps([1, prefix], ensure_ascii=False)})</script>",
        f"<script>self.__next_f.push({json.dumps([1, rest], ensure_ascii=False)})</script>",
        "<script>self.__next_f.push([2,null])</script>",
    ]
    return "<html><body>" + "".join(scripts) + "</body></html>"


def test_synthetic_text_record_roundtrip():
    text = "Chương I<br>PHẠM VI ĐIỀU CHỈNH\nĐiều 1. Phạm vi điều chỉnh\nKhoản 1. Quy định về hôn nhân và gia đình, đăng ký kết hôn."
    html = _build_html(text)
    page = parse_vbpl_page(html)
    assert page.content_html == text


def test_html_without_initial_doc_raises():
    html = '<html><script>self.__next_f.push([1,"0:[\\"$\\",\\"div\\",null,{}]\\n"])</script></html>'
    with pytest.raises(RscError):
        parse_vbpl_page(html)


def test_resolve_ref_double_dollar_is_literal():
    assert resolve_ref("$$abc", {}) == "$abc"
