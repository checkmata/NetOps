"""Observe one existing VitalStream hospital namespace (Linux, read-only)."""
import argparse
import json
import stat
import tempfile
from ipaddress import IPv4Network
import re
import subprocess
import time
from pathlib import Path


IP = "/usr/sbin/ip"
PREFIX = str(IPv4Network(Path(__file__).with_name("cloud-prefix.txt").read_text().strip()))


def checked_namespace(value):
    if not re.fullmatch(r"vs-h-[1-9]\d{0,9}", value, re.ASCII):
        raise ValueError("Expected a VitalStream hospital namespace")
    return f"vs-h-{int(value[5:])}"


def checked_socket(value):
    root = Path(tempfile.gettempdir())
    match = re.fullmatch(re.escape(root.as_posix()) + r"/(tmp\.[A-Za-z0-9]{10})/hospital\.ctl", value)
    if not match:
        raise ValueError("Unexpected BIRD socket location")
    path = root / match.group(1) / "hospital.ctl"
    folder = path.parent.lstat()
    if not stat.S_ISDIR(folder.st_mode) or folder.st_uid != 0 or folder.st_mode & 0o077:
        raise ValueError("Unsafe BIRD directory")
    if not stat.S_ISSOCK(path.lstat().st_mode):
        raise ValueError("Expected a Unix socket")
    return path.as_posix()


def output(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.DEVNULL, timeout=3)


def bird_socket(namespace):
    pids = {int(pid) for pid in output(IP, "netns", "pids", namespace).split()}
    for directory in Path(tempfile.gettempdir()).glob("tmp.??????????"):
        if not re.fullmatch(r"tmp\.[A-Za-z0-9]{10}", directory.name):
            continue
        try:
            socket = checked_socket((directory / "hospital.ctl").as_posix())
            pidfile = directory / "hospital.pid"
            if stat.S_ISREG(pidfile.lstat().st_mode) and int(pidfile.read_text()) in pids:
                return socket
        except (FileNotFoundError, NotADirectoryError, ValueError):
            continue
    return None


def sample(namespace, control):
    links = json.loads(output(IP, "-n", namespace, "-j", "link", "show", "dev", "primary"))
    protocols = output("/usr/sbin/birdc", "-r", "-s", control, "show", "protocols")
    peers = {}
    peer_lines = []
    for line in protocols.splitlines():
        fields = line.split()
        if len(fields) >= 5 and fields[0] in ("primary", "backup") and fields[1] == "BGP":
            peer_lines.append(line.strip())
            peers[fields[0]] = fields[5] if len(fields) > 5 else fields[3]
    routes = json.loads(output(IP, "-n", namespace, "-j", "route", "show", PREFIX))
    return {"admin": "up" if "UP" in links[0]["flags"] else "down",
            "primary_bgp": peers.get("primary", "unknown"),
            "backup_bgp": peers.get("backup", "unknown"),
            "route": next((route["dev"] for route in routes if "dev" in route), "absent")}, peer_lines


def reached_phase(phase, state):
    if state["backup_bgp"] != "Established":
        return False
    if phase == "failover":
        return state["admin"] == "down" and state["route"] == "backup"
    return (state["admin"] == "up" and state["route"] == "primary"
            and state["primary_bgp"] == "Established")


def samples(namespace, deadline):
    control = None
    while time.monotonic() < deadline:
        try:
            control = control or bird_socket(namespace)
            if not control:
                time.sleep(.15)
                continue
            yield sample(namespace, control)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired):
            time.sleep(.15)
            continue
        time.sleep(.15)


def observe(namespace, timeout):
    namespace = checked_namespace(namespace)
    deadline = time.monotonic() + timeout
    phase = "baseline"
    started = time.time()
    previous_admin = None
    down_events = 0
    for state, peer_lines in samples(namespace, deadline):
        if previous_admin == "up" and state["admin"] == "down":
            down_events += 1
        previous_admin = state["admin"]
        if reached_phase(phase, state):
            now = time.time()
            print(json.dumps({"phase":phase, "start":int(started), "timestamp":now, "namespace":namespace,
                              "snapshot":{"device":"hospital-edge", "state":state,
                                          "logs":peer_lines, "metrics":{"admin_down_events":down_events}}}), flush=True)
            started = now
            down_events = 0
            if phase == "restored":
                return
            phase = "failover" if phase == "baseline" else "restored"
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
