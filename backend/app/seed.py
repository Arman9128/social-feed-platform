"""Схема и демо-данные. Повторный запуск ничего не меняет."""

import asyncio
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

from . import config, db, demo_art, media
from .auth import hash_password

CATEGORIES = [
    (1, "travel", "Путешествия"), (2, "photo", "Фотография"), (3, "food", "Еда"),
    (4, "tech", "Технологии"), (5, "sport", "Спорт"), (6, "music", "Музыка"),
]
# имя, подпись, доля демо-подписчиков, категории
AUTHORS = [
    ("sky_daily", "Sky Daily", 1.0, (1, 2)), ("anna_travels", "Анна Ветрова", 0.6, (1, 2)),
    ("chef_pavel", "Павел Соль", 0.15, (3,)), ("bytes", "Байты и люди", 0.2, (4,)),
    ("run_club", "Беговой клуб", 0.1, (5, 1)), ("vinyl", "Винил", 0.05, (6,)),
    ("mountains", "Горы зовут", 0.12, (1, 5)), ("analog", "Плёнка 35", 0.08, (2, 6)),
]
TEXTS = {
    1: ["Поднялись на перевал к рассвету. Ветер сбивал с ног, но вид того стоил.",
        "Остановились, потому что свет был слишком хорош, чтобы ехать дальше.",
        "Три часа тишины и ни одного сообщения. Лучший день поездки."],
    2: ["Мягкий свет держится минут десять. Весь вечер ради одного кадра.",
        "Снимаю только на один объектив уже месяц. Начинаешь больше ходить.",
        "Убрал из кадра всё лишнее, остались свет и линия горизонта."],
    3: ["Густой суп для прохладного вечера. Секрет в долгом и тихом огне.",
        "Овощи на час в духовку, дальше блендер. Базилик добавить в самом конце.",
        "Одна тарелка, пять продуктов, двадцать минут. Рецепт в комментариях."],
    4: ["Перенесли тяжёлый запрос в фон, и страница стала открываться мгновенно.",
        "Лучший рефакторинг недели: удалили 800 строк, никто не заметил.",
        "Кэш решает половину проблем и создаёт вторую половину."],
    5: ["Десять кругов на стадионе. Последний дался легче первого.",
        "Интервалы в семь утра: дорожка пустая, тени длинные.",
        "Лучшее время сезона. Кажется, план всё-таки работает."],
    6: ["Нашли пластинку 1974 года в идеальном состоянии. Слушаем весь вечер.",
        "Сторона Б лучше стороны А, и я готов об этом спорить.",
        "Выключил всё остальное и просто слушал до конца стороны."],
}


async def main():
    await db.connect(max_size=4)
    async with db.pool.acquire() as conn:
        await conn.execute(Path(__file__).with_name("schema.sql").read_text())
        if await conn.fetchval("SELECT EXISTS (SELECT 1 FROM users)"):
            print("Данные уже есть")
        else:
            async with conn.transaction():
                await fill(conn)
            await db.redis.delete("authors:pull")  # соберётся заново с учётом новых авторов
            print("Демо-данные готовы. Вход: demo / demo")
    await db.close()


async def fill(conn):
    rnd, now = random.Random(7), datetime.now(timezone.utc)
    await conn.executemany("INSERT INTO categories (id, slug, name) VALUES ($1, $2, $3)", CATEGORIES)
    password = hash_password("demo")
    add_user = "INSERT INTO users (username, name, password_hash) VALUES ($1, $2, $3) RETURNING id"
    demo = await conn.fetchval(add_user, "demo", "Демо", password)
    authors = [(await conn.fetchval(add_user, u, name, password), share, cats) for u, name, share, cats in AUTHORS]
    # Подписчики без пароля: войти под ними нельзя, они нужны только для счётчиков и раскладки
    readers = [await conn.fetchval(add_user, f"reader_{i}", f"Читатель {i}", None) for i in range(300)]

    for author_id, share, _ in authors:
        pairs = [(r, author_id) for r in rnd.sample(readers, int(len(readers) * share))]
        await conn.executemany("INSERT INTO author_subscriptions (user_id, author_id) VALUES ($1, $2)", pairs)
    # demo подписан на крупного автора, на двух обычных и на категорию
    for index in (0, 2, 6):
        await conn.execute(
            "INSERT INTO author_subscriptions (user_id, author_id) VALUES ($1, $2)", demo, authors[index][0])
    await conn.execute("INSERT INTO category_subscriptions (user_id, category_id) VALUES ($1, 2)", demo)

    for n in range(96):
        author_id, _, cats = authors[n % len(authors)]
        main_category = rnd.choice(cats)
        post_cats = sorted({main_category, *rnd.sample(cats, rnd.randint(1, len(cats)))})
        post_id, published = db.snowflake.next(), now - timedelta(minutes=47 * n + rnd.randint(1, 40))
        files = []
        if n % 5 != 4:
            for i in range(2 if n % 11 == 0 else 1):
                info = media.write_variants(demo_art.draw(rnd, main_category), config.MEDIA_DIR / str(post_id) / str(i))
                files.append({**info, "base": f"/media/{post_id}/{i}"})
        row = await conn.fetchrow(
            """INSERT INTO posts (id, author_id, status, body, media, category_ids, published_at)
               VALUES ($1, $2, 'published', $3, $4, $5, $6) RETURNING published_at""",
            post_id, author_id, rnd.choice(TEXTS[main_category]), files, post_cats, published)
        await conn.executemany(
            "INSERT INTO post_categories VALUES ($1, $2, $3)",
            [(c, row["published_at"], post_id) for c in post_cats])
        texts = rnd.sample(["Красота!", "Где это?", "Сохраню себе", "Спасибо, вдохновляет", "Очень жизненно",
                            "Жду продолжения"], rnd.randint(0, 4))
        for order, text in enumerate(texts):
            reader = rnd.randrange(300)
            await conn.execute(
                """INSERT INTO comments.items (post_id, author_id, author_name, body, idempotency_key, created_at)
                   VALUES ($1, $2, $3, $4, $5, $6)""",
                post_id, readers[reader], f"Читатель {reader}", text, uuid4(),
                published + timedelta(minutes=order * 7 + rnd.randint(1, 6)))

    await conn.execute(
        """UPDATE users SET followers_count = (SELECT count(*) FROM author_subscriptions WHERE author_id = users.id)""")
    await conn.execute("UPDATE users SET fanout_mode = 'pull' WHERE followers_count >= $1", config.FANOUT_THRESHOLD)
    await conn.execute(
        """UPDATE categories SET followers_count =
           (SELECT count(*) FROM category_subscriptions WHERE category_id = categories.id)""")


if __name__ == "__main__":
    asyncio.run(main())
