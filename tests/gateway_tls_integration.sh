#!/usr/bin/env bash
set -euo pipefail
tmp=$(mktemp -d)
net="rzx-tls-$$"; backend="rzx-tls-backend-$$"; gateway="rzx-tls-gateway-$$"
trap 'docker rm -f "$gateway" "$backend" >/dev/null 2>&1 || true; docker network rm "$net" >/dev/null 2>&1 || true; rm -rf "$tmp"' EXIT
openssl req -x509 -nodes -days 1 -newkey rsa:2048 -subj /CN=studio.example -addext subjectAltName=DNS:studio.example -keyout "$tmp/privkey.pem" -out "$tmp/fullchain.pem" >/dev/null 2>&1
docker network create "$net" >/dev/null
docker run -d --name "$backend" --network "$net" --network-alias backend python:3.12-alpine python -m http.server 8000 >/dev/null
docker run -d --name "$gateway" --network "$net" -p 127.0.0.1:18443:8443 -p 127.0.0.1:18081:8080 -v "$PWD/deploy/nginx.production.conf:/etc/nginx/conf.d/default.conf:ro" -v "$tmp:/etc/nginx/tls:ro" nginx:alpine >/dev/null
# Wait for the backend HTTP server before exercising the TLS gateway.
# Fail closed if the backend never becomes ready.
docker exec "$backend" python -c 'import time, urllib.request
for attempt in range(30):
    try:
        with urllib.request.urlopen("http://127.0.0.1:8000/", timeout=1) as response:
            if response.status == 200:
                break
    except OSError:
        pass
    time.sleep(1)
else:
    raise SystemExit("Backend readiness check failed")'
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

# Phase 7: verify production TLS gateway denies the entire terminal namespace
# and common normalized path variants, for all relevant HTTP methods.
tls_curl=(curl --noproxy '*' -sS --max-time 10 --http1.1 --path-as-is
    --cacert "$tmp/fullchain.pem" --resolve studio.example:18443:127.0.0.1)
base=https://studio.example:18443
blocked_paths=(
    /api/terminal /api/terminal/ /api/terminal/ws /api/terminal/packages
    /api/terminal/capabilities /api/terminal/future /api//terminal/ws
    /api/%74erminal/ws /api/terminal%2fpackages /api/x/../terminal/ws
    /api/TERMINAL/ws '/api/terminal;dummy/ws'
    /api/run /api/run/ /api/execution/run /api/execution/run/
    /api//execution/run /api/%72un /api/EXECUTION/run
)
for path in "${blocked_paths[@]}"; do
    for method in GET POST OPTIONS; do
        test "$("${tls_curl[@]}" -X "$method" -o /dev/null -w '%{http_code}' "$base$path")" = 503
    done
    test "$("${tls_curl[@]}" -I -o /dev/null -w '%{http_code}' "$base$path")" = 503
done
for path in /api/terminal/ws /; do
    test "$("${tls_curl[@]}" -H 'Connection: Upgrade' -H 'Upgrade: websocket' \
        -H 'Sec-WebSocket-Version: 13' -H 'Sec-WebSocket-Key: ZHVtbXktZHVtbXktZHVtbQ==' \
        -o /dev/null -w '%{http_code}' "$base$path")" = 503
done
# Normal requests still reach the backend and HTTP still redirects to TLS.
test "$("${tls_curl[@]}" -o /dev/null -w '%{http_code}' "$base/")" = 200
test "$(curl --noproxy '*' -sS --max-time 10 -o /dev/null -w '%{http_code}' http://127.0.0.1:18081/api/terminal/ws)" = 308

# A synthetic canary must not appear in access/error logs or reach the backend.
phase7_canary="dummy-phase7-private-$$"
test "$("${tls_curl[@]}" -X POST -H "Authorization: Bearer $phase7_canary" \
    -H "Cookie: dummy=$phase7_canary" -H 'Content-Type: text/plain' \
    --data-binary "$phase7_canary" -o /dev/null -w '%{http_code}' \
    "$base/api/terminal/packages?dummy=$phase7_canary")" = 503
docker logs "$backend" >"$tmp/backend-logs" 2>&1
if grep -Fq "$phase7_canary" "$tmp/backend-logs" || grep -Eiq '/api/' "$tmp/backend-logs"; then
    echo "Blocked request unexpectedly forwarded to backend"; exit 1
fi
docker logs "$gateway" >"$tmp/gateway-phase7-logs" 2>&1
if grep -Fq "$phase7_canary" "$tmp/gateway-phase7-logs"; then
    echo "Phase 7 privacy canary leaked to gateway logs"; exit 1
fi
