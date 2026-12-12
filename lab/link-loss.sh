#!/usr/bin/env bash
# Emit a snapshot from a temporary Linux network namespace.
set -euo pipefail
ns="netops-demo-$$"
ip netns add "$ns"
trap 'ip netns del "$ns"' EXIT
ip -n "$ns" link add sensor0 type veth peer name peer0
ip -n "$ns" link set sensor0 up
ip -n "$ns" link set peer0 up
read_stat() {
    local field="$1"
    ip netns exec "$ns" cat "/sys/class/net/sensor0/$field"
}
[[ $(read_stat carrier) == 1 ]]
before=$(read_stat carrier_changes)
ip -n "$ns" link set peer0 down
for ((i=0; i<20; i++)); do
    [[ $(read_stat carrier) == 0 ]] && break
    sleep 0.1
done
[[ $(read_stat carrier) == 0 ]]
after=$(read_stat carrier_changes)
((after > before))
printf '{"device":"sensor0","state":{"carrier":"down"},"metrics":{"carrier_changes":%d}}\n' "$((after-before))"
