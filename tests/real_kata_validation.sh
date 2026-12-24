#!/usr/bin/env bash
# MANUAL ONLY, isolated disposable single-worker host. Never public CI.
set -euo pipefail
die() { echo "$1" >&2; exit 1; }
[[ "${RZXXY_DISPOSABLE_KATA_HOST:-}" == "YES" ]] || die "Explicit disposable host opt-in required"
[[ "${RZXXY_IMAGE_STANDARD:-}" =~ ^[a-zA-Z0-9][a-zA-Z0-9._:/-]*@sha256:[a-f0-9]{64}$ ]] || die "Preload a valid digest-pinned repository image"
[[ -c /dev/kvm ]] || die "No KVM device"
# Do not let an inherited Docker endpoint or context redirect destructive tests.
[[ -z "${DOCKER_HOST:-}" && -z "${DOCKER_CONTEXT:-}" ]] || die "Unset Docker endpoint/context overrides"
context=$(docker context show) || die "Cannot identify Docker context"
[[ "$context" == "default" ]] || die "Use the local default Docker context"
endpoint=$(docker context inspect "$context" --format '{{.Endpoints.docker.Host}}') || die "Cannot identify Docker endpoint"
[[ "$endpoint" == "unix:///var/run/docker.sock" || "$endpoint" == "unix:///run/docker.sock" ]] || die "Docker must use the local Unix socket"
[[ -S "${endpoint#unix://}" ]] || die "Local Docker socket missing"
docker info --format '{{.ServerVersion}}' >/dev/null || die "Local Docker daemon unavailable"
docker image inspect "$RZXXY_IMAGE_STANDARD" >/dev/null || die "Approved digest image must already exist locally"
# Acquire the exact worker lock before state checks and hold throughout.
exec 9>/run/rzxxy-worker.lock
flock -n 9 || die "Worker lock held"
state=$(systemctl show rzxxy-worker.service -p LoadState -p ActiveState -p SubState) || die "Cannot verify systemd state"
grep -qx 'LoadState=loaded' <<< "$state" || die "Worker service not installed"
grep -qx 'ActiveState=inactive' <<< "$state" || die "Worker not positively stopped"
grep -qx 'SubState=dead' <<< "$state" || die "Worker state is not dead"
containers=$(docker ps -aq) || die "Cannot verify Docker workload state"
[[ -z "$containers" ]] || die "Host not empty; stop"
export RZXXY_PRODUCTION=true RZXXY_RUNTIME=kata RZXXY_LIVE_DOCKER=1 PYTHONPATH=.
name="rzxxy-kata-validation-$$"
orphan=""
cleanup_exact() {
    if [[ "$orphan" =~ ^[a-f0-9]{64}$ ]]; then
        local actual
        actual=$(docker inspect --format '{{.Id}} {{.Name}} {{index .Config.Labels "io.rzxxy.managed"}}' "$orphan" 2>/dev/null) || return 0
        [[ "$actual" == "$orphan /$name execution" ]] || return 1
        docker rm -f "$orphan" >/dev/null || return 1
    fi
}
trap cleanup_exact EXIT
host_boot=$(cat /proc/sys/kernel/random/boot_id)
guest_boot=$(docker run --rm --pull=never --runtime kata --network none "$RZXXY_IMAGE_STANDARD" cat /proc/sys/kernel/random/boot_id)
other_boot=$(docker run --rm --pull=never --runtime kata --network none "$RZXXY_IMAGE_STANDARD" cat /proc/sys/kernel/random/boot_id)
[[ -n "$guest_boot" && -n "$other_boot" && "$guest_boot" != "$host_boot" && "$other_boot" != "$host_boot" && "$guest_boot" != "$other_boot" ]]
python -m pytest -q -rs tests/test_live_docker.py tests/test_runtime_readiness.py tests/test_phase65.py
orphan=$(docker run -d --pull=never --runtime kata --network none --label io.rzxxy.managed=execution --name "$name" "$RZXXY_IMAGE_STANDARD" sleep 120)
[[ "$orphan" =~ ^[a-f0-9]{64}$ ]] || die "Unexpected orphan ID"
[[ "$(docker inspect --format '{{.Id}} {{.Name}} {{index .Config.Labels "io.rzxxy.managed"}}' "$orphan")" == "$orphan /$name execution" ]] || die "Unexpected orphan identity"
# Scoped real reconciliation under the already-held worker lock.
EXPECTED_ORPHAN="$orphan" python - <<'PY'
import os
from worker.reconcile import reconcile
assert reconcile(drained=True, expected_id=os.environ["EXPECTED_ORPHAN"]) == 1
PY
[[ -z "$(docker ps -aq --no-trunc)" ]] || die "Containers remain after reconciliation"
orphan=""
echo "Guest boot IDs differ; worker policy tests and exact stopped-host reconciliation passed. Preserve hypervisor evidence and complete actual crash-restart test separately."
