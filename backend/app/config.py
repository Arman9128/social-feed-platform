import os
from pathlib import Path

DATABASE_URL = os.environ["DATABASE_URL"]
REDIS_URL = os.environ["REDIS_URL"]
COMMENTS_URL = os.environ.get("COMMENTS_URL", "http://comments:8001")
SECRET_KEY = os.environ["SECRET_KEY"]
CACHE_REFRESH_SECRET = os.environ["CACHE_REFRESH_SECRET"]
NGINX_NODES = [n for n in os.environ.get("NGINX_NODES", "http://nginx").split(",") if n]
COOKIE_SECURE = os.environ.get("COOKIE_SECURE", "0") == "1"

# С этого числа подписчиков посты автора не раскладываются по лентам, а читаются из его списка
FANOUT_THRESHOLD = int(os.environ.get("FANOUT_THRESHOLD", "10000"))
FEED_SIZE = 500
# Пул PostgreSQL делится между процессами API: у базы по умолчанию всего 100 подключений
DB_POOL_SIZE = max(4, 60 // int(os.environ.get("WEB_CONCURRENCY", "1")))
REDIS_POOL_SIZE = 50
AUTHOR_SOURCE_SIZE = 500
CATEGORY_SOURCE_SIZE = 2000
KEY_TTL = 30 * 24 * 3600

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
RAW_DIR = DATA_DIR / "raw"      # исходники, наружу не отдаются
MEDIA_DIR = DATA_DIR / "media"  # готовые файлы, их раздаёт Nginx
