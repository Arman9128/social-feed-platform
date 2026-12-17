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
