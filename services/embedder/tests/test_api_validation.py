"""Tests input validation and the no-model state. No real model is loaded: TestClient does not run lifespan
when `with` is not used, so STATE is not loaded."""
import pytest
from fastapi.testclient import TestClient

from app.main import STATE, app

@pytest.fixture
def client():
    STATE.embedder = None
    STATE.reranker = None
    yield TestClient(app)
    STATE.embedder = None
    STATE.reranker = None

class FakeEmbedder:
    def encode(self, texts, max_length, return_dense=True, return_sparse=True):
        raise AssertionError("không được gọi trong test validation")

    def count_tokens(self, texts):
        return [1 for _ in texts]

def test_texts_rong_tra_422(client):
    r = client.post("/embed", json={"texts": []})
    assert r.status_code == 422

def test_65_text_tra_422(client):
    r = client.post("/embed", json={"texts": ["a"] * 65})
    assert r.status_code == 422

def test_text_toan_khoang_trang_tra_422(client):
    r = client.post("/embed", json={"texts": ["   "]})
    assert r.status_code == 422

def test_chua_co_model_tra_503(client):
    r = client.post("/embed", json={"texts": ["xin chào"]})
    assert r.status_code == 503

def test_tokens_chua_co_model_tra_503(client):
    r = client.post("/tokens", json={"texts": ["xin chào"]})
    assert r.status_code == 503

def test_rerank_chua_co_reranker_tra_503(client):
    r = client.post("/rerank", json={"query": "q", "documents": ["d"]})
    assert r.status_code == 503

def test_query_rong_tra_422(client):
    STATE.reranker = object()   # only to get past the 503 check; validation runs before the handler
    r = client.post("/rerank", json={"query": "   ", "documents": ["d"]})
    assert r.status_code == 422

def test_tokens_dung_fake(client):
    STATE.embedder = FakeEmbedder()
    r = client.post("/tokens", json={"texts": ["a", "b"]})
    assert r.status_code == 200
    assert r.json() == {"counts": [1, 1]}
