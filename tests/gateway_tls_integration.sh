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
curl --noproxy '*' --retry 10 --retry-all-errors --retry-connrefused --retry-delay 1 -fsS --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/ > /dev/null
curl --noproxy '*' -fsSI --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/ | grep -qi '^strict-transport-security:'
test "$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' http://localhost:18081/)" = 308
for path in /api/execution/run /api/run /api/run/; do
    test "$(curl --noproxy '*' -s -X POST -d '{"code":"print(1)"}' -H 'Content-Type: application/json' -o /dev/null -w '%{http_code}' --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 "https://studio.example:18443$path")" = 503
done
test "$(curl --noproxy '*' -s -o /dev/null -w '%{http_code}' --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/metrics)" = 404
if curl --noproxy '*' -fsS --resolve wrong.example:18443:127.0.0.1 --cacert "$tmp/fullchain.pem" https://wrong.example:18443/ >/dev/null 2>&1; then exit 1; fi

openssl s_client -brief -connect 127.0.0.1:18443 -servername studio.example -CAfile "$tmp/fullchain.pem" -verify_hostname studio.example -verify_return_error -tls1_2 -cipher ECDHE-RSA-AES128-GCM-SHA256 </dev/null >"$tmp/tls12" 2>&1
grep -q 'Protocol version: TLSv1.2' "$tmp/tls12"
grep -q 'Ciphersuite: ECDHE-RSA-AES128-GCM-SHA256' "$tmp/tls12"
openssl s_client -brief -connect 127.0.0.1:18443 -servername studio.example -CAfile "$tmp/fullchain.pem" -verify_hostname studio.example -verify_return_error -tls1_3 </dev/null >"$tmp/tls13" 2>&1
grep -q 'Protocol version: TLSv1.3' "$tmp/tls13"
grep -Eq 'Ciphersuite: TLS_(AES_128_GCM_SHA256|AES_256_GCM_SHA384|CHACHA20_POLY1305_SHA256)' "$tmp/tls13"
for version in -tls1 -tls1_1; do
    if openssl s_client -brief "$version" -cipher 'ALL:@SECLEVEL=0' -connect 127.0.0.1:18443 -servername studio.example </dev/null >"$tmp/old" 2>&1; then echo "Obsolete TLS negotiated"; exit 1; fi
    grep -qi 'alert protocol version' "$tmp/old"
done
# SNI still matches so the next failure must be certificate hostname validation.
if openssl s_client -brief -connect 127.0.0.1:18443 -servername studio.example -CAfile "$tmp/fullchain.pem" -verify_hostname wrong.example -verify_return_error </dev/null >"$tmp/wrongname" 2>&1; then exit 1; fi
grep -qi 'hostname mismatch' "$tmp/wrongname"
openssl req -x509 -nodes -days 1 -newkey rsa:2048 -subj /CN=untrusted.example -keyout "$tmp/untrusted.key" -out "$tmp/untrusted.pem" >/dev/null 2>&1
if curl --noproxy '*' -fsS --cacert "$tmp/untrusted.pem" --resolve studio.example:18443:127.0.0.1 https://studio.example:18443/ >/dev/null 2>&1; then exit 1; fi
canary="phase65-private-canary-$$"
curl --noproxy '*' -s -o /dev/null "http://127.0.0.1:18081/?token=$canary"
curl --noproxy '*' -s -o /dev/null --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1 -H "Authorization: Bearer $canary" -X POST -d "$canary" "https://studio.example:18443/api/run?token=$canary"
docker logs "$gateway" >"$tmp/logs" 2>&1
if grep -Fq "$canary" "$tmp/logs"; then echo "Privacy canary leaked to gateway logs"; exit 1; fi
