from __future__ import annotations

from typing import Dict, List, Tuple

from kubernetes import client

from common.models import TargetRef
from recovery_plugins.default import DefaultRecoveryPlugin


class MemoryPressureRecoveryPlugin(DefaultRecoveryPlugin):
    scenario_type = "memory_pressure"

    def assess(
        self,
        *,
        target: TargetRef,
        status: Dict,
        pods: List[client.V1Pod],
    ) -> Tuple[Dict, str, int]:
        total_pods = len(pods)
        ready_pods = 0
        oom_objects: List[str] = []

        for pod in pods:
            pod_name = pod.metadata.name
            pod_ref = f"pod/{target.namespace}/{pod_name}"

            if self._is_pod_ready(pod):
                ready_pods += 1

            container_statuses = pod.status.container_statuses or []
            for container_status in container_statuses:
                terminated = getattr(container_status.state, "terminated", None)
                if terminated and terminated.reason == "OOMKilled":
                    oom_objects.append(pod_ref)

        if total_pods == 0:
            return super().assess(target=target, status=status, pods=pods)

        if not oom_objects and ready_pods > 0:
            recovery_result = {
                "status": "recovered",
                "details": (
                    "После масштабирования признаки OOMKilled не наблюдаются, "
                    "и имеется хотя бы один Ready pod."
                ),
                "incident_closed": True,
                "operator_action_required": False,
                "automatic_execution_performed": True,
                "ready_pod_count": ready_pods,
                "total_pod_count": total_pods,
            }
            return recovery_result, "Resolved", int(status.get("cycleCount", 0))

        return super().assess(target=target, status=status, pods=pods)
