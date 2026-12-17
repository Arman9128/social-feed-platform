"""Сквозные проверки через Nginx на поднятом стеке: docker compose run --rm tests"""

import io
import os
import time
import uuid
from concurrent.futures import ThreadPoolExecutor

import httpx
import pytest
import redis as redis_sync
from PIL import Image

SITE = "http://nginx"
THRESHOLD = int(os.environ["FANOUT_THRESHOLD"])
cache = redis_sync.from_url(os.environ["REDIS_URL"], decode_responses=True)


def eventually(check, timeout=10):
    deadline = time.time() + timeout
    while True:
        try:
            result = check()
            assert result
            return result
        except AssertionError:
            if time.time() > deadline:
                raise
            time.sleep(0.1)


class User:
    def __init__(self):
        self.username = "t_" + uuid.uuid4().hex[:12]
        self.http = httpx.Client(base_url=SITE + "/api", timeout=10)
        response = self.http.post(
            "/auth/register", json={"username": self.username, "password": "secret", "name": "Тест"})
        assert response.status_code == 201, response.text
        self.id = response.json()["id"]
        self.posts = []

    def post(self, body="текст", categories=(6,), files=()):
        response = self.http.post("/posts", data={"body": body, "category_ids": list(categories)}, files=files)
        assert response.status_code == 201, response.text
        self.posts.append(response.json()["id"])
        return self.posts[-1]

    def close(self):
        """Убрать за собой, чтобы тестовые посты не оставались в демо-лентах."""
        for post in self.posts:
            self.http.delete(f"/posts/{post}")
        self.http.close()

    def follow(self, key):
        assert self.http.put(f"/subscriptions/{key}").status_code == 204

    def unfollow(self, key):
        assert self.http.delete(f"/subscriptions/{key}").status_code == 204

    def feed(self, limit=20):
        ids, cursor = [], ""
        while cursor is not None:
            page = self.http.get("/feed", params={"cursor": cursor, "limit": limit}).json()
            ids += [p["id"] for p in page["items"]]
            cursor = page["next_cursor"]
        return ids


@pytest.fixture
def author():
    user = User()
    yield user
    user.close()


@pytest.fixture
def reader():
    user = User()
    yield user
    user.close()


# --- Лента -----------------------------------------------------------------------------------


def test_new_post_is_pushed_to_subscriber(author, reader):
    reader.follow(f"authors/{author.id}")
    assert reader.feed() == []
    post = author.post()
    eventually(lambda: reader.feed() == [post])
    assert cache.zscore(f"feed:{reader.id}", post), "пост обычного автора лежит в готовой ленте"


def test_category_post_is_read_from_category_list(author, reader):
    reader.follow("categories/5")
    reader.feed()
    post = author.post(categories=[5])
    eventually(lambda: reader.feed()[0] == post)
    assert cache.zscore(f"feed:{reader.id}", post) is None


def test_post_from_several_sources_is_shown_once(author, reader):
    for key in (f"authors/{author.id}", "categories/1", "categories/2"):
        reader.follow(key)
    post = author.post(categories=[1, 2])
    eventually(lambda: post in reader.feed())
    ids = reader.feed(limit=7)  # заодно листаем демо-посты: дублей нет и между страницами
    assert ids.count(post) == 1 and len(ids) == len(set(ids)) > 40


def test_subscription_backfills_and_unsubscription_cleans(author, reader):
    posts = [author.post(str(i)) for i in range(3)]
    reader.feed()
    reader.follow(f"authors/{author.id}")
    assert reader.feed() == posts[::-1], "сразу, без ожидания воркера"
    reader.follow("categories/6")
    reader.unfollow(f"authors/{author.id}")
    # Посты остались по подписке на категорию. В её список их вносит воркер, поэтому ждём
    eventually(lambda: set(posts) <= set(reader.feed()))
    reader.unfollow("categories/6")
    assert reader.feed() == []


def test_feed_survives_redis_loss_and_truncation(author, reader):
    posts = [author.post(str(i)) for i in range(12)][::-1]
    reader.follow(f"authors/{author.id}")
    assert reader.feed(limit=5) == posts
    cache.zremrangebyrank(f"feed:{reader.id}", 0, 7)  # остались 5 верхних, как после обрезки
    assert reader.feed(limit=5) == posts, "продолжение взято из PostgreSQL"
    cache.delete(f"feed:{reader.id}", f"src:a:{author.id}", f"subs:{reader.id}")
    assert reader.feed(limit=5) == posts


def test_big_author_is_not_fanned_out(reader):
    big = httpx.get(SITE + "/api/public/users/sky_daily").json()
    assert big["followers_count"] >= THRESHOLD
    reader.follow(f"authors/{big['id']}")
    assert big["posts"]["items"][0]["id"] in reader.feed()
    assert cache.zrange(f"feed:{reader.id}", 0, -1) == ["0"]


def in_app(scenario):
    """Выполнить код приложения напрямую: для состояний, которых через API не добиться."""
    import asyncio

    from app import db

    async def run():
        await db.connect(max_size=2)
        try:
            async with db.pool.acquire() as conn:
                return await scenario(conn)
        finally:
            await db.close()

    return asyncio.run(run())


