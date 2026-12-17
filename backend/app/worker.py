"""Разбор outbox: обработка медиа, раскладка по лентам, счётчики, сброс кэша Nginx."""

import asyncio
import logging
import shutil
import signal
from collections import Counter

import httpx

from . import comments_client, config, db, media, timeline
from .posts import publish

log = logging.getLogger("worker")
MAX_ATTEMPTS = 5
RETRY_FOREVER = {"post.deleted"}  # удалённое не должно остаться в кэше, сколько бы ни лежал Next.js
stop = asyncio.Event()


# --- Обработчики событий. Каждый безопасно выполнить повторно -----------------------------------


async def process_media(conn, post_id: int):
    raw = config.RAW_DIR / str(post_id)
    result = []
    for index, file in enumerate(sorted(raw.iterdir())):
        info = await asyncio.to_thread(media.process, file, config.MEDIA_DIR / str(post_id) / str(index))
        result.append({**info, "base": f"/media/{post_id}/{index}"})
    await conn.execute("UPDATE posts SET media = $2 WHERE id = $1", post_id, result)
    await publish(conn, post_id)


async def fan_out(conn, post_id: int):
    post = await conn.fetchrow(
        """SELECT p.author_id, p.published_at, p.category_ids, u.username FROM posts p
           JOIN users u ON u.id = p.author_id WHERE p.id = $1 AND p.status = 'published'""",
        post_id,
    )
    if not post:
        return  # успели удалить
    item = [(db.to_ms(post["published_at"]), post_id)]
    author_id = post["author_id"]
    await timeline.add(
        [timeline.author_key(author_id), *map(timeline.category_key, post["category_ids"])], item
    )
    if author_id not in await timeline.pull_authors():
        async for users in subscribers(conn, author_id):
            await timeline.add([timeline.feed_key(u) for u in users], item)
    try:
        await refresh_pages(f"/profile/{post['username']}", "/")
    except CacheNotRefreshed as error:
        log.warning("%s", error)  # не страшно: новый пост появится, когда копия устареет по TTL


async def subscribers(conn, author_id: int):
    last = 0
    while True:
        rows = await conn.fetch(
            """SELECT user_id FROM author_subscriptions
               WHERE author_id = $1 AND user_id > $2 ORDER BY user_id LIMIT 1000""",
            author_id, last,
        )
        if not rows:
            return
        yield [r["user_id"] for r in rows]
        last = rows[-1]["user_id"]


async def forget_post(conn, post_id: int):
    await db.redis.delete(f"post:{post_id}")
    row = await conn.fetchrow(
        """SELECT u.username, p.category_ids FROM posts p JOIN users u ON u.id = p.author_id
           WHERE p.id = $1""", post_id)
    slugs = await conn.fetch("SELECT slug FROM categories WHERE id = ANY($1)", row["category_ids"])
    shutil.rmtree(config.MEDIA_DIR / str(post_id), ignore_errors=True)
    shutil.rmtree(config.RAW_DIR / str(post_id), ignore_errors=True)
    await refresh_pages(
        f"/post/{post_id}", f"/profile/{row['username']}", "/", *(f"/category/{r['slug']}" for r in slugs)
    )


async def subscription_changed(conn, user_id: int, kind: str, target_id: int, follow: bool):
    # API уже сделал это сразу. Повтор нужен, если процесс упал или параллельный запрос
    # успел вернуть в кэш старый список подписок.
    await db.redis.delete(f"subs:{user_id}")
    if kind != "authors":
        return
    actual = await conn.fetchval(
        "SELECT EXISTS (SELECT 1 FROM author_subscriptions WHERE user_id = $1 AND author_id = $2)",
        user_id, target_id,
    )
    await (timeline.on_subscribed if actual else timeline.on_unsubscribed)(user_id, target_id)


HANDLERS = {
    "media.process": process_media,
    "post.published": fan_out,
    "post.deleted": forget_post,
    "subscription.changed": subscription_changed,
}


# --- Счётчики и режим автора ---------------------------------------------------------------------


async def apply_counters(conn, deltas: Counter):
    """Одно обновление на автора за пачку, а не одно на подписку: меньше борьбы за строку."""
    for (kind, target_id), delta in sorted(deltas.items()):
        if not delta:
            continue
        table = "users" if kind == "authors" else "categories"
        row = await conn.fetchrow(
            f"UPDATE {table} SET followers_count = followers_count + $2 WHERE id = $1 RETURNING *",
            target_id, delta,
        )
        if kind == "authors":
            await switch_mode(conn, row)


async def switch_mode(conn, author):
    count, mode = author["followers_count"], author["fanout_mode"]
    if mode == "push" and count >= config.FANOUT_THRESHOLD:
        await timeline.pull_authors()  # убедиться, что множество загружено, прежде чем дополнять
        await conn.execute("UPDATE users SET fanout_mode = 'pull' WHERE id = $1", author["id"])
        await db.redis.sadd(timeline.PULL_AUTHORS, author["id"])
        log.info("author %s: push -> pull (%s)", author["id"], count)
    elif mode == "pull" and count < config.FANOUT_THRESHOLD * 0.7:
        # Дозапись в ленты дважды. До переключения: чтобы посты не исчезали на время работы.
        # После: чтобы не потерять пост, вышедший между дозаписью и переключением.
        await backfill_subscribers(conn, author["id"])
        await conn.execute("UPDATE users SET fanout_mode = 'push' WHERE id = $1", author["id"])
        await db.redis.srem(timeline.PULL_AUTHORS, author["id"])
        await backfill_subscribers(conn, author["id"])
        log.info("author %s: pull -> push (%s)", author["id"], count)


