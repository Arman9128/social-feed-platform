# Скай: «Моя лента» и быстрые публичные страницы

Тестовое задание Fullstack Developer.

- [Ответы на вопросы](answers.md), [краткая версия в PDF](New_Sky_Group_answers.pdf)
- [Подробное обоснование](solution.md)

## Запуск

Нужен Docker с Compose.

```bash
docker compose up -d --build
```

Откройте http://localhost:8080 и войдите как `demo` / `demo`. Демо-данные создаются сами.

```bash
docker compose run --rm tests   # тесты на поднятом стеке
scripts/chaos.sh 3000           # замедлить сервис комментариев до 3 с, вернуть: scripts/chaos.sh 0
docker compose down -v          # остановить и удалить данные
```

Порт, секреты и число процессов API меняются в `.env`, образец в `.env.example`. Описание API: http://localhost:8080/api/docs.

## Отличия прототипа от документов

Вместо Kafka воркеры читают `outbox` из PostgreSQL, вместо S3 используется общий том, Cloudflare не подключён. Порог крупного автора снижен с 10 000 до 100 подписчиков, чтобы на демо-данных работали оба режима ленты.
