#!/usr/bin/env python3
"""Turn the load reports into a small Markdown table for the CI job summary."""
import glob
import json

print("| Scenario | Requests | Failed | Versions served | Pods | p50 / p95 / p99 (ms) | Result |")
print("|---|---|---|---|---|---|---|")
for path in sorted(glob.glob("load-*.json")):
    with open(path) as f:
        r = json.load(f)
    lat = r["latency_ms"]
    lat_s = f'{lat["p50"]} / {lat["p95"]} / {lat["p99"]}' if lat else "n/a"
    versions = ", ".join(f"{v} ({n})" for v, n in r["versions"].items())
    print(f'| {r["name"]} | {r["requests"]} | {r["failed"]} | {versions} | {r["distinct_pods"]} | {lat_s} | {"pass" if r["passed"] else "FAIL"} |')
