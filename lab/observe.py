"""Observe one existing VitalStream hospital namespace (Linux, read-only)."""
import argparse
import json
import re
import subprocess
import time
from pathlib import Path


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=3)


def bird_socket(namespace):
    for pid in output("/usr/sbin/ip", "netns", "pids", namespace).split():
        try:
            args = Path(f"/proc/{int(pid)}/cmdline").read_bytes().decode().split("\0")
            if Path(args[0]).name == "bird" and "-s" in args:
                return args[args.index("-s") + 1]
        except (FileNotFoundError, ProcessLookupError):
            continue
    return None


def sample(namespace, control):
    links = json.loads(output("/usr/sbin/ip", "-n", namespace, "-j", "link", "show", "dev", "primary"))
    protocols = output("/usr/sbin/birdc", "-r", "-s", control, "show", "protocols")
    peers = {}
    peer_lines = []
    for line in protocols.splitlines():
        fields = line.split()
        if len(fields) >= 5 and fields[0] in ("primary", "backup") and fields[1] == "BGP":
            peer_lines.append(line.strip())
            peers[fields[0]] = fields[5] if len(fields) > 5 else fields[3]
    routes = json.loads(output("/usr/sbin/ip", "-n", namespace, "-j", "route", "show", "10.20.1.0/24"))
    return {"admin": "up" if "UP" in links[0]["flags"] else "down",
            "primary_bgp": peers.get("primary", "unknown"),
            "backup_bgp": peers.get("backup", "unknown"),
            "route": next((route["dev"] for route in routes if "dev" in route), "absent")}, peer_lines


def observe(namespace, timeout):
    if not re.fullmatch(r"vs-h-[1-9][0-9]{0,9}", namespace):
        raise ValueError("Expected a VitalStream hospital namespace")
    deadline = time.monotonic() + timeout
    control = None
    phase = "baseline"
    started = time.time()
    previous_admin = None
    down_events = 0
    while time.monotonic() < deadline:
        try:
            control = control or bird_socket(namespace)
            if not control:
                time.sleep(.15)
                continue
            state, peer_lines = sample(namespace, control)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            time.sleep(.15)
            continue
        if previous_admin == "up" and state["admin"] == "down":
            down_events += 1
        previous_admin = state["admin"]
        healthy = (state["admin"] == "up" and state["route"] == "primary" and
                   state["primary_bgp"] == state["backup_bgp"] == "Established")
        backup = (state["admin"] == "down" and state["route"] == "backup" and
                  state["backup_bgp"] == "Established")
        if (phase == "baseline" and healthy) or (phase == "failover" and backup) or (phase == "restored" and healthy):
            now = time.time()
            print(json.dumps({"phase":phase, "start":int(started), "timestamp":now, "namespace":namespace,
                              "snapshot":{"device":"hospital-edge", "state":state,
                                          "logs":peer_lines, "metrics":{"admin_down_events":down_events}}}), flush=True)
            started = now
            down_events = 0
            if phase == "restored":
                return
            phase = "failover" if phase == "baseline" else "restored"
        time.sleep(.15)
    raise TimeoutError(f"Timed out waiting for {phase}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--namespace")
    source.add_argument("--gns3-run", type=Path, help="Evidence directory of an active GNS3 run")
    parser.add_argument("--timeout", type=int, default=120)
    args = parser.parse_args()
    namespace = args.namespace
    if args.gns3_run:
        namespace, _ = (args.gns3_run / "namespaces").read_text().split()
    observe(namespace, args.timeout)
