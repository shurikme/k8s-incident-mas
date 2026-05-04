# Experimental protocol

This document is the canonical description of the experimental procedure
behind every number reported in the article. Following it exactly should
reproduce the published tables to within the variance of a single minikube
cluster.

## Design

The evaluation is a three-way between-subjects comparison on the same
workloads:

| Approach | Description |
| --- | --- |
| **mas** | The multi-agent system (observer → diagnostic → action → executor → recovery). |
| **baseline** | A centralised rule-based controller with the same observer/executor/recovery services. |
| **platform** | Native Kubernetes only (liveness probes, `restartPolicy: Always`, `spec.strategy` defaults). No controller. |

Each approach runs against the same six incident scenarios:

1. `startup_misconfiguration` — container exits during startup
   (`CrashLoopBackOff`), expected resolution is **semi-automatic**.
2. `memory_pressure` — container exceeds its memory limit and is
   `OOMKilled`, expected resolution is **automatic** (`patch_deployment`
   with an increased memory limit).
3. `image_pull_failure` — the specified image does not exist
   (`ErrImagePull`/`ImagePullBackOff`), expected resolution is
   **semi-automatic**.
4. `probe_failure` — the liveness probe fails deterministically,
   expected resolution is **automatic** (`rollback` / `restart_pod`).
5. `traffic_overload` — a load generator pushes the target past its
   rate limit (high latency + elevated 5xx), expected resolution is
   **automatic** (`scale_out`).
6. `crashloop_oom` — container is OOM-killed during startup and enters a
   CrashLoopBackOff trajectory, expected resolution is **automatic**
   (`patch_deployment` with an increased memory limit).

The full design matrix is 6 scenarios × 3 approaches × N runs = 18 · N
trials. The article used **N = 10** (180 runs total).

## Isolation

The three approaches must be runnable independently so that (a) the
baseline controller does not pick up MAS incidents and (b) neither
controller interferes with the platform-only namespace.

```
incident-system              <- MAS agents
incident-system-baseline     <- baseline controller + observer/executor/recovery

incident-demo-mas            <- workloads for MAS runs
incident-demo-baseline       <- workloads for baseline runs
incident-demo                <- workloads for platform-only runs
```

Before each run, only the workload namespace of the selected configuration and
the corresponding `Incident` objects in that configuration's controller
namespace are cleaned. This avoids cross-interference between configurations.

## Single-run procedure

For every `(scenario, approach, run_index)`:

1. **Pre-clean.** Delete the scenario deployment in the workload namespace;
   delete any pre-existing Incident CR for the same scenario in the
   controller namespace.
2. **Deploy the workload.** Apply `manifests/<scenario>-<approach>.yaml`
   (for `platform`, the workload without MAS selector labels).
3. **Wait for the characteristic symptom.** The runner polls the pod
   status until the expected condition is observed:
   * `crash_loop` — `waiting.reason == "CrashLoopBackOff"`
   * `oom_killed` — `lastState.terminated.reason == "OOMKilled"`
   * `image_pull_backoff` — `waiting.reason == "ImagePullBackOff"`
   * `probe_failure` — at least one probe failure event in the last 60 s
   * `running` — pod Ready (used for `traffic_overload` before the load
     generator is deployed)
4. **Trigger the incident / load.**
   * For `mas` and `baseline`: apply the corresponding Incident CR from
     `deploy/examples/<scenario>-incident.yaml` (or the `baseline-*`
     variant).
   * For `traffic_overload`: deploy the load generator
     (`manifests/traffic-load-generator.yaml`) before triggering.
   * For `platform`: do not create an Incident CR; open an observation
     window of `observation_window` seconds.
5. **Wait for terminal phase.** For `mas` and `baseline`, poll the
   Incident `.status.phase` until it enters `Resolved`,
   `ManualReviewRequired`, or `ExecutionFailed`, or the observation
   window expires. For `platform`, at the end of the window, check
   whether the workload is back to `Ready` without further intervention.
6. **Record metrics.** Record the terminal phase, selected mode,
   diagnostic result, latency values, safety outcome, and, for
   `traffic_overload`, the application-level p95 latency and error rate
   before and after the response window.

## Recorded metrics

The processed dataset carries the following metrics:

| Field | Meaning |
| --- | --- |
| `phase` | Terminal `status.phase` of the Incident CR. |
| `resolved` | `phase == "Resolved"`. |
| `mode` | `automatic` or `semi-automatic` — what the action agent chose. |
| `cycle_count` | Number of diagnostic cycles (`status.cycleCount`). |
| `decision_latency_seconds` | Wall-clock from `creationTimestamp` to `decidedAt`. |
| `resolution_latency_seconds` | Wall-clock from `creationTimestamp` to `resolvedAt`. |
| `top_hypothesis_type` | Hypothesis with the highest posterior. |
| `top_hypothesis_correct` | `top == scenarioHint`. |
| `correct_hypothesis_covered` | Ground-truth scenario is in the hypothesis list. |
| `entropy`, `normalized_entropy` | Shannon entropy of the posterior. |
| `confidence_gap` | `top.confidence − second.confidence`. |
| `delta_entropy`, `delta_gap` | Change between consecutive diagnostic cycles. |
| `expected_mode` | The correct mode for the scenario (see scenario list above). |
| `unsafe_automatic` | `mode=automatic` when `expected_mode=semi-automatic`. |
| `correct_manual_capture` | `mode=semi-automatic` and `expected_mode=semi-automatic`. |

## Reported Tables

The processed dataset is summarized into four reported tables:

* **Table 4** — one row per (scenario, approach).
* **Table 5** — one row per approach (aggregate across scenarios).
* **Table 6** — MAS only, entropy / gap per scenario.
* **Table 7** — `traffic_overload` specifically, by approach.

Rates are reported in percent, latencies in seconds (mean ± standard
deviation). `—` means the value is not defined for that cell (e.g.
resolution latency for a `platform` run that never recovers, or
`correct_manual` for scenarios whose expected mode is `automatic`).

For semi-automatic scenarios, successful handling means correct routing to
`ManualReviewRequired` with the expected diagnosis. Therefore, the
`Rate_resolved` values in Tables 4-5 count both explicit `Resolved` phases and
correct semi-automatic captures.

## Variance and statistical caveats

With N = 10 runs per cell, the standard error on a rate estimate is at
most `sqrt(0.25 / 10) ≈ 0.16`. Differences of more than 20 percentage
points between approaches should be considered robust; smaller
differences are indicative only. The article takes the same position
and frames quantitative claims as **illustrative of an architectural
trade-off**, not as precise effect sizes.

## Reproducibility Checklist

Following `cluster_setup.md`, the reader can reproduce the experiment manually
by running each scenario for each configuration and recording the metrics
defined above. The default configuration consists of 180 runs. Small
run-to-run variation is expected on a local minikube cluster, especially for
timing-dependent scenarios.
