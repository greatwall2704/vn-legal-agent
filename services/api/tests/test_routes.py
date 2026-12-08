"""Tests the Task 5 routes (`/ask`, `/history`) and the Task 8 read routes, with a fake store and fake counter.

No DB needed, no Gemini calls.

Run: docker compose run --rm --no-deps -v "${PWD}/services/api:/app" api pytest -q tests/test_routes.py
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.config import get_settings
from app.llm.factory import make_counter
from app.web.history import HoiThoaiRow, chuan_bi_dieu
from app.web.routes import get_ask_deps, get_quota_counter, get_read_store, router
from tests.fakes import InMemoryLedger
from tests.test_pipeline import make_env

LID = str(uuid.uuid4())
RAW_MARKER = "[N1] THO-GOC-KHONG-DUOC-LO"


class FakeReadStore:
    """Replaces `PgReadStore`: returns preset data in the same shape as the real store."""

    def __init__(
        self,
        muc: list[HoiThoaiRow] | None = None,
        detail: dict[str, Any] | None = None,
        deleted: int = 0,
        article: dict[str, Any] | None = None,
        corpus: list[dict[str, Any]] | None = None,
    ) -> None:
        self._muc = muc or []
        self._detail = detail
        self._deleted = deleted
        self._article = article
        self._corpus = corpus or []

    def list_hoi_thoai(self, limit: int = 200) -> list[HoiThoaiRow]:
        return self._muc

    def get_hoi_thoai(self, hoi_thoai_id: str) -> dict[str, Any] | None:
        return self._detail

    def delete_hoi_thoai(self, hoi_thoai_id: str) -> int:
        return self._deleted

    def get_article(self, dieu_khoan_id: str) -> dict[str, Any] | None:
        return self._article

    def corpus_rows(self) -> list[dict[str, Any]]:
        return self._corpus


def _client(store: FakeReadStore | None = None, counter: Any = None) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    if store is not None:
        app.dependency_overrides[get_read_store] = lambda: store
    if counter is not None:
        app.dependency_overrides[get_quota_counter] = lambda: counter
    return TestClient(app)


def _ask_client(deps: Any) -> TestClient:
    app = FastAPI()
    app.include_router(router)
    app.dependency_overrides[get_ask_deps] = lambda: deps
    return TestClient(app)


def _detail_row(thu_tu: int = 1, cau_hoi: str = "Nam mấy tuổi kết hôn?") -> dict[str, Any]:
    return {
        "id": str(uuid.uuid4()),
        "thu_tu": thu_tu,
        "cau_hoi": cau_hoi,
        "tao_luc": datetime(2026, 11, 28, 3, 0, tzinfo=timezone.utc),
        "trang_thai": "xong",
        "loai_loi": None,
        "canh_bao_trich_dan": False,
        "tra_loi_doan": [{"loai": "chu", "text": "Nam đủ 20 tuổi."}],
        "model_soan": "gemini-4-hydrogen",
        "chi_tiet": {"nguong": -4.0, "dieu": []},
        # Present in the store data, but the route MUST filter it out (invariant: tra_loi_goc is not exposed through the API)
        "tra_loi_goc": RAW_MARKER,
    }


def _detail(luot: list[dict[str, Any]]) -> dict[str, Any]:
    return {"id": LID, "tieu_de": "Nam mấy tuổi kết hôn?", "luot": luot}


def test_get_history_groups() -> None:
    row = HoiThoaiRow(LID, "Nam mấy tuổi kết hôn?", 2, datetime(2026, 11, 28, 3, 0, tzinfo=timezone.utc), "xong", False)
    r = _client(FakeReadStore(muc=[row])).get("/history")
    assert r.status_code == 200
    body = r.json()
    assert "nhom" in body
    assert body["nhom"][0]["muc"][0]["so_luot"] == 2
    assert body["nhom"][0]["muc"][0]["tieu_de"] == "Nam mấy tuổi kết hôn?"


def test_get_muc_hides_raw_answer() -> None:
    r = _client(FakeReadStore(detail=_detail([_detail_row()]))).get(f"/history/{LID}")
    assert r.status_code == 200
    assert "tra_loi_goc" not in r.text
    assert RAW_MARKER not in r.text
    body = r.json()
    assert body["id"] == LID
    assert body["tieu_de"] == "Nam mấy tuổi kết hôn?"
    lan = body["luot"][0]
    assert lan["luu_y"].startswith("Thông tin chỉ mang tính tham khảo")
    assert lan["canh_bao_text"] is None
    assert lan["tra_loi_doan"] == [{"loai": "chu", "text": "Nam đủ 20 tuổi."}]


def test_history_detail_has_turns_without_tra_loi_goc() -> None:
    luot = [_detail_row(1, "Nam mấy tuổi kết hôn?"), _detail_row(2, "Còn nữ thì sao?")]
    r = _client(FakeReadStore(detail=_detail(luot))).get(f"/history/{LID}")
    assert r.status_code == 200
    assert RAW_MARKER not in r.text
    items = r.json()["luot"]
    assert [x["thu_tu"] for x in items] == [1, 2]
    assert [x["cau_hoi"] for x in items] == ["Nam mấy tuổi kết hôn?", "Còn nữ thì sao?"]
    for x in items:
        assert "tra_loi_goc" not in x


def test_get_muc_404() -> None:
    r = _client(FakeReadStore(detail=None)).get(f"/history/{LID}")
    assert r.status_code == 404
    assert r.json() == {"detail": "Không tìm thấy cuộc hội thoại"}


def test_get_muc_bad_uuid_422() -> None:
    assert _client(FakeReadStore()).get("/history/abc").status_code == 422


def test_history_delete_404_then_ok() -> None:
    r = _client(FakeReadStore(deleted=0)).delete(f"/history/{LID}")
    assert r.status_code == 404
    assert r.json() == {"detail": "Không tìm thấy cuộc hội thoại"}
    r = _client(FakeReadStore(deleted=1)).delete(f"/history/{LID}")
    assert r.status_code == 200
    assert r.json() == {"da_xoa": 1}


def test_ask_unknown_conversation_404() -> None:
    env = make_env()
    r = _ask_client(env.deps).post("/ask", json={"cau_hoi": "tuổi kết hôn", "hoi_thoai_id": str(uuid.uuid4())})
    assert r.status_code == 404
    assert r.json() == {"detail": "Không tìm thấy cuộc hội thoại"}
    assert env.store.created == []


def test_ask_bad_conversation_id_422() -> None:
    env = make_env()
    r = _ask_client(env.deps).post("/ask", json={"cau_hoi": "tuổi kết hôn", "hoi_thoai_id": "abc"})
    assert r.status_code == 422


def test_ask_existing_conversation_reports_turn() -> None:
    env = make_env()
    hid = str(uuid.uuid4())
    env.store.conversations[hid] = "Câu đầu"
    with _ask_client(env.deps).stream("POST", "/ask", json={"cau_hoi": "tuổi kết hôn", "hoi_thoai_id": hid}) as r:
        assert r.status_code == 200
        lines = list(r.iter_lines())
    data_line = lines[lines.index("event: lan_hoi") + 1]
    data = json.loads(data_line.removeprefix("data: "))
    assert data["hoi_thoai_id"] == hid
    assert data["thu_tu"] == 1


def test_article_bad_uuid_422() -> None:
    assert _client(FakeReadStore()).get("/articles/abc").status_code == 422


def test_article_404() -> None:
    assert _client(FakeReadStore(article=None)).get(f"/articles/{LID}").status_code == 404


def test_article_link_only_vbpl() -> None:
    raw_evil = {
        "dieu_khoan_id": LID, "nhan": "Điều 8", "ten_van_ban": "Luật", "so_hieu": "52/2014/QH13",
        "dieu_so": "8", "tieu_de": "t", "noi_dung": "n", "cau_truc": {}, "tinh_trang": "con_hieu_luc",
        "ghi_chu_hieu_luc": None, "tinh_trang_van_ban": "con_hieu_luc", "nguon_url": "http://evil",
    }
    evil = chuan_bi_dieu(raw_evil)
    r = _client(FakeReadStore(article=evil)).get(f"/articles/{LID}")
    assert r.status_code == 200
    assert r.json()["link_vbpl"] is None

    good = chuan_bi_dieu({**raw_evil, "nguon_url": "https://vbpl.vn/x/1"})
    r = _client(FakeReadStore(article=good)).get(f"/articles/{LID}")
    assert r.json()["link_vbpl"] == "https://vbpl.vn/x/1"


def test_quota_shape() -> None:
    counter = make_counter(get_settings(), InMemoryLedger())
    r = _client(counter=counter).get("/quota")
    assert r.status_code == 200
    body = r.json()
    assert body["soan"]["tong"] == 1060  # 3 Gemini x 20 + gpt-oss-120b 1000 (D-23)
    assert body["viet_lai"]["tong"] == 500
    assert body["soan"]["con_lai"] == 1060
    assert {m["model"] for m in body["models"]} >= set(get_settings().answer_models())


def test_meta_has_three_samples() -> None:
    corpus = [{"ten_ngan": "Luật Hôn nhân và gia đình 2014", "so_hieu": "52/2014/QH13", "loai": "luat"}]
    r = _client(FakeReadStore(corpus=corpus)).get("/meta")
    assert r.status_code == 200
    body = r.json()
    assert body["mo_ta_du_lieu"] == "Luật Hôn nhân và gia đình 2014"
    assert len(body["cau_hoi_mau"]) == 3
