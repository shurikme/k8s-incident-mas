from __future__ import annotations

import logging
from typing import List, Optional

import requests

from collectors.base import CollectorContext, SymptomCollector
from common.models import Symptom

logger = logging.getLogger("prometheus-collector")


class PrometheusCollector(SymptomCollector):
    name = "prometheus"

    def __init__(
        self,
        *,
        enabled: bool,
        base_url: str,
        timeout_seconds: int,
        latency_threshold_seconds: float,
        error_rate_threshold: float,
        latency_query_template: str,
        error_rate_query_template: str,
    ) -> None:
        self.enabled = enabled
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self.latency_threshold_seconds = latency_threshold_seconds
        self.error_rate_threshold = error_rate_threshold
        self.latency_query_template = latency_query_template
        self.error_rate_query_template = error_rate_query_template

    def collect(self, context: CollectorContext) -> List[Symptom]:
        if not self.enabled:
            return []

        if not self.base_url:
            logger.warning("Prometheus collector enabled but base_url is empty")
            return []

        symptoms: List[Symptom] = []

        latency_query = self.latency_query_template.format(
            namespace=context.target.namespace,
            app=context.target.name,
        )
        latency_value = self.query_prometheus_value(latency_query)
        if latency_value is not None and latency_value > self.latency_threshold_seconds:
            symptoms.append(
                Symptom(
                    type="HIGH_LATENCY",
                    source="prometheus",
                    object_ref=f"{context.target.kind.lower()}/{context.target.namespace}/{context.target.name}",
                    value=latency_value,
                    details=f"Latency above threshold {self.latency_threshold_seconds}",
                )
            )

        error_rate_query = self.error_rate_query_template.format(
            namespace=context.target.namespace,
            app=context.target.name,
        )
        error_rate_value = self.query_prometheus_value(error_rate_query)
        if error_rate_value is not None and error_rate_value > self.error_rate_threshold:
            symptoms.append(
                Symptom(
                    type="HIGH_ERROR_RATE",
                    source="prometheus",
                    object_ref=f"{context.target.kind.lower()}/{context.target.namespace}/{context.target.name}",
                    value=error_rate_value,
                    details=f"Error rate above threshold {self.error_rate_threshold}",
                )
            )

        return symptoms

    def query_prometheus_value(self, promql: str) -> Optional[float]:
        try:
            response = requests.get(
                f"{self.base_url}/api/v1/query",
                params={"query": promql},
                timeout=self.timeout_seconds,
            )
            response.raise_for_status()
            payload = response.json()
        except Exception as exc:  # noqa: BLE001
            logger.warning("Prometheus query failed: %s", exc)
            return None

        data = payload.get("data", {})
        results = data.get("result", [])
        if not results:
            return None

        try:
            return float(results[0]["value"][1])
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to parse Prometheus result: %s", exc)
            return None
