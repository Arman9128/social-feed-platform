"""Отдельный внутренний сервис комментариев. Умеет изображать деградацию: POST /chaos."""

import asyncio
from contextlib import asynccontextmanager
from uuid import UUID

from fastapi import FastAPI
from pydantic import BaseModel

from . import db

delay = 0.0


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.connect(max_size=10)
    yield
    await db.close()


app = FastAPI(title="Comments", lifespan=lifespan)
FIELDS = "id::text, author_name, body, created_at"


@app.get("/comments/{post_id}")
async def list_comments(post_id: db.PostId):
    await asyncio.sleep(delay)
    rows = await db.pool.fetch(
        f"SELECT {FIELDS} FROM comments.items WHERE post_id = $1 ORDER BY id DESC LIMIT 20", post_id
    )
    total = await db.pool.fetchval("SELECT count(*) FROM comments.items WHERE post_id = $1", post_id)
    return {"items": [dict(r) for r in rows], "total": total}


class Comment(BaseModel):
    post_id: int
    author_id: int
    author_name: str
    body: str
    idempotency_key: UUID


@app.post("/comments", status_code=201)
async def create(c: Comment):
    await asyncio.sleep(delay)
    await db.pool.execute(
        """INSERT INTO comments.items (post_id, author_id, author_name, body, idempotency_key)
           VALUES ($1, $2, $3, $4, $5) ON CONFLICT (idempotency_key) DO NOTHING""",
        c.post_id, c.author_id, c.author_name, c.body, c.idempotency_key,
    )
    return dict(await db.pool.fetchrow(
        f"SELECT {FIELDS} FROM comments.items WHERE idempotency_key = $1", c.idempotency_key
    ))


@app.post("/chaos")
async def chaos(delay_ms: int = 0):
    global delay
    delay = delay_ms / 1000
    return {"delay_ms": delay_ms}


@app.get("/health")
async def health():
    return {"ok": True}
