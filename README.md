# k8s-incident-mas

Prototype of a multi-agent decision-support system for incident response in
Kubernetes. The system coordinates observation, diagnosis, action selection,
execution, and recovery verification through a shared `Incident` custom
resource.

## Implemented Configurations

The repository contains three configurations used in the experimental
evaluation:

- `mas`: five-agent decision-support system in the `incident-system` namespace.
- `baseline`: rule-based controller in the `incident-system-baseline` namespace.
- `platform`: native Kubernetes behavior without an additional controller.

The `mas` and `baseline` configurations use the same `Incident` CRD, the same
workload scenarios, and separated namespaces to avoid cross-interference.

## Repository Layout

- `common/`: shared models, metrics, Kubernetes client helpers, and Bayesian diagnostics.
- `collectors/`: symptom collectors for Kubernetes state, events, logs, and application metrics.
- `plugins/`: diagnostic and action-selection plugins used by the multi-agent system.
- `baseline_rules/`: direct symptom-to-action rules for the baseline controller.
- `recovery_plugins/`: scenario-specific recovery checks.
- `services/`: controller services for observation, diagnosis, action selection, execution, recovery, and baseline operation.
- `deploy/`: CRD, RBAC, and deployment manifests for the multi-agent system.
- `deploy-baseline/`: RBAC and deployment manifests for the rule-based baseline.
- `manifests/`: experimental workload manifests.
- `artifacts/`: experimental protocol, processed dataset, and generated result tables.
- `tests/`: unit tests for the Bayesian diagnostic engine.

## Experimental Scenarios

The evaluation covers six Kubernetes incident scenarios:

- `startup_misconfiguration`: container startup failure caused by an invalid command or configuration.
- `memory_pressure`: runtime out-of-memory failure caused by insufficient memory limits.
- `image_pull_failure`: image retrieval failure caused by an unavailable container image.
- `probe_failure`: deterministic liveness/readiness probe failure.
- `traffic_overload`: application-level degradation visible through latency and error-rate metrics.
- `crashloop_oom`: out-of-memory during startup, exposed as a CrashLoopBackOff trajectory.

## Experimental Design

The reported experiment matrix is:

```text
6 scenarios x 3 configurations x 10 runs = 180 runs
```

The protocol is described in `artifacts/protocol/experimental_protocol.md`.
The processed dataset and result tables are provided in `artifacts/processed/`.
The individual Kubernetes runs can be reproduced manually by applying the
corresponding workload and `Incident` manifests for each scenario and
configuration.

## Build and Deploy Manually

Build the controller image inside minikube:

```bash
eval "$(minikube docker-env)"
docker build -t k8s-incident-mas:latest .
```

Deploy the multi-agent system:

```bash
kubectl apply -k deploy/
```

Deploy the rule-based baseline:

```bash
kubectl apply -k deploy-baseline/
```

Create workload namespaces:

```bash
kubectl apply -f manifests/namespace-mas.yaml
kubectl apply -f manifests/namespace-baseline.yaml
kubectl apply -f manifests/namespace.yaml
```

## Result Artifacts

The processed dataset and generated tables are stored in `artifacts/processed/`:

- `dataset.csv`: one row per experimental run.
- `dataset_summary.json`: aggregate run counts by configuration and scenario.
- `table_4_per_scenario.*`: per-scenario comparison.
- `table_5_aggregate.*`: aggregate comparison.
- `table_6_uncertainty.*`: uncertainty metrics for the multi-agent system.
- `table_7_traffic_overload.*`: application-level traffic-overload metrics.

Raw Kubernetes outputs are not part of the public release. The published
processed files are sufficient to inspect the values reported in the article.

## Manual Approval

Semi-automatic scenarios enter the `ManualReviewRequired` phase. To approve a
pending action, read the current `decisionId`:

```bash
kubectl get incident faulty-startup-001 -n incident-system -o yaml
```

Then patch the incident with the same decision identifier:

```bash
kubectl patch incident faulty-startup-001 -n incident-system --type merge \
  -p '{"spec":{"operatorDecision":{"approved":true,"decisionId":"<DECISION_ID>","comment":"approved by operator"}}}'
```

The action agent then moves the incident to `ApprovedForExecution`, the
executor applies the selected action, and the recovery agent verifies the
outcome.
