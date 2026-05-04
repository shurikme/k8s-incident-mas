# Research Artifacts

This directory contains the experimental protocol, processed dataset, and
generated result tables for the Kubernetes incident-response evaluation.

## Layout

```text
artifacts/
├── README.md
├── protocol/
│   ├── cluster_setup.md
│   └── experimental_protocol.md
└── processed/
    ├── dataset.csv
    ├── dataset_summary.json
    ├── table_4_per_scenario.md     / .csv
    ├── table_5_aggregate.md        / .csv
    ├── table_6_uncertainty.md      / .csv
    └── table_7_traffic_overload.md / .csv
```

## Contents

`processed/dataset.csv` has one row per run and 35 columns covering identity,
outcome, latency, diagnostic quality, safety, platform state, and
application-level traffic metrics.

The published experiment matrix contains:

```text
6 scenarios x 3 configurations x 10 runs = 180 runs
```

The result tables in `processed/` correspond to the tables reported in the
article:

- `table_4_per_scenario.*`: per-scenario comparison.
- `table_5_aggregate.*`: aggregate comparison.
- `table_6_uncertainty.*`: uncertainty metrics for the multi-agent system.
- `table_7_traffic_overload.*`: application-level traffic-overload metrics.

## Reproduction Notes

The environment setup is described in `protocol/cluster_setup.md`. The
experimental procedure and metric definitions are described in
`protocol/experimental_protocol.md`.

Raw Kubernetes run outputs are not included in the public artifact. The
experiments can be repeated manually by following the protocol and applying the
corresponding manifests for each scenario and configuration.
