"""Обращение к сервису комментариев, который умеет тормозить."""

import asyncio
import json
import time
from collections import deque
from uuid import UUID

import httpx
from fastapi import APIRouter, Depends, HTTPException
from prometheus_client import Counter, Gauge
from pydantic import BaseModel, Field

from . import config, db
from .auth import current_user
from .posts import get_cards

router = APIRouter(prefix="/api")

RESPONSES = Counter("comments_responses_total", "Ответы по комментариям", ["status"])
FAILURES = Counter("comments_failures_total", "Неудачные вызовы сервиса", ["reason"])
BREAKER_OPEN = Gauge("comments_breaker_open", "1, если выключатель разомкнут хотя бы в одном процессе", multiprocess_mode="livemax")

REFRESH_QUEUE = "comments:refresh"
COPY_TTL = 24 * 3600


class CircuitBreaker:
    """Если за window секунд не удалась половина вызовов, open_for секунд сервис не трогаем,
    затем пропускаем один пробный вызов."""

    def __init__(self, window=10.0, min_calls=20, failure_rate=0.5, open_for=10.0, clock=time.monotonic):
        self.window, self.min_calls, self.failure_rate = window, min_calls, failure_rate
        self.open_for, self.clock = open_for, clock
        self.calls: deque[tuple[float, bool]] = deque()
        self.opened_at: float | None = None
        self.probe_at: float | None = None

    def allows(self) -> bool:
        if self.opened_at is None:
            return True
        now = self.clock()
        if now - self.opened_at < self.open_for:
            return False
        if self.probe_at is not None and now - self.probe_at < self.open_for:
            return False  # проба уже идёт
        self.probe_at = now
        return True

    def record(self, ok: bool):
        now = self.clock()
        if self.opened_at is not None:
            if self.probe_at is None:
                return  # запоздавший ответ вызова, начатого до размыкания
            self.probe_at = None
            self.opened_at = None if ok else now
            self.calls.clear()
        else:
            self.calls.append((now, ok))
            while self.calls[0][0] < now - self.window:
                self.calls.popleft()
            failed = sum(not call_ok for _, call_ok in self.calls)
            if len(self.calls) >= self.min_calls and failed >= len(self.calls) * self.failure_rate:
                self.opened_at = now
        BREAKER_OPEN.set(self.opened_at is not None)


breaker = CircuitBreaker()

client = httpx.AsyncClient(
    base_url=config.COMMENTS_URL,
    # retries=1 повторяет только установку соединения, сам запрос не повторяется никогда
    transport=httpx.AsyncHTTPTransport(
        retries=1, limits=httpx.Limits(max_connections=50, max_keepalive_connections=20)
    ),
    timeout=httpx.Timeout(connect=0.1, pool=0.05, write=0.1, read=0.4),
)


async def save_copy(post_id: int, data: dict):
    await db.redis.set(f"comments:{post_id}", json.dumps(data), ex=COPY_TTL)


async def get_comments(post_id: int) -> dict:
    if breaker.allows():
        ok = False
        try:
            # read=0.4 ограничивает паузу между порциями, поэтому нужен и общий дедлайн
            async with asyncio.timeout(0.5):
                response = await client.get(f"/comments/{post_id}")
                response.raise_for_status()
                data = response.json()
            ok = True
        except (TimeoutError, httpx.HTTPError, ValueError) as error:
            FAILURES.labels(type(error).__name__).inc()
        finally:
            breaker.record(ok)
        if ok:
            try:
                async with asyncio.timeout(0.05):
                    await save_copy(post_id, data)
            except Exception:
                pass  # копия необязательна, свежие данные уже есть
            RESPONSES.labels("fresh").inc()
            return {"status": "fresh", **data}
    try:
        async with asyncio.timeout(0.05):
            copy, _ = await asyncio.gather(
                db.redis.get(f"comments:{post_id}"),
                db.redis.sadd(REFRESH_QUEUE, post_id),  # воркер обновит копию без спешки
            )
    except Exception:
        copy = None
    status = "stale" if copy else "unavailable"
    RESPONSES.labels(status).inc()
    return {"status": status, **(json.loads(copy) if copy else {"items": [], "total": 0})}


@router.get("/public/posts/{post_id}/comments")
async def public_comments(post_id: db.PostId):
    return await get_comments(post_id)


@router.get("/posts/{post_id}/comments")
async def own_comments(post_id: db.PostId, _: int = Depends(current_user)):
    """Для вошедших, мимо кэша Nginx: иначе свой комментарий пропадал бы после перезагрузки."""
    return await get_comments(post_id)


class NewComment(BaseModel):
    body: str = Field(min_length=1, max_length=1000)
    idempotency_key: UUID


@router.post("/posts/{post_id}/comments", status_code=201)
async def add_comment(post_id: db.PostId, data: NewComment, user_id: int = Depends(current_user)):
    if not data.body.strip():
        raise HTTPException(422, "Комментарий пустой")
    if not await get_cards([post_id]):
        raise HTTPException(404, "Пост не найден")
    name = await db.pool.fetchval("SELECT name FROM users WHERE id = $1", user_id)
    if not name:
        raise HTTPException(401, "Нужно войти")
    payload = {
        "post_id": post_id,
        "author_id": user_id,
        "author_name": name,
        "body": data.body.strip(),
        "idempotency_key": str(data.idempotency_key),
    }
    try:
        # Запись важна пользователю, поэтому ждём дольше. Автоматически не повторяем:
        # повторит человек, а ключ идемпотентности не даст создать дубль.
        async with asyncio.timeout(5):
            response = await client.post("/comments", json=payload, timeout=httpx.Timeout(5, connect=0.5))
            response.raise_for_status()
    except (TimeoutError, httpx.HTTPError):
        raise HTTPException(503, "Комментарии сейчас отвечают медленно. Попробуйте ещё раз")
    await db.redis.sadd(REFRESH_QUEUE, post_id)
    return response.json()
