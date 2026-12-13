#!/usr/bin/env sh
# Recreate the isolated demo database and file volume (never touches the normal "documind" database).
set -e
cd "$(dirname "$0")/.."
docker compose -f docker-compose.yml -f docker-compose.demo.yml stop api worker
docker compose exec -T db dropdb -U documind --if-exists documind_demo
docker compose exec -T db createdb -U documind documind_demo
docker compose -f docker-compose.yml -f docker-compose.demo.yml rm -f api worker >/dev/null
docker volume rm -f "$(basename "$(pwd)" | tr '[:upper:]' '[:lower:]' | tr -cd 'a-z0-9_-')_demo_storage" >/dev/null 2>&1 || true
docker compose -f docker-compose.yml -f docker-compose.demo.yml up -d api worker frontend
echo "waiting for the API..."
for i in $(seq 1 60); do curl -sf http://localhost:8001/readyz >/dev/null && echo "demo environment ready: http://localhost:3000" && exit 0; sleep 3; done
echo "API did not become ready; check: docker compose logs api" && exit 1
