"""Карточки постов, публикация, лента и публичные страницы."""

import asyncio
import json
import shutil
import time

import asyncpg
from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from . import config, db, media, timeline
from .auth import current_user

router = APIRouter(prefix="/api")
CARD_TTL = 3600
MAX_FILES = 4

_categories: dict[int, dict] = {}
_categories_until = 0.0


async def categories() -> dict[int, dict]:
    """Справочник маленький и почти не меняется: держим в памяти процесса минуту."""
    global _categories, _categories_until
    if time.monotonic() > _categories_until:
        rows = await db.pool.fetch("SELECT id, slug, name, followers_count FROM categories ORDER BY id")
        _categories = {r["id"]: dict(r) for r in rows}
        _categories_until = time.monotonic() + 60
    return _categories


CARD_SQL = """SELECT p.id, p.body, p.media, p.category_ids, p.published_at, p.author_id, u.username, u.name
              FROM posts p JOIN users u ON u.id = p.author_id
              WHERE p.id = ANY($1::bigint[]) AND p.status = 'published'"""


async def get_cards(ids: list[int]) -> dict[int, dict]:
    """Карточки опубликованных постов. Удалённых в ответе просто нет."""
    if not ids:
        return {}
    cached = await db.redis.mget([f"post:{i}" for i in ids])
    cards = {i: json.loads(raw) for i, raw in zip(ids, cached) if raw}
    if missing := [i for i in ids if i not in cards]:
        known = await categories()
        pipe = db.redis.pipeline(transaction=False)
        for r in await db.pool.fetch(CARD_SQL, missing):
            card = {
                "id": str(r["id"]),
                "body": r["body"],
                "media": r["media"],
                "categories": [
                    {k: known[c][k] for k in ("id", "slug", "name")} for c in r["category_ids"] if c in known
                ],
                "published_at": r["published_at"].isoformat(),
                "author": {"id": r["author_id"], "username": r["username"], "name": r["name"]},
            }
            cards[r["id"]] = card
            pipe.set(f"post:{r['id']}", json.dumps(card), ex=CARD_TTL)
        await pipe.execute()
    return cards


def parse_cursor(cursor: str | None) -> tuple[int, int] | None:
    if not cursor:
        return None
    try:
        ms, post_id = cursor.split("_")
        result = (int(ms), int(post_id))
    except ValueError:
        raise HTTPException(422, "Неверный курсор")
    if not (0 < result[0] < 253_402_300_799_000 and 0 < result[1] < 2**63):
        raise HTTPException(422, "Неверный курсор")
    return result


def page(cards: list[dict], last: tuple[int, int] | None) -> dict:
    return {"items": cards, "next_cursor": f"{last[0]}_{last[1]}" if last else None}


async def read_visible(keys, cursor, limit, is_visible=lambda card: True) -> dict:
    """Дочитываем, если после отсева удалённых и чужих постов страница стала неполной."""
    cards: list[dict] = []
    for _ in range(5):
        found = await timeline.read_page(keys, cursor, limit)
        by_id = await get_cards([pid for _, pid in found])
        for item in found:
            cursor = item
            card = by_id.get(item[1])
            if card and is_visible(card):
                cards.append(card)
                if len(cards) == limit:
                    return page(cards, cursor)
        if len(found) < limit:
            return page(cards, None)
    return page(cards, cursor)


# --- Моя лента -------------------------------------------------------------------------------


@router.get("/feed")
async def feed(
    cursor: str | None = None, limit: int = Query(20, ge=1, le=50), user_id: int = Depends(current_user)
):
    subs, pull = await asyncio.gather(timeline.subscriptions(user_id), timeline.pull_authors())
    authors, cats = set(subs["authors"]), set(subs["categories"])
    keys = [timeline.feed_key(user_id)]
    keys += [timeline.author_key(a) for a in authors & pull]
    keys += [timeline.category_key(c) for c in cats]

    def subscribed(card):  # страховка от гонки «отписка во время раскладки»
        return card["author"]["id"] in authors or any(c["id"] in cats for c in card["categories"])

    result = await read_visible(keys, parse_cursor(cursor), limit, subscribed)
    result["has_subscriptions"] = bool(authors or cats)
    return result


# --- Публикация ------------------------------------------------------------------------------


async def publish(conn, post_id: int):
    """Вызывать внутри транзакции: статус, категории и событие появляются вместе."""
    row = await conn.fetchrow(
        """UPDATE posts SET status = 'published', published_at = clock_timestamp()
           WHERE id = $1 AND status = 'processing' RETURNING published_at, category_ids""",
        post_id,
    )
    if not row:
        return
    await conn.execute(
        "INSERT INTO post_categories SELECT unnest($1::int[]), $2, $3",
        row["category_ids"], row["published_at"], post_id,
    )
    await db.emit(conn, "post.published", post_id=post_id)


