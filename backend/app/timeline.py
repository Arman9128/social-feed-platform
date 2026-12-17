"""Списки id постов в Redis: готовые ленты и списки авторов/категорий.

Все списки устроены одинаково: ZSET, score = время публикации в мс. Служебный элемент "0"
со score 0 лежит в самом низу и означает «ниже ничего нет». Когда список обрезается по размеру,
этот элемент выпадает первым, и по его отсутствию видно, что продолжение нужно брать из PostgreSQL.
"""

import asyncio
import json

from . import config, db

BOTTOM = "0"
PULL_AUTHORS = "authors:pull"

# Пишем только в существующий список: иначе получился бы список из одного поста,
# неотличимый от полного. Отсутствующий список соберётся из PostgreSQL при чтении.
# Посты ниже границы обрезанного списка пропускаем: иначе между ними и границей возникла бы дыра,
# и при глубокой прокрутке посты других авторов из этого промежутка потерялись бы.
_ADD_IF_EXISTS = """
if redis.call('EXISTS', KEYS[1]) == 0 then return 0 end
local floor = tonumber(redis.call('ZRANGE', KEYS[1], 0, 0, 'WITHSCORES')[2])
for i = 2, #ARGV, 2 do
  if tonumber(ARGV[i]) >= floor then redis.call('ZADD', KEYS[1], ARGV[i], ARGV[i + 1]) end
end
redis.call('ZREMRANGEBYRANK', KEYS[1], 0, -tonumber(ARGV[1]) - 1)
return 1
"""


def feed_key(user_id) -> str:
    return f"feed:{user_id}"


def author_key(author_id) -> str:
    return f"src:a:{author_id}"


def category_key(category_id) -> str:
    return f"src:c:{category_id}"


def _size(key: str) -> int:
    return config.CATEGORY_SOURCE_SIZE if key.startswith("src:c:") else config.FEED_SIZE


async def add(keys: list[str], posts: list[tuple[int, int]]):
    """posts: пары (ms, post_id). Повторный вызов безопасен: ZADD идемпотентен."""
    if not keys or not posts:
        return
    flat = [value for post in posts for value in post]
    pipe = db.redis.pipeline(transaction=False)
    for key in keys:
        pipe.eval(_ADD_IF_EXISTS, 1, key, _size(key), *flat)
    await pipe.execute()


async def posts_from_db(key: str, before: tuple[int, int] | None, limit: int, conn=None):
    """Тот же список, но из PostgreSQL. Возвращает пары (ms, post_id) от новых к старым."""
    ms, post_id = before or (253_402_300_799_000, 2**63 - 1)
    kind, owner = key.rsplit(":", 1)
    if kind == "src:c":
        sql = """SELECT post_id AS id, published_at FROM post_categories
                 WHERE category_id = $1 AND (published_at, post_id) < ($2, $3)
                 ORDER BY published_at DESC, post_id DESC LIMIT $4"""
        args = [int(owner)]
    else:
        # Один индексный проход на автора вместо сортировки всех постов всех авторов
        sql = """SELECT p.id, p.published_at FROM unnest($1::bigint[]) AS a(id)
                 CROSS JOIN LATERAL (
                   SELECT id, published_at FROM posts
                   WHERE author_id = a.id AND status = 'published' AND (published_at, id) < ($2, $3)
                   ORDER BY published_at DESC, id DESC LIMIT $4) p
                 ORDER BY p.published_at DESC, p.id DESC LIMIT $4"""
        if kind == "src:a":
            args = [[int(owner)]]
        else:
            authors = (await subscriptions(int(owner)))["authors"]
            args = [list(set(authors) - await pull_authors())]
    rows = await (conn or db.pool).fetch(sql, *args, db.from_ms(ms), post_id, limit)
    return [(db.to_ms(r["published_at"]), r["id"]) for r in rows]


async def _rebuild(key: str):
    # Сначала служебный элемент, потом история: пост, опубликованный во время сборки,
    # уже попадёт в список. Короткий TTL страхует от падения процесса на полпути.
    try:
        await db.redis.zadd(key, {BOTTOM: 0})
        await db.redis.expire(key, 15)
        posts = await posts_from_db(key, None, _size(key))
        await add([key], posts)
        await db.redis.expire(key, config.KEY_TTL)
    except BaseException:
        await db.redis.delete(key)
        raise


