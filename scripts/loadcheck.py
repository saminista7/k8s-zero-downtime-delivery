#!/usr/bin/env python3
"""Send steady traffic at a URL and record every failure.

Used by the pipeline to answer one question during a rollout: did any request fail?
Runs until the stop file appears (or --max-seconds passes), then writes a JSON report
and exits 1 if anything failed or an expectation about versions was not met.

Each request opens a new connection, the way a load balancer without keep-alive to the
backends would, so every request is routed afresh by kube-proxy.
"""

import argparse
import json
import pathlib
import statistics
import sys
import time
import urllib.request


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8080/version")
    ap.add_argument("--rps", type=float, default=25)
    ap.add_argument("--stop-file", default="load.stop")
    ap.add_argument("--max-seconds", type=float, default=600)
    ap.add_argument("--out", default="load-report.json")
    ap.add_argument("--name", default="load test")
    ap.add_argument("--expect", default="", help="comma separated versions that must ALL be seen")
    ap.add_argument("--forbid", default="", help="comma separated versions that must NEVER be seen")
    args = ap.parse_args()

    stop = pathlib.Path(args.stop_file)
    stop.unlink(missing_ok=True)
    interval = 1 / args.rps
    ok, failures, latencies, versions, pods = 0, [], [], {}, set()
    started = time.monotonic()
    next_at = started

    while not stop.exists() and time.monotonic() - started < args.max_seconds:
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(args.url, timeout=2) as r:
                body = json.loads(r.read())
            ok += 1
            versions[body["version"]] = versions.get(body["version"], 0) + 1
            pods.add(body["pod"])
            latencies.append(time.monotonic() - t0)
        except Exception as e:  # any error at all counts as a dropped request
            failures.append({"at_s": round(t0 - started, 2), "error": repr(e)[:160]})
        next_at += interval
        time.sleep(max(0, next_at - time.monotonic()))

    q = statistics.quantiles(latencies, n=100) if len(latencies) >= 100 else None
    expect = [v for v in args.expect.split(",") if v]
    forbid = [v for v in args.forbid.split(",") if v]
    problems = []
    if failures:
        problems.append(f"{len(failures)} failed requests")
    problems += [f"expected to see version {v} but did not" for v in expect if v not in versions]
    problems += [f"saw forbidden version {v}" for v in forbid if v in versions]

    report = {
        "name": args.name,
        "duration_s": round(time.monotonic() - started, 1),
        "requests": ok + len(failures),
        "failed": len(failures),
        "versions": versions,
        "distinct_pods": len(pods),
        "latency_ms": {"p50": round(q[49] * 1000, 1), "p95": round(q[94] * 1000, 1), "p99": round(q[98] * 1000, 1)} if q else None,
        "first_failures": failures[:5],
        "problems": problems,
        "passed": not problems,
    }
    pathlib.Path(args.out).write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2))
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