def test_author_returns_to_push_without_losing_posts(author, reader):
    from app import timeline, worker

    reader.follow(f"authors/{author.id}")
    reader.feed()
    # Дождаться счётчика: иначе воркер увидит «крупного» автора с одним подписчиком и вернёт режим сам
    eventually(lambda: in_app(lambda conn: conn.fetchval(
        "SELECT followers_count FROM users WHERE id = $1", author.id)) == 1)

    async def become_big(conn):
        await timeline.pull_authors()
        await conn.execute("UPDATE users SET fanout_mode = 'pull' WHERE id = $1", author.id)
        await timeline.db.redis.sadd(timeline.PULL_AUTHORS, author.id)

    in_app(become_big)
    post = author.post()
    eventually(lambda: reader.feed() == [post])
    assert cache.zscore(f"feed:{reader.id}", post) is None, "пока автор крупный, в ленты не пишем"

    in_app(lambda conn: worker.switch_mode(
        conn, {"id": author.id, "followers_count": 1, "fanout_mode": "pull"}))
    assert cache.zscore(f"feed:{reader.id}", post), "пост дозаписан в готовую ленту"
    assert reader.feed() == [post]


def test_backfill_does_not_make_holes_in_truncated_feed(author, reader):
    other = User()
    try:
        old = author.post("старый")
        middle = other.post("между")
        fresh = [other.post(str(i)) for i in range(3)][::-1]
        reader.follow(f"authors/{other.id}")
        assert reader.feed() == [*fresh, middle]
        cache.zremrangebyrank(f"feed:{reader.id}", 0, 1)  # обрезана: остались три верхних
        reader.follow(f"authors/{author.id}")
        assert cache.zscore(f"feed:{reader.id}", old) is None
        assert reader.feed(limit=2) == [*fresh, middle, old]
    finally:
        other.close()


def test_deleted_post_disappears(author, reader):
    reader.follow(f"authors/{author.id}")
    post = author.post()
    eventually(lambda: reader.feed() == [post])
    assert httpx.get(f"{SITE}/post/{post}").status_code == 200
    assert reader.http.delete(f"/posts/{post}").status_code == 404, "чужой пост удалить нельзя"
    assert author.http.delete(f"/posts/{post}").status_code == 204
    assert reader.feed() == []
    eventually(lambda: httpx.get(f"{SITE}/post/{post}").status_code == 404)


def test_follow_form_works_without_js(author, reader):
    def submit(referer):
        return reader.http.post(
            f"/subscriptions/authors/{author.id}", headers={"Referer": referer}).headers["location"]

    page = f"/profile/{author.username}"
    assert submit(SITE + page) == page
    assert submit("https://evil.example//evil.example/x") == "/feed"
    assert reader.http.get(f"/subscriptions/state?keys=authors/{author.id}").json() == {f"authors/{author.id}": True}
    assert httpx.post(f"{SITE}/api/subscriptions/authors/{author.id}").headers["location"] == "/login"


def test_repeated_follow_is_counted_once(author, reader):
    for _ in range(5):
        reader.follow(f"authors/{author.id}")
    count = lambda: httpx.get(f"{SITE}/api/public/users/{author.username}", params={}).json()["followers_count"]
    eventually(lambda: count() == 1, timeout=15)


# --- Публикация ------------------------------------------------------------------------------


def test_photo_is_processed_before_publication(author):
    raw = io.BytesIO()
    Image.new("RGB", (1600, 1200), "teal").save(raw, "PNG")
    post = author.post(files=[("files", ("a.png", raw.getvalue(), "image/png"))])
    eventually(lambda: author.http.get(f"/posts/{post}/status").json()["status"] == "published", 20)
    image = author.http.get(f"/public/posts/{post}").json()["media"][0]
    assert image["widths"] == [360, 720, 1080]
    response = httpx.get(f"{SITE}{image['base']}/w720.avif")
    assert response.status_code == 200 and "immutable" in response.headers["cache-control"]


def test_avif_photo_is_not_taken_for_video(author):
    raw = io.BytesIO()
    Image.new("RGB", (800, 600), "teal").save(raw, "AVIF")
    post = author.post(files=[("files", ("a.avif", raw.getvalue(), "image/avif"))])
    eventually(lambda: author.http.get(f"/posts/{post}/status").json()["status"] == "published", 20)
    assert author.http.get(f"/public/posts/{post}").json()["media"][0]["kind"] == "image"


def test_bad_input_is_rejected(author):
    send = lambda **kw: author.http.post("/posts", **kw).status_code
    assert send(data={"body": "x"}) == 422
    assert send(data={"body": "x", "category_ids": [999]}) == 422
    assert send(data={"category_ids": [1]}, files=[("files", ("a.jpg", b"<script>", "image/jpeg"))]) == 415
    heic = b"\x00\x00\x00\x18ftypheic" + bytes(100)
    assert send(data={"category_ids": [1]}, files=[("files", ("a.heic", heic, "image/heic"))]) == 415
    assert author.http.put(f"/subscriptions/authors/{author.id}").status_code == 422
    assert author.http.put("/subscriptions/authors/999999999").status_code == 404
    assert author.http.get("/feed?cursor=oops").status_code == 422


