#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
net="rzx-tls-$$"; backend="rzx-tls-backend-$$"; gateway="rzx-tls-gateway-$$"
trap 'docker rm -f "$gateway" "$backend" >/dev/null 2>&1 || true; docker network rm "$net" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
openssl req -x509 -nodes -days 1 -newkey rsa:2048 -subj /CN=studio.example -addext subjectAltName=DNS:studio.example -keyout "$tmp/privkey.pem" -out "$tmp/fullchain.pem" >/dev/null 2>&1
docker network create "$net" >/dev/null
docker run -d --name "$backend" --network "$net" --network-alias backend python:3.12-alpine python -m http.server 8000 >/dev/null
docker run -d --name "$gateway" --network "$net" -p 127.0.0.1:18443:8443 -p 127.0.0.1:18081:8080 -v "$PWD/deploy/nginx.production.conf:/etc/nginx/conf.d/default.conf:ro" -v "$tmp:/etc/nginx/tls:ro" nginx:alpine >/dev/null
docker exec "$gateway" nginx -t
curl --noproxy '*' --retry 10 --retry-connrefused --retry-delay 1 -fsS --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/ > /dev/null
curl --noproxy '*' -fsSI --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/ | grep -qi '^strict-transport-security:'
test "$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' http://localhost:18081/)" = 308
test "$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/api/execution/run)" = 503
test "$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/metrics)" = 404
if curl --noproxy '*' -fsS --resolve wrong.example:18443:127.0.0.1 --cacert "$tmp/fullchain.pem" https://wrong.example:18443/ >/dev/null 2>&1; then exit 1; fi
