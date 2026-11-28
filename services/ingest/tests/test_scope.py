"""Test reading scope files. No network."""
import pytest

from ingest.scope import ScopeError, load_scope


def test_hngd_co_du_5_id() -> None:
    scope = load_scope("hngd")
    assert scope.ids == {"36870", "47412", "97615", "179714", "181195", "178265", "132220"}
    assert scope.ma == "hngd"


def test_id_trung_bi_loi(tmp_path) -> None:
    (tmp_path / "x.toml").write_text(
        'ma = "x"\nten = "X"\nlinh_vuc = "x"\ntu_khoa_slug = []\n'
        '[[van_ban]]\nvbpl_id = "1"\nso_hieu = "a"\nvai_tro = "luat_goc"\n'
        '[[van_ban]]\nvbpl_id = "1"\nso_hieu = "b"\nvai_tro = "luat_goc"\n',
        encoding="utf-8",
    )
    with pytest.raises(ScopeError):
        load_scope("x", scope_dir=tmp_path)
