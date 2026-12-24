#!/usr/bin/env bash
set -euo pipefail
trap 'docker rm -f rzx-gateway rzx-backend >/dev/null 2>&1 || true; docker network rm rzx-ci >/dev/null 2>&1 || true' EXIT
docker network create rzx-ci
docker run -d --name rzx-backend --network rzx-ci --network-alias backend python:3.12-alpine python -m http.server 8000
docker run -d --name rzx-gateway --network rzx-ci -p 127.0.0.1:18080:8080 -v "$PWD/deploy/nginx.conf:/etc/nginx/conf.d/default.conf:ro" nginx:alpine
docker exec rzx-gateway nginx -t
curl --retry 10 --retry-all-errors --retry-connrefused --retry-delay 1 -fsS http://127.0.0.1:18080/ >/dev/null
head -c 600000 /dev/zero > /tmp/rzx-body
test "$(curl -s -o /dev/null -w '%{http_code}' -X POST --data-binary @/tmp/rzx-body http://127.0.0.1:18080/api/run)" = 413
