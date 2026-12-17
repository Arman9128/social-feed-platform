import os
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from prometheus_client import REGISTRY, CollectorRegistry, make_asgi_app
from prometheus_client.multiprocess import MultiProcessCollector

from . import auth, comments_client, config, db, posts, subscriptions


@asynccontextmanager
async def lifespan(_: FastAPI):
    await db.connect(max_size=config.DB_POOL_SIZE)
    yield
    await comments_client.client.aclose()
    await db.close()


app = FastAPI(title="Моя лента", lifespan=lifespan, docs_url="/api/docs", openapi_url="/api/openapi.json")


@app.middleware("http")
async def check_origin(request: Request, call_next):
    """CSRF: вместе с SameSite=Lax. Токен в HTML невозможен, страницы общие для всех и лежат в кэше."""
    origin = request.headers.get("origin")
    if request.method not in ("GET", "HEAD", "OPTIONS") and origin:
        if urlsplit(origin).netloc != request.headers.get("host"):
            return JSONResponse({"detail": "Запрос с чужого сайта отклонён"}, 403)
    return await call_next(request)


for module in (auth, posts, subscriptions, comments_client):
    app.include_router(module.router)

registry = REGISTRY
if "PROMETHEUS_MULTIPROC_DIR" in os.environ:  # процессов несколько: складываем их счётчики
    registry = CollectorRegistry()
    MultiProcessCollector(registry)
app.mount("/metrics", make_asgi_app(registry))  # Nginx этот путь наружу не отдаёт


@app.get("/health")
async def health():
    await db.pool.fetchval("SELECT 1")
    await db.redis.ping()
    return {"ok": True}
