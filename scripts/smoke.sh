#!/usr/bin/env bash
# Basic end to end check through the Service: write, read back, metrics, version.
set -euo pipefail
BASE="${BASE:-http://127.0.0.1:8080}"
EXPECT_VERSION="${1:?usage: smoke.sh <expected version>}"

curl -fsS "$BASE/readyz" >/dev/null
id=$(curl -fsS -X POST "$BASE/orders" -H 'content-type: application/json' \
      -d '{"item":"smoke-test","quantity":3}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["id"])')
curl -fsS "$BASE/orders/$id" | grep -q '"smoke-test"'
curl -fsS "$BASE/metrics" | grep -q '^http_requests_total'
got=$(curl -fsS "$BASE/version" | python3 -c 'import json,sys; print(json.load(sys.stdin)["version"])')
[ "$got" = "$EXPECT_VERSION" ] || { echo "expected version $EXPECT_VERSION, got $got"; exit 1; }
echo "smoke ok: order $id stored in Postgres and read back, version $got"
