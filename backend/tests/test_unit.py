import asyncio

import httpx
import pytest

from app import media, worker
from app.comments_client import CircuitBreaker


def test_breaker_opens_probes_and_recovers():
    now = [0.0]
    b = CircuitBreaker(clock=lambda: now[0])
    for i in range(19):
        b.record(i % 2 == 0)
    assert b.allows(), "меньше 20 вызовов: данных мало"
    b.record(False)
    assert not b.allows()
    now[0] = 11
    assert b.allows() and not b.allows(), "пропускаем ровно одну пробу"
    b.record(False)
    assert not b.allows()
    now[0] = 22
    assert b.allows()
    b.record(True)
    assert b.allows() and b.allows()


def test_old_failures_leave_the_window():
    now = [0.0]
    b = CircuitBreaker(clock=lambda: now[0])
    for _ in range(19):
        b.record(False)
    now[0] = 11
    b.record(False)
    assert b.allows()


def test_image_variants(tmp_path):
    from PIL import Image

    def widths(width):
        return media.write_variants(Image.new("RGB", (width, 100)), tmp_path / str(width))["widths"]

    assert widths(200) == [200]
    assert widths(500) == [360, 500]
    assert widths(1080) == [360, 720, 1080]
    assert widths(3000) == [360, 720, 1080]
    assert (tmp_path / "3000/w1080.avif").stat().st_size


def test_container_brand_separates_photo_from_video():
    head = lambda brand: b"\x00\x00\x00\x18ftyp" + brand + bytes(4)
    for brand in (b"avif", b"heic", b"mif1"):
        assert media.video_extension(head(brand)) is None
    for brand in (b"isom", b"mp42", b"qt  "):
        assert media.video_extension(head(brand)) == "mp4"


@pytest.mark.parametrize("status, x_cache, refreshed", [
    (404, None, True),       # удалённый пост: 404 сохранён вместо копии
    (200, "BYPASS", True),
    (200, "STALE", False),   # Next.js не ответил, в кэше старая копия
    (504, None, False),
])
def test_cache_refresh_is_verified(monkeypatch, status, x_cache, refreshed):
    async def get(self, url, **_):
        return httpx.Response(status, headers={"X-Cache": x_cache} if x_cache else {})

    monkeypatch.setattr(httpx.AsyncClient, "get", get)
    if refreshed:
        asyncio.run(worker.refresh_pages("/post/1"))
    else:
        with pytest.raises(worker.CacheNotRefreshed):
            asyncio.run(worker.refresh_pages("/post/1"))


def test_deletion_is_retried_until_it_succeeds():
    assert [worker.retry_delay("post.published", n) for n in range(1, 6)] == [1, 2, 4, 8, None]
    assert worker.retry_delay("post.deleted", 5) == 16
    assert worker.retry_delay("post.deleted", 10_000) == 60