async def ensure(keys: list[str]):
    """Гарантирует, что списки собраны. Каждый собирает только один запрос, остальные ждут."""
    for _ in range(100):
        pipe = db.redis.pipeline(transaction=False)
        for key in keys:
            pipe.exists(key)
            pipe.exists(f"lock:{key}")
        flags = await pipe.execute()
        missing = [k for k, (ready, locked) in zip(keys, zip(flags[::2], flags[1::2])) if locked or not ready]
        if not missing:
            return
        waiting = False
        for key in missing:
            if await db.redis.set(f"lock:{key}", 1, nx=True, ex=15):
                try:
                    if not await db.redis.exists(key):
                        await _rebuild(key)
                finally:
                    await db.redis.delete(f"lock:{key}")
            else:
                waiting = True
        if waiting:
            await asyncio.sleep(0.05)
    raise TimeoutError("Список не собрался за отведённое время")


async def read_page(keys: list[str], cursor: tuple[int, int] | None, limit: int):
    """Слить источники и вернуть limit пар (ms, post_id) строго ниже курсора."""
    await ensure(keys)
    count = limit + 20  # запас на посты с одинаковой миллисекундой публикации
    upper = cursor[0] if cursor else "+inf"
    pipe = db.redis.pipeline(transaction=False)
    for key in keys:
        pipe.zrevrangebyscore(key, upper, 0, start=0, num=count, withscores=True)
    for key in keys:
        pipe.expire(key, config.KEY_TTL)  # пока список читают, он живёт; лента ушедшего удалится сама
    results = await pipe.execute()

    found: set[tuple[int, int]] = set()  # set убирает дубли: у поста одна пара во всех списках
    for key, rows in zip(keys, results):
        found.update((int(ms), int(pid)) for pid, ms in rows if pid != BOTTOM)
        reached_bottom = any(pid == BOTTOM for pid, _ in rows)
        if len(rows) < count and not reached_bottom:  # список обрезан, продолжение в PostgreSQL
            found.update(await posts_from_db(key, cursor, limit))
    if cursor:
        found = {item for item in found if item < cursor}
    return sorted(found, reverse=True)[:limit]


async def pull_authors() -> set[int]:
    members = await db.redis.smembers(PULL_AUTHORS)
    if not members:
        rows = await db.pool.fetch("SELECT id FROM users WHERE fanout_mode = 'pull'")
        members = {BOTTOM, *(str(r["id"]) for r in rows)}
        await db.redis.sadd(PULL_AUTHORS, *members)
    return {int(m) for m in members} - {0}


async def subscriptions(user_id: int) -> dict:
    key = f"subs:{user_id}"
    if cached := await db.redis.get(key):
        return json.loads(cached)
    row = await db.pool.fetchrow(
        """SELECT ARRAY(SELECT author_id FROM author_subscriptions WHERE user_id = $1) AS authors,
                  ARRAY(SELECT category_id FROM category_subscriptions WHERE user_id = $1) AS categories""",
        user_id,
    )
    subs = {"authors": row["authors"], "categories": row["categories"]}
    await db.redis.set(key, json.dumps(subs), ex=3600)
    return subs


async def author_posts(author_id: int) -> list[tuple[int, int]]:
    key = author_key(author_id)
    await ensure([key])
    rows = await db.redis.zrange(key, 0, -1, withscores=True)
    return [(int(ms), int(pid)) for pid, ms in rows if pid != BOTTOM]


async def on_subscribed(user_id: int, author_id: int):
    """Добавить в готовую ленту посты автора. Нет ленты: соберётся целиком при чтении."""
    if author_id in await pull_authors():
        return  # посты крупного автора и так подмешиваются при чтении
    await add([feed_key(user_id)], await author_posts(author_id))


async def on_unsubscribed(user_id: int, author_id: int):
    await ensure([author_key(author_id)])
    ids = [pid for pid in await db.redis.zrange(author_key(author_id), 0, -1) if pid != BOTTOM]
    if ids:
        await db.redis.zrem(feed_key(user_id), *ids)
