# Zero-downtime delivery on Kubernetes

[![ci](https://github.com/saminista7/k8s-zero-downtime-delivery/actions/workflows/ci.yml/badge.svg)](https://github.com/saminista7/k8s-zero-downtime-delivery/actions/workflows/ci.yml)

Most Kubernetes demos stop at "the pods are running". I wanted to answer a harder question: if I ship a new version while people are using the service, does anyone notice? And if I ship a broken version, does it fix itself?

This repository is a small orders API, a Helm chart for it, and a pipeline that answers both questions on every push. It creates a real three-node cluster, sends steady traffic at the service, and fails the build if a single request is dropped.

## What the pipeline proves

These numbers are from an actual run on GitHub Actions. Every push produces a fresh table in the job summary.

| Scenario | Requests | Failed | Versions served | Result |
|---|---|---|---|---|
| Rolling upgrade from v1 to v2 | 570 | 0 | v1 (367), v2 (203) | pass |
| A broken release is shipped | 2,119 | 0 | v2 only | rolled back by itself |
| A node is drained | 428 | 0 | v2 | pass |

1. **Rolling upgrade.** Traffic keeps flowing while v1 pods are replaced by v2 pods. The test requires that both versions were seen and that nothing failed.
2. **Broken release.** A version whose readiness check can never pass is deployed. Helm waits, gives up, and rolls back. Users only ever see v2, and the test checks that the broken version never served a request.
3. **Node drain.** One worker node is emptied, the way it would be during maintenance. Pods move to the other node without dropping traffic.

## How a change gets to the cluster

```
push
 ├─ lint and unit tests            ruff, pytest
 ├─ chart checks                   helm lint, schema validation of the rendered manifests, Dockerfile lint
 ├─ build, scan, publish           multi-stage image, vulnerability scan, non-root check, push to GHCR by commit SHA
 └─ deploy and test                kind cluster, Postgres, helm install, smoke test, the three scenarios above
```

The scan step is not decoration. On the first run it failed the build because the base image had fixable OpenSSL issues and one Python dependency had known vulnerabilities. I patched both and it passed.

## Why no request is dropped

A rolling update can drop requests in a few places. Each one has a specific fix in the chart.

**The pod is killed before traffic stops arriving.** When Kubernetes deletes a pod, it tells the pod to stop and removes it from the Service at the same time. Those two things race. For a moment, some nodes still send new connections to a pod that is already shutting down. The fix is a `preStop` sleep of 10 seconds: the pod keeps serving while the removal spreads across the cluster, and only then gets the stop signal.

**Capacity dips during the rollout.** The strategy is `maxUnavailable: 0` and `maxSurge: 1`. A new pod must be ready before an old one is taken away.

**Traffic reaches a pod that is not ready.** Readiness and liveness are separate endpoints on purpose. `/readyz` checks the database and decides whether the pod gets traffic. `/healthz` only says the process is alive. If liveness checked the database, a short database outage would restart every pod at once.

**Maintenance removes too many pods together.** A PodDisruptionBudget keeps at least two running during a drain, and a topology spread constraint places them on different nodes.

**A schema change breaks the old pods.** Migrations run as a Helm hook before any new pod starts, and take a Postgres advisory lock so two of them cannot run at once. Because old pods keep serving during the rollout, migrations have to be backwards compatible: add first, remove in a later release.

## What else is in the chart

- Runs as a non-root user with a read-only filesystem and all Linux capabilities dropped
- NetworkPolicy that allows the app to reach DNS and Postgres and nothing else
- Resource requests and limits, plus an optional HorizontalPodAutoscaler
- No service account token mounted, since the app never talks to the Kubernetes API
- Prometheus metrics at `/metrics`, labelled by route template so the label count stays small

## Run it yourself

You need Docker, [kind](https://kind.sigs.k8s.io/), kubectl and Helm.

```
make cluster     # three node cluster plus a lab Postgres
make image       # build and load the image
make deploy      # install v1
make smoke
```

Then open a second terminal and watch for dropped requests while you upgrade:

```
python scripts/loadcheck.py --expect v1,v2      # terminal 1, stop it with: touch load.stop
make upgrade                                    # terminal 2
```

To see the rollback, run `make break`. Clean up with `make destroy`.

## Layout

```
app/                 the API and its migrations
chart/orders-api/    Helm chart
deploy/kind/         cluster config and the lab database
scripts/             load checker, smoke test, results table
.github/workflows/   the pipeline
```

## Limits

- The cluster is kind, running inside the CI runner. It behaves like Kubernetes because it is Kubernetes, but it is not a cloud cluster with a real load balancer in front.
- The load checker opens a new connection for each request. A client holding a long keep-alive connection to a pod that is shutting down needs connection draining at the load balancer, which this setup does not have.
- Postgres here is a single lab pod. In a real environment it would be a managed database and the chart would just be given its secret.
- The autoscaler is in the chart and validated, but not exercised, because the test cluster has no metrics server.
