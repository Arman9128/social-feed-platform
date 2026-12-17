import asyncio
import hashlib
import hmac
import secrets
import time

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field

from . import config, db

router = APIRouter(prefix="/api")
SESSION_TTL = 30 * 24 * 3600


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"{salt.hex()}${digest.hex()}"


def check_password(password: str, stored: str) -> bool:
    salt, digest = stored.split("$")
    actual = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**14, r=8, p=1)
    return hmac.compare_digest(actual.hex(), digest)


def _sign(value: str) -> str:
    return hmac.new(config.SECRET_KEY.encode(), value.encode(), hashlib.sha256).hexdigest()


def read_session(request: Request) -> int | None:
    try:
        user_id, expires, signature = request.cookies["session"].split(".")
        if hmac.compare_digest(_sign(f"{user_id}.{expires}"), signature) and int(expires) > time.time():
            return int(user_id)
    except (KeyError, ValueError):
        pass
    return None


def current_user(request: Request) -> int:
    user_id = read_session(request)
    if user_id is None:
        raise HTTPException(401, "Нужно войти")
    return user_id


def start_session(response: Response, user_id: int):
    value = f"{user_id}.{int(time.time()) + SESSION_TTL}"
    common = {"max_age": SESSION_TTL, "samesite": "lax", "secure": config.COOKIE_SECURE}
    response.set_cookie("session", f"{value}.{_sign(value)}", httponly=True, **common)
    # Не секрет, а признак для скриптов: гостям не нужно ходить за личными данными
    response.set_cookie("logged_in", "1", **common)


class Credentials(BaseModel):
    username: str = Field(pattern=r"^[a-z0-9_]{3,24}$")
    password: str = Field(min_length=4, max_length=100)


class Registration(Credentials):
    name: str = Field(min_length=1, max_length=60)


# Хеширование идёт в потоке: scrypt занимает десятки миллисекунд и остановил бы event loop
@router.post("/auth/register", status_code=201)
async def register(data: Registration, response: Response):
    password_hash = await asyncio.to_thread(hash_password, data.password)
    user_id = await db.pool.fetchval(
        """INSERT INTO users (username, name, password_hash) VALUES ($1, $2, $3)
           ON CONFLICT (username) DO NOTHING RETURNING id""",
        data.username, data.name.strip() or data.username, password_hash,
    )
    if user_id is None:
        raise HTTPException(409, "Такое имя пользователя уже занято")
    start_session(response, user_id)
    return {"id": user_id}


@router.post("/auth/login")
async def login(data: Credentials, response: Response):
    row = await db.pool.fetchrow("SELECT id, password_hash FROM users WHERE username = $1", data.username)
    if not row or not row["password_hash"] or not await asyncio.to_thread(
        check_password, data.password, row["password_hash"]
    ):
        raise HTTPException(401, "Неверное имя пользователя или пароль")
    start_session(response, row["id"])
    return {"id": row["id"]}


@router.post("/auth/logout", status_code=204)
async def logout(response: Response):
    response.delete_cookie("session")
    response.delete_cookie("logged_in")


@router.get("/me")
async def me(user_id: int = Depends(current_user)):
    row = await db.pool.fetchrow("SELECT id, username, name FROM users WHERE id = $1", user_id)
    if not row:
        raise HTTPException(401, "Нужно войти")
    return dict(row)