async def backfill_subscribers(conn, author_id: int):
    posts = await timeline.author_posts(author_id)
    async for users in subscribers(conn, author_id):
        await timeline.add([timeline.feed_key(u) for u in users], posts)


# --- Кэш Nginx -----------------------------------------------------------------------------------


class CacheNotRefreshed(Exception):
    pass


async def refresh_pages(*paths: str):
    """Nginx обходит кэш и сохраняет новый ответ, в том числе 404. Если хотя бы одна страница
    не обновилась, бросает CacheNotRefreshed: ответ 5xx в кэш не попадает, там осталась старая копия."""
    async with httpx.AsyncClient(timeout=3) as http:
        requests = [
            http.get(node + path, headers={"X-Cache-Refresh": config.CACHE_REFRESH_SECRET})
            for node in config.NGINX_NODES for path in paths
        ]
        results = await asyncio.gather(*requests, return_exceptions=True)
    failed = [
        repr(r) for r in results
        if isinstance(r, BaseException) or not (r.status_code == 404 or r.headers.get("x-cache") == "BYPASS")
    ]
    if failed:
        raise CacheNotRefreshed(f"cache refresh failed: {', '.join(failed)}")


# --- Циклы ---------------------------------------------------------------------------------------


def retry_delay(topic: str, attempt: int) -> int | None:
    """Через сколько секунд повторить после неудачной попытки номер attempt. None: больше не пробуем."""
    if attempt >= MAX_ATTEMPTS and topic not in RETRY_FOREVER:
        return None
    return min(2 ** min(attempt - 1, 10), 60)


async def handle_batch(topics: list[str], limit: int) -> int:
    async with db.pool.acquire() as conn, conn.transaction():
        # SKIP LOCKED позволяет запустить несколько воркеров: они берут разные события
        events = await conn.fetch(
            """SELECT * FROM outbox WHERE topic = ANY($1) AND run_at <= now()
               ORDER BY id LIMIT $2 FOR UPDATE SKIP LOCKED""",
            topics, limit,
        )
        deltas: Counter = Counter()
        for event in events:
            topic, payload = event["topic"], event["payload"]
            try:
                async with conn.transaction():
                    await HANDLERS[topic](conn, **payload)
            except Exception:
                attempt = event["attempts"] + 1
                log.exception("%s %s failed, attempt %s", topic, payload, attempt)
                if (delay := retry_delay(topic, attempt)) is not None:
                    await conn.execute(
                        """UPDATE outbox SET attempts = attempts + 1,
                           run_at = now() + make_interval(secs => $2 + random()) WHERE id = $1""",
                        event["id"], delay,
                    )
                    continue
                if topic == "media.process":
                    await conn.execute("UPDATE posts SET status = 'failed' WHERE id = $1", payload["post_id"])
            if topic == "subscription.changed":
                deltas[payload["kind"], payload["target_id"]] += 1 if payload["follow"] else -1
            await conn.execute("DELETE FROM outbox WHERE id = $1", event["id"])
        await apply_counters(conn, deltas)
        return len(events)


async def outbox_loop(topics: list[str], limit: int):
    while not stop.is_set():
        try:
            handled = await handle_batch(topics, limit)
        except Exception:
            log.exception("batch failed")
            handled = 0
            await asyncio.sleep(1)
        if not handled:
            await asyncio.sleep(0.2)


async def comments_loop():
    """Обновляет копии комментариев, которые не успели получить пользовательские запросы."""
    async with httpx.AsyncClient(base_url=config.COMMENTS_URL, timeout=4) as http:

        async def refresh(post_id: str):
            response = await http.get(f"/comments/{post_id}")
            response.raise_for_status()
            await comments_client.save_copy(int(post_id), response.json())

        while not stop.is_set():
            try:
                # SPOP отдаёт id одному воркеру; множество само убирает повторы
                ids = await db.redis.spop(comments_client.REFRESH_QUEUE, 10)
                await asyncio.gather(*map(refresh, ids), return_exceptions=True)
            except Exception:
                log.exception("comments refresh failed")
            await asyncio.sleep(0.5)


async def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    for name in (signal.SIGTERM, signal.SIGINT):
        asyncio.get_running_loop().add_signal_handler(name, stop.set)
    await db.connect(max_size=10)
    log.info("started")
    await asyncio.gather(
        # Медиа в отдельном цикле: долгое видео не задерживает раскладку лент
        outbox_loop(["media.process"], 1),
        outbox_loop([t for t in HANDLERS if t != "media.process"], 100),
        comments_loop(),
    )
    await db.close()


if __name__ == "__main__":
    asyncio.run(main())
