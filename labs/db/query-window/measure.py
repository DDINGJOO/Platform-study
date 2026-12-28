"""Compare two SELECT 1 schedules over the same real-time observation window."""
import json
import platform
import sqlite3
import time
from contextlib import closing

SECONDS = 100
TOTAL = 294
NS = 1_000_000_000


def schedules():
    # Midpoints keep the evenly spaced requests away from the window edges.
    steady = [(2 * i + 1) * SECONDS * NS // (2 * TOTAL) for i in range(TOTAL)]
    # One batch per 20 seconds, starting halfway through the first second.
    burst = [(i % 5 * 20) * NS + NS // 2 for i in range(TOTAL)]
    return sorted((ts, name) for name, times in (("steady", steady), ("burst", burst))
                  for ts in times)


def summarize(offsets):
    if len(offsets) != TOTAL or any(not 0 <= t < SECONDS * NS for t in offsets):
        raise ValueError("incomplete window or late completion")
    counts = [0] * SECONDS
    for t in offsets:
        counts[t // NS] += 1
    return {"total": sum(counts), "per_second": counts, "mean_qps": sum(counts) / SECONDS,
            "min": min(counts), "max": max(counts), "zero_seconds": counts.count(0)}


def wait_until(deadline):
    remaining = deadline - time.monotonic_ns()
    if remaining > 0:
        time.sleep(remaining / NS)


def measure():
    events = schedules()
    done = {"steady": [], "burst": []}
    with closing(sqlite3.connect(":memory:")) as a, closing(sqlite3.connect(":memory:")) as b:
        db = {"steady": a, "burst": b}
        start = time.monotonic_ns()
        for target, name in events:
            wait_until(start + target)
            if db[name].execute("SELECT 1").fetchone() != (1,):
                raise RuntimeError("unexpected query result")
            done[name].append(time.monotonic_ns() - start)
        wait_until(start + SECONDS * NS)
    return {"python": platform.python_version(), "sqlite": sqlite3.sqlite_version,
            "window_seconds": SECONDS, "query": "SELECT 1",
            "results": {k: summarize(v) for k, v in done.items()}}


if __name__ == "__main__":
    print(json.dumps(measure(), indent=2))