def test_foreign_origin_is_rejected(author):
    response = author.http.put("/subscriptions/categories/1", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


# --- Кэш страниц -----------------------------------------------------------------------------


def test_public_page_is_cached_and_impersonal(author):
    post = author.post("уникальный текст")
    url = f"{SITE}/post/{post}"
    first = author.http.get(f"{url}?utm_source=a")
    second = httpx.get(f"{url}?fbclid=b")
    assert (first.headers["x-cache"], second.headers["x-cache"]) == ("MISS", "HIT")
    assert first.text == second.text and "уникальный текст" in second.text
    assert "set-cookie" not in first.headers
    # Выдуманный хеш Next.js отклоняет редиректом. Главное: вместо RSC не пришёл HTML из кэша
    rsc = httpx.get(f"{url}?_rsc=abc", headers={"RSC": "1"})
    assert rsc.status_code == 307 and "text/html" not in rsc.headers.get("content-type", "")
    assert "text/html" in httpx.get(url).headers["content-type"]


def test_compression_does_not_leak_from_cache(author):
    url = f"{SITE}/post/{author.post()}"
    assert httpx.get(url, headers={"Accept-Encoding": "gzip"}).headers["content-encoding"] == "gzip"
    assert "content-encoding" not in httpx.get(url, headers={"Accept-Encoding": "identity"}).headers


def test_guests_do_not_reach_private_api():
    for path in ("me", "feed", "subscriptions/state?keys=authors/1"):
        response = httpx.get(f"{SITE}/api/{path}")
        assert response.status_code == 401 and "nginx" in response.text
    assert httpx.get(f"{SITE}/metrics").status_code == 404


def test_missing_pages_are_404():
    for path in ("post/1", "post/abc", "post/" + "9" * 25, "profile/nobody_here", "category/nope"):
        assert httpx.get(f"{SITE}/{path}").status_code == 404, path


# --- Комментарии -----------------------------------------------------------------------------


@pytest.fixture
def chaos():
    set_delay = lambda ms: httpx.post(f"http://comments:8001/chaos?delay_ms={ms}").raise_for_status()
    yield set_delay
    set_delay(0)
    time.sleep(10.5)  # выключатель замыкается не сразу


def test_comment_retry_does_not_duplicate(author):
    post, body = author.post(), {"body": "привет", "idempotency_key": str(uuid.uuid4())}
    author.http.get(f"/public/posts/{post}/comments")  # в общий кэш попал пустой список
    ids = {author.http.post(f"/posts/{post}/comments", json=body).json()["id"] for _ in range(3)}
    assert len(ids) == 1
    assert author.http.get(f"/posts/{post}/comments").json()["total"] == 1, "автор видит свой сразу"


def test_bad_ids_do_not_open_the_breaker(author):
    url = "http://api:8000/api/public/posts/{}/comments"
    for i in range(30):
        assert httpx.get(url.format(f"{'9' * 25}{i}")).status_code == 422
    assert httpx.get(url.format(author.post())).json()["status"] == "fresh"


def test_slow_comments_do_not_slow_the_page(author, chaos):
    url = "http://api:8000/api/public/posts/{}/comments"  # мимо Nginx, чтобы видеть сам бэкенд
    known = author.post()
    author.http.post(f"/posts/{known}/comments", json={"body": "из копии", "idempotency_key": str(uuid.uuid4())})
    assert httpx.get(url.format(known)).json()["status"] == "fresh"
    posts = [author.post(str(i)) for i in range(3)]
    chaos(3000)

    stale = httpx.get(url.format(known)).json()
    assert stale["status"] == "stale" and stale["items"][0]["body"] == "из копии"

    for post in posts:  # холодный кэш: худший случай для гостя
        started = time.time()
        response = httpx.get(f"{SITE}/post/{post}")
        assert response.status_code == 200 and "временно недоступны" in response.text
        assert time.time() - started < 1.5

    # Воркер не спешит и получает копию там, где пользовательский запрос не успел
    eventually(lambda: cache.exists(f"comments:{posts[0]}"), 15)

    def breaker_is_open():
        """Выключатель у каждого процесса API свой: нагружаем, пока не разомкнутся все."""
        with ThreadPoolExecutor(40) as threads:
            list(threads.map(lambda _: httpx.get(url.format(known), timeout=10), range(200)))
        for _ in range(10):
            started = time.time()
            assert httpx.get(url.format(known)).json()["status"] == "stale"
            assert time.time() - started < 0.2, "выключатель разомкнут, сервис не ждём"
        return True

    eventually(breaker_is_open, 30)


def test_burst_waits_for_redis_instead_of_failing(reader):
    reader.follow("categories/1")
    session = {"session": reader.http.cookies["session"]}
    with httpx.Client(cookies=session, timeout=20, limits=httpx.Limits(max_connections=300)) as http:
        with ThreadPoolExecutor(300) as threads:
            codes = list(threads.map(lambda _: http.get("http://api:8000/api/feed").status_code, range(900)))
    assert set(codes) == {200}
