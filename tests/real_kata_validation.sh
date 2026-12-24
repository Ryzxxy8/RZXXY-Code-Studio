#!/usr/bin/env bash
# MANUAL ONLY, isolated disposable single-worker host. Never public CI.
set -euo pipefail
[[ "${RZXXY_DISPOSABLE_KATA_HOST:-}" == "YES" ]] || { echo "Explicit disposable host opt-in required"; exit 1; }
[[ "${RZXXY_IMAGE_STANDARD:-}" =~ @sha256:[a-f0-9]{64}$ ]] || { echo "Preload digest-pinned image"; exit 1; }
[[ -c /dev/kvm ]] || { echo "No KVM device"; exit 1; }
[[ -z "$(docker ps -aq)" ]] || { echo "Host not empty; stop"; exit 1; }
if systemctl is-active --quiet rzxxy-worker 2>/dev/null; then echo "Stop/drain worker first"; exit 1; fi
export RZXXY_PRODUCTION=true RZXXY_RUNTIME=kata RZXXY_LIVE_DOCKER=1 PYTHONPATH=.
name="rzxxy-kata-validation-$$"
trap 'docker rm -f "$name" >/dev/null 2>&1 || true' EXIT
host_boot=$(cat /proc/sys/kernel/random/boot_id)
guest_boot=$(docker run --rm --runtime kata --network none "$RZXXY_IMAGE_STANDARD" cat /proc/sys/kernel/random/boot_id)
other_boot=$(docker run --rm --runtime kata --network none "$RZXXY_IMAGE_STANDARD" cat /proc/sys/kernel/random/boot_id)
[[ -n "$guest_boot" && "$guest_boot" != "$host_boot" && "$guest_boot" != "$other_boot" ]]
python -m pytest -q -rs tests/test_live_docker.py tests/test_runtime_readiness.py tests/test_phase65.py
docker run -d --runtime kata --network none --label io.rzxxy.managed=execution --name "$name" "$RZXXY_IMAGE_STANDARD" sleep 120 >/dev/null
# Exercise actual reconciliation only with our single synthetic orphan.
[[ "$(docker ps -aq --filter label=io.rzxxy.managed=execution | wc -l)" == 1 ]]
python -m worker.reconcile --drained
if docker inspect "$name" >/dev/null 2>&1; then echo "Orphan not removed"; exit 1; fi
echo "Guest boot IDs differ; worker policy tests and stopped-host reconciliation passed. Preserve hypervisor evidence and complete actual crash-restart test separately."
