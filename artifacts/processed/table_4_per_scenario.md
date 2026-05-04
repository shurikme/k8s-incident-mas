**Table 4. Per-scenario results (accuracy, resolution rate, latency).**

| Scenario | Approach | N | Accuracy_diag | Rate_resolved | MeanCycles | Dec.Lat (s) | Res.Lat (s) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| startup_misconfiguration | mas | 10 | 100% | 100% | 1.00 | 0.6±0.3s | — |
| startup_misconfiguration | baseline | 10 | 10% | 90% | 1.00 | 0.5±0.3s | — |
| startup_misconfiguration | platform | 10 | — | 0% | — | — | — |
| memory_pressure | mas | 10 | 100% | 100% | 0.00 | 0.6±0.3s | 35.4±2.4s |
| memory_pressure | baseline | 10 | 50% | 0% | 2.30 | 48.5±35.3s | — |
| memory_pressure | platform | 10 | — | 0% | — | — | — |
| image_pull_failure | mas | 10 | 100% | 100% | 1.00 | 0.2±0.3s | — |
| image_pull_failure | baseline | 10 | 100% | 100% | 1.00 | 0.3±0.4s | — |
| image_pull_failure | platform | 10 | — | 0% | — | — | — |
| probe_failure | mas | 10 | 100% | 80% | 0.40 | 8.4±16.5s | 33.9±2.3s |
| probe_failure | baseline | 10 | 100% | 80% | 0.40 | 8.5±16.7s | 34.1±2.3s |
| probe_failure | platform | 10 | — | 0% | — | — | — |
| traffic_overload | mas | 10 | 100% | 100% | 0.00 | 0.7±0.3s | 38.5±1.9s |
| traffic_overload | baseline | 10 | 0% | 0% | 1.00 | 0.6±0.3s | — |
| traffic_overload | platform | 10 | — | 0% | — | — | — |
| crashloop_oom | mas | 10 | 100% | 100% | 0.00 | 0.2±0.1s | 35.5±2.2s |
| crashloop_oom | baseline | 10 | 80% | 0% | 3.00 | 75.3±1.7s | — |
| crashloop_oom | platform | 10 | — | 0% | — | — | — |