@router.post("/posts", status_code=201)
async def create_post(
    body: str = Form("", max_length=5000),
    category_ids: list[int] = Form([]),
    files: list[UploadFile] = File([]),
    user_id: int = Depends(current_user),
):
    body, category_ids = body.strip(), sorted(set(category_ids))
    if not body and not files:
        raise HTTPException(422, "Добавьте текст, фото или видео")
    if not category_ids or not set(category_ids) <= set(await categories()):
        raise HTTPException(422, "Выберите хотя бы одну категорию")
    if len(files) > MAX_FILES:
        raise HTTPException(422, f"Не больше {MAX_FILES} файлов")

    post_id = db.snowflake.next()
    raw_dir = config.RAW_DIR / str(post_id)
    try:
        for index, file in enumerate(files):
            await asyncio.to_thread(media.save_raw, file.file, raw_dir / str(index))
        async with db.pool.acquire() as conn, conn.transaction():
            await conn.execute(
                "INSERT INTO posts (id, author_id, status, body, category_ids) VALUES ($1, $2, 'processing', $3, $4)",
                post_id, user_id, body, category_ids,
            )
            if files:
                await db.emit(conn, "media.process", post_id=post_id)
            else:
                await publish(conn, post_id)
    except media.UnsupportedFile as error:
        shutil.rmtree(raw_dir, ignore_errors=True)
        raise HTTPException(415, str(error))
    except asyncpg.ForeignKeyViolationError:
        shutil.rmtree(raw_dir, ignore_errors=True)
        raise HTTPException(401, "Нужно войти")
    return {"id": str(post_id), "status": "processing" if files else "published"}


@router.get("/posts/{post_id}/status")
async def post_status(post_id: db.PostId, user_id: int = Depends(current_user)):
    status = await db.pool.fetchval("SELECT status FROM posts WHERE id = $1 AND author_id = $2", post_id, user_id)
    if not status:
        raise HTTPException(404, "Пост не найден")
    return {"status": status}


@router.delete("/posts/{post_id}", status_code=204)
async def delete_post(post_id: db.PostId, user_id: int = Depends(current_user)):
    async with db.pool.acquire() as conn, conn.transaction():
        deleted = await conn.fetchval(
            """UPDATE posts SET status = 'deleted'
               WHERE id = $1 AND author_id = $2 AND status <> 'deleted' RETURNING id""",
            post_id, user_id,
        )
        if not deleted:
            raise HTTPException(404, "Пост не найден")
        await db.emit(conn, "post.deleted", post_id=post_id)
    await db.redis.delete(f"post:{post_id}")


# --- Публичные страницы: ответ не зависит от пользователя, Nginx может его кэшировать ----------


@router.get("/public/posts/{post_id}")
async def public_post(post_id: db.PostId):
    """Пост обязателен (400 мс), профиль нет (250 мс), вместе не больше 800 мс."""
    try:
        async with asyncio.timeout(0.8):
            async with asyncio.timeout(0.4):
                card = (await get_cards([post_id])).get(post_id)
            if not card:
                raise HTTPException(404, "Пост не найден")
            try:
                async with asyncio.timeout(0.25):
                    followers = await db.pool.fetchval(
                        "SELECT followers_count FROM users WHERE id = $1", card["author"]["id"]
                    )
            except (TimeoutError, asyncpg.PostgresError, OSError):
                followers = None  # имя и аватар уже есть в карточке
            return {**card, "author": {**card["author"], "followers_count": followers}}
    except (TimeoutError, asyncpg.PostgresError, OSError):
        raise HTTPException(503, "Пост временно недоступен")


@router.get("/public/users/{username}")
async def public_user(username: str):
    row = await db.pool.fetchrow(
        "SELECT id, username, name, followers_count FROM users WHERE username = $1", username
    )
    if not row:
        raise HTTPException(404, "Профиль не найден")
    return {**dict(row), "posts": await read_visible([timeline.author_key(row["id"])], None, 12)}


@router.get("/public/users/{username}/posts")
async def public_user_posts(username: str, cursor: str | None = None):
    author_id = await db.pool.fetchval("SELECT id FROM users WHERE username = $1", username)
    if not author_id:
        raise HTTPException(404, "Профиль не найден")
    return await read_visible([timeline.author_key(author_id)], parse_cursor(cursor), 12)


async def _category(slug: str) -> dict:
    for category in (await categories()).values():
        if category["slug"] == slug:
            return category
    raise HTTPException(404, "Категория не найдена")


@router.get("/public/categories")
async def public_categories():
    return list((await categories()).values())


@router.get("/public/categories/{slug}")
async def public_category(slug: str):
    category = await _category(slug)
    return {**category, "posts": await read_visible([timeline.category_key(category["id"])], None, 12)}


@router.get("/public/categories/{slug}/posts")
async def public_category_posts(slug: str, cursor: str | None = None):
    category = await _category(slug)
    return await read_visible([timeline.category_key(category["id"])], parse_cursor(cursor), 12)


@router.get("/public/home")
async def public_home():
    rows, authors = await asyncio.gather(
        db.pool.fetch(
            "SELECT id FROM posts WHERE status = 'published' ORDER BY published_at DESC, id DESC LIMIT 12"
        ),
        db.pool.fetch(
            """SELECT id, username, name, followers_count FROM users u
               WHERE EXISTS (SELECT 1 FROM posts WHERE author_id = u.id AND status = 'published')
               ORDER BY followers_count DESC, id LIMIT 8"""
        ),
    )
    ids = [r["id"] for r in rows]
    cards = await get_cards(ids)
    return {
        "posts": [cards[i] for i in ids if i in cards],
        "authors": [dict(a) for a in authors],
        "categories": list((await categories()).values()),
    }
