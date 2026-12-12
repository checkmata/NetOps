"""Stream lab observations to the NetOps API, optionally via Prometheus and Loki."""
import argparse
import json
import sys
import time
import uuid
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from monitoring import merge

PROM = "http://127.0.0.1:9090"
LOKI = "http://127.0.0.1:3100"
GATEWAY = "http://127.0.0.1:9091"



def call(url, payload=None, method=None, content_type="application/json"):
    request = Request(url, data=payload, method=method, headers={"Content-Type": content_type})
    with urlopen(request, timeout=20) as response:
        raw = response.read()
    return json.loads(raw) if raw else None


def from_services(event, run):
    snapshot = event["snapshot"]
    phase = event["phase"]
    if phase not in {"baseline", "failover", "restored"} or snapshot["device"] != "hospital-edge":
        raise ValueError("Unknown VitalStream event")
    group = f"{GATEWAY}/metrics/job/netops/device/hospital-edge/run/{run}/phase/{phase}"
    labels = {"device":"hospital-edge", "run":run, "phase":phase}
    selector = ",".join(f'{key}="{value}"' for key, value in labels.items())
    ns = int(event["timestamp"] * 10**9)
    values = [[str(ns + index), line] for index, line in enumerate(snapshot["logs"])]
    stream = {"streams":[{"stream":labels, "values":values}]}
    count = int(snapshot["metrics"]["admin_down_events"])
    call(group, f"# TYPE netops_admin_down_events gauge\nnetops_admin_down_events {count}\n".encode(),
         method="PUT", content_type="text/plain")
    try:
        call(LOKI + "/loki/api/v1/push", json.dumps(stream).encode())
        deadline = time.monotonic() + 60
        while time.monotonic() < deadline:
            end = int(time.time()) + 1
            prom = call(PROM + "/api/v1/query?" + urlencode({"query":"netops_admin_down_events{" + selector + "}"}))
            logs = call(LOKI + "/loki/api/v1/query_range?" + urlencode({
                "query":"{" + selector + "}", "start":ns - 1, "end":end * 10**9, "limit":64}))
            merged = merge("hospital-edge", int(event["timestamp"]), end, prom, logs,
                           {"device":"hospital-edge", "timestamp":event["timestamp"], "state":snapshot["state"]})
            if "admin_down_events" in merged.metrics and merged.logs:
                return merged.model_dump()
            time.sleep(.5)
        raise TimeoutError("Prometheus scrape or Loki event missing for this run and phase")
    finally:
        call(group, method="DELETE")


def recovery(events):
    """Summarize one complete run using observation time, not ingestion latency."""
    if [e[:2] for e in events] != [("baseline", None), ("failover", "primary_admin_down"), ("restored", None)]:
        return None
    first, start, end = [e[2] for e in events]
    if not 0 < first <= start < end:
        raise ValueError("Invalid observation times")
    return {"cause": events[1][1], "started_at": start, "restored_at": end,
            "duration_seconds": round(end - start, 3)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--services", action="store_true", help="Round-trip metrics and events through the local stack")
    parser.add_argument("--verify", action="store_true", help="Require the complete three-phase lab demonstration")
    parser.add_argument("--api-port", type=int, default=8000, help="Local NetOps API port")
    args = parser.parse_args()
    run = uuid.uuid4().hex
    phases = []
    for line in sys.stdin:
        event = json.loads(line)
        snapshot = from_services(event, run) if args.services else event["snapshot"]
        result = call(f"http://127.0.0.1:{args.api_port}/diagnose", json.dumps(snapshot).encode())
        if args.services:
            labels = {"device": snapshot["device"], "run": run, "phase": event["phase"], "source": "netops"}
            line = " | ".join([event["phase"], snapshot["state"]["route"], result["status"],
                               result["cause"] or "aucune cause retenue"])
            stream = {"stream": labels, "values": [[str(time.time_ns()), line]]}
            call(LOKI + "/loki/api/v1/push", json.dumps({"streams": [stream]}).encode())
        print(json.dumps({"phase":event["phase"], "observed_at":event["timestamp"],
                          "snapshot":snapshot, "diagnosis":result}, ensure_ascii=True), flush=True)
        phases.append((event["phase"], result["cause"], event["timestamp"]))
    summary = recovery(phases)
    if args.verify and summary is None:
        raise RuntimeError(f"Incomplete or unexpected diagnosis sequence: {phases}")
    if summary and args.services:
        stream = {"stream": {"source": "recovery", "device": "hospital-edge", "run": run},
                  "values": [[str(time.time_ns()), json.dumps(summary)]]}
        call(LOKI + "/loki/api/v1/push", json.dumps({"streams": [stream]}).encode())


if __name__ == "__main__":
    main()
