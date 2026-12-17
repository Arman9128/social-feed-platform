from enum import StrEnum
from urllib.parse import urlsplit

import asyncpg
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import RedirectResponse

from . import db, timeline
from .auth import current_user, read_session

router = APIRouter(prefix="/api/subscriptions")


class Kind(StrEnum):
    authors = "authors"
    categories = "categories"


# Имена таблиц берутся только отсюда, не из запроса
TABLES = {
    Kind.authors: ("author_subscriptions", "author_id"),
    Kind.categories: ("category_subscriptions", "category_id"),
}


async def change(user_id: int, kind: Kind, target_id: int, follow: bool):
    table, column = TABLES[kind]
    if kind is Kind.authors and user_id == target_id:
        raise HTTPException(422, "Нельзя подписаться на себя")
    sql = (
        f"INSERT INTO {table} (user_id, {column}) VALUES ($1, $2) ON CONFLICT DO NOTHING RETURNING 1"
        if follow
        else f"DELETE FROM {table} WHERE user_id = $1 AND {column} = $2 RETURNING 1"
    )
    try:
        async with db.pool.acquire() as conn, conn.transaction():
            changed = await conn.fetchval(sql, user_id, target_id)
            if changed:  # повторное нажатие ничего не меняет и событий не создаёт
                await db.emit(
                    conn, "subscription.changed",
                    user_id=user_id, kind=kind, target_id=target_id, follow=follow,
                )
    except (asyncpg.ForeignKeyViolationError, asyncpg.DataError):
        raise HTTPException(404, "Не найдено")
    if not changed:
        return
    await db.redis.delete(f"subs:{user_id}")
    if kind is Kind.authors:
        # Сразу, чтобы изменение было видно в следующем запросе. Воркер по событию повторит
        # то же самое, если процесс упадёт здесь.
        await (timeline.on_subscribed if follow else timeline.on_unsubscribed)(user_id, target_id)


@router.get("/state")
async def state(keys: str = Query(max_length=2000), user_id: int = Depends(current_user)):
    """keys=authors/1,categories/2 -> {"authors/1": true, "categories/2": false}"""
    subs = await timeline.subscriptions(user_id)
    followed = {f"{kind}/{i}" for kind in Kind for i in subs[kind]}
    return {key: key in followed for key in keys.split(",")}


@router.put("/{kind}/{target_id}", status_code=204)
async def follow(kind: Kind, target_id: int, user_id: int = Depends(current_user)):
    await change(user_id, kind, target_id, True)


@router.delete("/{kind}/{target_id}", status_code=204)
async def unfollow(kind: Kind, target_id: int, user_id: int = Depends(current_user)):
    await change(user_id, kind, target_id, False)


@router.post("/{kind}/{target_id}")
async def follow_without_js(kind: Kind, target_id: int, request: Request):
    """Запасной путь: обычная отправка формы, если скрипт не выполнился."""
    user_id = read_session(request)
    if user_id is None:
        return RedirectResponse("/login", 303)
    await change(user_id, kind, target_id, True)
    # Из Referer берём только путь: так форма не станет открытым редиректом на чужой сайт
    path = urlsplit(request.headers.get("referer", "")).path
    return RedirectResponse(path if path.startswith("/") and not path.startswith("//") else "/feed", 303)
