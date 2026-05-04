from __future__ import annotations

from typing import List

from collectors.base import CollectorContext, SymptomCollector
from common.models import Symptom


class KubernetesStatusCollector(SymptomCollector):
    name = "k8s_status"

    def collect(self, context: CollectorContext) -> List[Symptom]:
        symptoms: List[Symptom] = []

        for pod in context.pods:
            pod_name = pod.metadata.name
            object_ref = f"pod/{context.target.namespace}/{pod_name}"
            statuses = pod.status.container_statuses or []

            for container_status in statuses:
                waiting = getattr(container_status.state, "waiting", None)
                terminated = getattr(container_status.state, "terminated", None)

                if waiting and waiting.reason == "CrashLoopBackOff":
                    symptoms.append(
                        Symptom(
                            type="CRASH_LOOP",
                            source="kubernetes_status",
                            object_ref=object_ref,
                            value=waiting.reason,
                            details=waiting.message or "",
                        )
                    )

                if waiting and waiting.reason == "ErrImagePull":
                    symptoms.append(
                        Symptom(
                            type="IMAGE_PULL_ERROR",
                            source="kubernetes_status",
                            object_ref=object_ref,
                            value=waiting.reason,
                            details=waiting.message or "",
                        )
                    )

                if waiting and waiting.reason == "ImagePullBackOff":
                    symptoms.append(
                        Symptom(
                            type="IMAGE_PULL_BACKOFF",
                            source="kubernetes_status",
                            object_ref=object_ref,
                            value=waiting.reason,
                            details=waiting.message or "",
                        )
                    )

                if terminated and terminated.reason == "OOMKilled":
                    symptoms.append(
                        Symptom(
                            type="OOM_KILLED",
                            source="kubernetes_status",
                            object_ref=object_ref,
                            value=terminated.reason,
                            details="Container terminated with OOMKilled",
                        )
                    )

                # После перезапуска OOMKilled уходит в last_state.terminated,
                # а state.terminated уже None — необходимо проверять оба.
                last_state = getattr(container_status, "last_state", None)
                last_terminated = getattr(last_state, "terminated", None) if last_state else None
                if (
                    last_terminated
                    and last_terminated.reason == "OOMKilled"
                    and not (terminated and terminated.reason == "OOMKilled")
                ):
                    symptoms.append(
                        Symptom(
                            type="OOM_KILLED",
                            source="kubernetes_status",
                            object_ref=object_ref,
                            value=last_terminated.reason,
                            details="Container previously terminated with OOMKilled (last_state)",
                        )
                    )

                restart_count = getattr(container_status, "restart_count", 0)
                if restart_count > 0:
                    symptoms.append(
                        Symptom(
                            type="POD_RESTARTS",
                            source="kubernetes_status",
                            object_ref=object_ref,
                            value=restart_count,
                            details="Restart count greater than zero",
                        )
                    )

        return symptoms
