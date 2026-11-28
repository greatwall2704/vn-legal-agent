"""Shared fixtures: sample HTML of three verified documents (Luật 52, NĐ 126, TTLT 01)."""
from collections.abc import Callable
from pathlib import Path

import pytest

FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def page_html() -> Callable[[int], str]:
    """Return a function that takes a vbpl_id and reads tests/fixtures/vbpl_<id>.html (UTF-8)."""

    def _load(vbpl_id: int) -> str:
        return (FIXTURES_DIR / f"vbpl_{vbpl_id}.html").read_text(encoding="utf-8")

    return _load


@pytest.fixture(scope="session")
def parsed_doc() -> Callable[[int], "ParsedDocument"]:
    """Return a function that takes a vbpl_id, parses the full fixture text, and caches the result for the test session."""
    from ingest.provisions import parse_provisions
    from ingest.rsc import parse_vbpl_page

    cache: dict[int, object] = {}

    def _parse(vbpl_id: int):
        if vbpl_id not in cache:
            html = (FIXTURES_DIR / f"vbpl_{vbpl_id}.html").read_text(encoding="utf-8")
            cache[vbpl_id] = parse_provisions(parse_vbpl_page(html).content_html or "")
        return cache[vbpl_id]

    return _parse
