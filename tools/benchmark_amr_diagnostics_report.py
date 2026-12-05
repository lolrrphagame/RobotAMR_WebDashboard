#!/usr/bin/env python3
"""Reproducible synthetic scale benchmark for the offline AMR JSONL analyzer."""
import argparse
import json
import os
from pathlib import Path
import resource
import subprocess
import sys
import tempfile
import time

from amr_diagnostics_report import analyze


def analyze_child(path):
    started = time.perf_counter()
    result = analyze([path])
    elapsed = time.perf_counter() - started
    print(json.dumps({"records": result["record_count"], "seconds": elapsed,
                      "max_rss_kb": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                      "malformed": len(result["malformed_records"])}))


def generate(path, count):
    wall = "2026-01-01T00:00:00+00:00"
    with path.open("w", encoding="utf-8") as stream:
        for index in range(count):
            row = {"event": "scan_sample", "host": "synthetic-host",
                   "process_instance": "synthetic-process", "wall_time": wall,
                   "wall_time_ns": 1767225600000000000 + index,
                   "monotonic_ns": index, "callback_interval_ms": 20.0,
                   "scan_header_age_ms": float(index % 100)}
            stream.write(json.dumps(row, separators=(",", ":")) + "\n")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--sizes", nargs="+", type=int, default=[10_000, 100_000, 1_000_000])
    parser.add_argument("--child", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        analyze_child(args.child)
        return
    script = Path(__file__).resolve()
    results = []
    with tempfile.TemporaryDirectory(prefix="amr-analyzer-scale-") as tmp:
        root = Path(tmp)
        for count in args.sizes:
            path = root / f"synthetic-{count}.jsonl"
            generate(path, count)
            run = subprocess.run([sys.executable, str(script), "--child", str(path)],
                                 capture_output=True, text=True, check=True,
                                 env=dict(os.environ, PYTHONDONTWRITEBYTECODE="1"))
            item = json.loads(run.stdout)
            item.update({"input_records": count, "file_bytes": path.stat().st_size,
                         "provenance": "synthetic JSONL; no robot or ROS data"})
            results.append(item)
    print(json.dumps({"benchmark": "amr_diagnostics_report", "results": results}, indent=2))


if __name__ == "__main__":
    main()
