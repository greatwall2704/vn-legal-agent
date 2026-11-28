"""Parity with the values in the README of BAAI/bge-m3 and bge-reranker-v2-m3.
Run while the embedder server is running: docker compose exec embedder pytest -q -m model
The reference values were measured in fp16, so tolerances are used."""
import json
import math
import unicodedata
import urllib.request

import pytest

pytestmark = pytest.mark.model

BASE = "http://127.0.0.1:8001"

def _post(path: str, payload: dict) -> dict:
    req = urllib.request.Request(BASE + path, data=json.dumps(payload).encode("utf-8"),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=300) as resp:
        return json.loads(resp.read().decode("utf-8"))

def _dot(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b))

def _sparse_dict(item: dict) -> dict[int, float]:
    sp = item["sparse"]
    return dict(zip(sp["indices"], sp["values"]))

SENTENCES_1 = ["What is BGE M3?", "Defination of BM25"]
SENTENCES_2 = [
    "BGE M3 is an embedding model supporting dense retrieval, lexical matching and multi-vector interaction.",
    "BM25 is a bag-of-words retrieval function that ranks a set of documents based on the query terms appearing in each document",
]

@pytest.fixture(scope="module")
def embeds():
    r1 = _post("/embed", {"texts": SENTENCES_1, "max_length": 2048})
    r2 = _post("/embed", {"texts": SENTENCES_2, "max_length": 2048})
    return r1["data"], r2["data"]

def test_dense_ma_tran_tich_vo_huong(embeds):
    e1, e2 = embeds
    expected = [[0.6265, 0.3477], [0.3499, 0.678]]
    for i in range(2):
        for j in range(2):
            got = _dot(e1[i]["dense"], e2[j]["dense"])
            assert got == pytest.approx(expected[i][j], abs=0.01)

def test_lexical_score(embeds):
    e1, e2 = embeds
    q, d = _sparse_dict(e1[0]), _sparse_dict(e2[0])
    score = sum(w * d[t] for t, w in q.items() if t in d)
    assert score == pytest.approx(0.1955, abs=0.01)

def test_lexical_cung_cau_bang_khong(embeds):
    e1, _ = embeds
    q0, q1 = _sparse_dict(e1[0]), _sparse_dict(e1[1])
    assert sum(w * q1[t] for t, w in q0.items() if t in q1) == pytest.approx(0.0, abs=1e-9)

def test_reranker_panda():
    r = _post("/rerank", {"query": "what is panda?",
                          "documents": ["hi", "The giant panda (Ailuropoda melanoleuca), sometimes called a panda bear or simply panda, is a bear species endemic to China."]})
    assert r["scores"][0] == pytest.approx(-8.1875, abs=0.15)
    assert r["scores"][1] == pytest.approx(5.2617, abs=0.15)

def test_nfc_va_nfd_cho_cung_dense():
    text = "Điều kiện kết hôn"
    nfd = unicodedata.normalize("NFD", text)
    assert nfd != unicodedata.normalize("NFC", text)   # make sure the NFD input really differs
    a = _post("/embed", {"texts": [nfd], "return_sparse": False})["data"][0]["dense"]
    b = _post("/embed", {"texts": [unicodedata.normalize("NFC", text)], "return_sparse": False})["data"][0]["dense"]
    assert all(math.isclose(x, y, abs_tol=1e-5) for x, y in zip(a, b))
