from __future__ import annotations

from typing import List

from collectors.base import CollectorContext, SymptomCollector
from common.models import Symptom


class KubernetesEventCollector(SymptomCollector):
    name = "k8s_events"

    def collect(self, context: CollectorContext) -> List[Symptom]:
        symptoms: List[Symptom] = []

        for pod in context.pods:
            pod_name = pod.metadata.name
            field_selector = f"involvedObject.name={pod_name},involvedObject.kind=Pod"

            events = context.core_api.list_namespaced_event(
                namespace=context.target.namespace,
                field_selector=field_selector,
            ).items

            for event in events:
                reason = getattr(event, "reason", "") or ""
                message = getattr(event, "message", "") or ""
                lowered_message = message.lower()

                object_ref = f"pod/{context.target.namespace}/{pod_name}"

                if reason in {"BackOff", "Failed", "Unhealthy"}:
                    symptoms.append(
                        Symptom(
                            type="LOG_ERROR",
                            source="kubernetes_event",
                            object_ref=object_ref,
                            value=reason,
                            details=message,
                        )
                    )

                if reason in {"Failed", "BackOff"} and (
                    "errimagepull" in lowered_message
                    or "failed to pull image" in lowered_message
                    or "error response from daemon" in lowered_message
                ):
                    symptoms.append(
                        Symptom(
                            type="IMAGE_PULL_ERROR",
                            source="kubernetes_event",
                            object_ref=object_ref,
                            value=reason,
                            details=message,
                        )
                    )

                if reason in {"BackOff", "Failed"} and (
                    "imagepullbackoff" in lowered_message
                    or "back-off pulling image" in lowered_message
                ):
                    symptoms.append(
                        Symptom(
                            type="IMAGE_PULL_BACKOFF",
                            source="kubernetes_event",
                            object_ref=object_ref,
                            value=reason,
                            details=message,
                        )
                    )

                if reason == "Unhealthy" and (
                    "readiness probe failed" in lowered_message
                    or "liveness probe failed" in lowered_message
                    or "probe failed" in lowered_message
                ):
                    symptoms.append(
                        Symptom(
                            type="PROBE_FAILURE",
                            source="kubernetes_event",
                            object_ref=object_ref,
                            value=reason,
                            details=message,
                        )
                    )

        return symptoms
