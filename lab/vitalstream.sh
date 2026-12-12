#!/usr/bin/env bash
# Run the standard VitalStream Linux scenario and observe only its namespace.
set -euo pipefail
export PATH=/usr/sbin:/usr/bin:/sbin:/bin
export TMPDIR=/run
src=${1:?Supply the VitalStream checkout path}
script=$(realpath "$src/lab/bgp-failover.sh")
observer=$(realpath "$(dirname "$0")/observe.py")
evidence=$(mktemp -d)
echo "VitalStream evidence: $evidence" >&2
VITALSTREAM_IKE=1 VITALSTREAM_MQTT=1 bash "$script" "$evidence" >"$evidence/run.log" 2>&1 &
lab_pid=$!
trap 'if kill -0 "$lab_pid" 2>/dev/null; then kill -TERM "$lab_pid"; fi; wait "$lab_pid" 2>/dev/null || true' EXIT
python3 "$observer" --timeout 300 --namespace "vs-h-$lab_pid"
wait "$lab_pid"
trap - EXIT
