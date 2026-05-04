from __future__ import annotations

from typing import List

from kubernetes.client import ApiException

from collectors.base import CollectorContext, SymptomCollector
from common.models import Symptom


class PodLogCollector(SymptomCollector):
    name = "pod_logs"

    def collect(self, context: CollectorContext) -> List[Symptom]:
        symptoms: List[Symptom] = []

        for pod in context.pods:
            pod_name = pod.metadata.name

            try:
                logs = context.core_api.read_namespaced_pod_log(
                    name=pod_name,
                    namespace=context.target.namespace,
                    tail_lines=100,
                )
            except ApiException as exc:
                if exc.status in {400, 404}:
                    continue
                raise

            if not logs:
                continue

            lowered = logs.lower()
            if any(token in lowered for token in ["error", "exception", "failed", "fatal"]):
                symptoms.append(
                    Symptom(
                        type="LOG_ERROR",
                        source="pod_logs",
                        object_ref=f"pod/{context.target.namespace}/{pod_name}",
                        value="log_error_detected",
                        details=logs[-1000:],
                    )
                )

        return symptoms
