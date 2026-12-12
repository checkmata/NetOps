"""Merge monitoring exports for one device and observation window into an API snapshot."""
import argparse
import json
from pathlib import Path

from app import BOOKS, Snapshot

METRICS = {name for book in BOOKS for name in book["minimum"]}


def read_export(path):
    root = Path.cwd().resolve()
    if path.is_absolute() or ".." in path.parts or path.suffix != ".json":
        raise ValueError("Expected a relative JSON export")
    resolved = (root / path).resolve(strict=True)
    if not resolved.is_relative_to(root) or not resolved.is_file() or resolved.suffix != ".json":
        raise ValueError("Export outside the working directory")
    return json.loads(resolved.read_text(encoding="utf-8-sig"))


def collect_metrics(device, start, end, prom):
    metrics = {}
    if prom["status"] != "success" or prom["data"]["resultType"] != "vector":
        raise ValueError("Expected a successful Prometheus instant vector")
    for row in prom["data"]["result"]:
        labels = row["metric"]
        stamp, value = row["value"]
        name = labels.get("__name__", "").removeprefix("netops_")
        if labels.get("device") == device and name in METRICS and start <= float(stamp) <= end:
            if name in metrics:
                raise ValueError(f"Aggregate {name} to one series per device before export")
            metrics[name] = float(value)
    return metrics


def merge(device, start, end, prom, loki, state):
    if end < start or end - start > 3600:
        raise ValueError("Expected a window of at most one hour")
    metrics = collect_metrics(device, start, end, prom)
    logs = []
    if loki["status"] != "success" or loki["data"]["resultType"] != "streams":
        raise ValueError("Expected a successful Loki streams response")
    for stream in loki["data"]["result"]:
        if stream["stream"].get("device") == device:
            logs.extend((int(ns), line) for ns, line in stream["values"]
                        if start * 10**9 <= int(ns) <= end * 10**9)
    if state["device"] != device or not start <= state["timestamp"] <= end:
        raise ValueError("Device state is outside the requested scope")
    return Snapshot(device=device, metrics=metrics, state=state["state"],
                    logs=[line for _, line in sorted(logs)[-64:]])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("device")
    parser.add_argument("start", type=int)
    parser.add_argument("end", type=int)
    for source in ("prometheus", "loki", "state"):
        parser.add_argument(source, type=Path)
    args = parser.parse_args()
    documents = [read_export(path) for path in (args.prometheus, args.loki, args.state)]
    print(merge(args.device, args.start, args.end, *documents).model_dump_json())
