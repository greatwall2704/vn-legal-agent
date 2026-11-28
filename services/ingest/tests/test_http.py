"""Test URL blocking and request delays. No network."""
import pytest
from pydantic import ValidationError

from ingest.config import Settings
from ingest.http import ForbiddenUrlError, RateLimiter, check_url_allowed


@pytest.mark.parametrize("url", [
    "https://vbpl.vn/van-ban/chi-tiet/luat-hon-nhan-va-gia-dinh-so-52-2014-qh13--36870",
    "https://vbpl.vn/sitemap.xml",
    "https://vbpl.vn/sitemap/1.xml",
    "https://vbpl.vn/robots.txt",
])
def test_cho_qua_duong_dan_duoc_phep(url: str) -> None:
    check_url_allowed(url)


@pytest.mark.parametrize("url", [
    "https://vbpl.vn/api/x",
    "https://vbpl-bientap-gateway.moj.gov.vn/api/x",
    "http://vbpl.vn/van-ban/chi-tiet/x--1",
    "https://vbpl.vn/van-ban/trung-uong",
    "https://phapdien.moj.gov.vn/",
    "https://thuvienphapluat.vn/x",
])
def test_chan_url_ngoai_pham_vi(url: str) -> None:
    with pytest.raises(ForbiddenUrlError):
        check_url_allowed(url)


def test_rate_limiter_giu_giay_toi_thieu() -> None:
    now = [0.0]
    sleeps: list[float] = []
    limiter = RateLimiter(3.0, clock=lambda: now[0], sleep=sleeps.append)
    limiter.wait()          # first call: no sleep
    now[0] += 1.0
    limiter.wait()          # 1 second later, need to sleep about 2 more seconds
    assert len(sleeps) == 1
    assert abs(sleeps[0] - 2.0) < 1e-9
    now[0] += 5.0
    limiter.wait()          # 5 seconds have passed, no more sleep
    assert len(sleeps) == 1


def test_settings_chan_giay_duoi_2() -> None:
    with pytest.raises(ValidationError):
        Settings(postgres_user="u", postgres_password="p", postgres_db="d", ingest_min_delay_s=1)
