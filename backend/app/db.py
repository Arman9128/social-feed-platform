import json
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated

import asyncpg
import redis.asyncio as aioredis
from fastapi import Path

from . import config

EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)

# id из адреса. Числа вне bigint отклоняем с 422 на входе: иначе PostgreSQL ответит ошибкой,
# и выключатель комментариев примет чужой мусор за отказ сервиса
PostId = Annotated[int, Path(ge=1, le=2**63 - 1)]

pool: asyncpg.Pool
redis: aioredis.Redis


async def _init_connection(conn):
    await conn.set_type_codec("jsonb", encoder=json.dumps, decoder=json.loads, schema="pg_catalog")


async def connect(max_size: int = 20):
    global pool, redis
    pool = await asyncpg.create_pool(
        config.DATABASE_URL, min_size=2, max_size=max_size, init=_init_connection, command_timeout=10
    )
    # Когда подключения кончились, запрос ждёт свободного. Обычный пул сразу бросил бы ошибку
    redis = aioredis.Redis(connection_pool=aioredis.BlockingConnectionPool.from_url(
        config.REDIS_URL, decode_responses=True, max_connections=config.REDIS_POOL_SIZE, timeout=2
    ))


async def close():
    await pool.close()
    await redis.aclose()


async def emit(conn, topic: str, **payload):
    """Записать событие. Вызывать внутри той же транзакции, что меняет данные."""
    await conn.execute("INSERT INTO outbox (topic, payload) VALUES ($1, $2)", topic, payload)


def to_ms(value: datetime) -> int:
    return (value - EPOCH) // timedelta(milliseconds=1)


def from_ms(value: int) -> datetime:
    return EPOCH + timedelta(milliseconds=value)


class Snowflake:
    """41 бит времени, 10 бит узла, 12 бит счётчика. Узел случайный: для нескольких
    десятков процессов этого хватает, в большом кластере номер должен выдавать оркестратор."""

    START = 1_704_067_200_000  # 2024-01-01

    def __init__(self):
        self.node = secrets.randbelow(1024)
        self.last = 0
        self.seq = 0

    def next(self) -> int:
        now = max(time.time_ns() // 1_000_000, self.last)
        if now == self.last:
            self.seq += 1
            if self.seq == 4096:
                now, self.seq = now + 1, 0
        else:
            self.seq = 0
        self.last = now
        return (now - self.START) << 22 | self.node << 12 | self.seq


snowflake = Snowflake()
