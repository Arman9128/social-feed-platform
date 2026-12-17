#!/bin/sh
# Замедлить сервис комментариев: scripts/chaos.sh 3000. Вернуть как было: scripts/chaos.sh 0
cd "$(dirname "$0")/.." || exit 1
docker compose exec -T comments python -c \
  "import sys, urllib.request as u; print(u.urlopen(u.Request('http://127.0.0.1:8001/chaos?delay_ms=' + sys.argv[1], method='POST')).read().decode())" \
  "${1:-3000}"
