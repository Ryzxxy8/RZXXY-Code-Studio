#!/usr/bin/env bash
# Run on a drained validation host with an approved local image.
set -euo pipefail
cd "$(dirname "$0")/.."
[[ ${RZXXY_LIVE_KATA_TERMINAL:-} == 1 && ${RZXXY_RUNTIME:-} == kata ]] || {
  echo "Set RZXXY_LIVE_KATA_TERMINAL=1 and RZXXY_RUNTIME=kata on the validation host" >&2
  exit 1
}
[[ ${RZXXY_IMAGE_STANDARD:-} =~ ^[a-zA-Z0-9][a-zA-Z0-9._:/-]*@sha256:[0-9a-f]{64}$ ]] || exit 1
docker info --format '{{json .Runtimes}}' | python3 -c 'import json,sys; sys.exit("kata" not in json.load(sys.stdin))'
docker image inspect "$RZXXY_IMAGE_STANDARD" >/dev/null
check_drained() {
  local jobs
  jobs=$(docker ps -aq --filter label=io.rzxxy.managed=execution) || return 1
  [[ -z "$jobs" ]] || { echo "Managed containers present" >&2; return 1; }
}
check_drained
report=$(mktemp)
trap 'rm -f "$report"' EXIT
status=0
python3 -m pytest -q tests/test_terminal_runtime.py::test_live_kata_terminal_opt_in --junitxml="$report" || status=$?
check_drained
(( status == 0 )) || exit "$status"
python3 - "$report" <<'PY'
import sys
import xml.etree.ElementTree as ET
cases = ET.parse(sys.argv[1]).findall(".//testcase")
if len(cases) != 1 or any(c.tag in {"skipped", "failure", "error"} for c in cases[0]):
    sys.exit("Expected one successful live Kata test")
PY
