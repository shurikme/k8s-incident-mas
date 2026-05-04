from __future__ import annotations

from typing import List

from collectors.app_metrics import AppMetricsCollector
from collectors.base import SymptomCollector
from collectors.k8s_events import KubernetesEventCollector
from collectors.k8s_status import KubernetesStatusCollector
from collectors.pod_logs import PodLogCollector
from collectors.prometheus import PrometheusCollector


def get_collectors(
    *,
    enable_prometheus_metrics: bool,
    prometheus_base_url: str,
    prometheus_timeout_seconds: int,
    latency_threshold_seconds: float,
    error_rate_threshold: float,
    latency_query_template: str,
    error_rate_query_template: str,
    enable_app_metrics: bool = False,
    app_metrics_port: int = 8080,
    app_metrics_path: str = "/metrics",
    app_metrics_timeout_seconds: int = 5,
    app_metrics_latency_metric: str = "http_request_duration_seconds",
    app_metrics_error_rate_metric: str = "http_error_rate",
) -> List[SymptomCollector]:
    return [
        KubernetesStatusCollector(),
        KubernetesEventCollector(),
        PodLogCollector(),
        PrometheusCollector(
            enabled=enable_prometheus_metrics,
            base_url=prometheus_base_url,
            timeout_seconds=prometheus_timeout_seconds,
            latency_threshold_seconds=latency_threshold_seconds,
            error_rate_threshold=error_rate_threshold,
            latency_query_template=latency_query_template,
            error_rate_query_template=error_rate_query_template,
        ),
        AppMetricsCollector(
            enabled=enable_app_metrics,
            port=app_metrics_port,
            path=app_metrics_path,
            timeout_seconds=app_metrics_timeout_seconds,
            latency_threshold_seconds=latency_threshold_seconds,
            error_rate_threshold=error_rate_threshold,
            latency_metric=app_metrics_latency_metric,
            error_rate_metric=app_metrics_error_rate_metric,
        ),
    ]
