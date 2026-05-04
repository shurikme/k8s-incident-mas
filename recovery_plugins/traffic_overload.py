from __future__ import annotations

from typing import Dict, List, Tuple

from kubernetes import client

from common.models import TargetRef
from recovery_plugins.default import DefaultRecoveryPlugin


class TrafficOverloadRecoveryPlugin(DefaultRecoveryPlugin):
    scenario_type = "traffic_overload"

    def assess(
        self,
        *,
        target: TargetRef,
        status: Dict,
        pods: List[client.V1Pod],
    ) -> Tuple[Dict, str, int]:
        total_pods = len(pods)
        ready_pods = 0
        crash_signals = False

        for pod in pods:
            if self._is_pod_ready(pod):
                ready_pods += 1

            container_statuses = pod.status.container_statuses or []
            for container_status in container_statuses:
                waiting = getattr(container_status.state, "waiting", None)
                terminated = getattr(container_status.state, "terminated", None)

                if waiting and waiting.reason == "CrashLoopBackOff":
                    crash_signals = True
                if terminated and terminated.reason == "OOMKilled":
                    crash_signals = True

        if total_pods > 0 and ready_pods > 0 and not crash_signals:
            recovery_result = {
                "status": "recovered",
                "details": (
                    "После воздействия отсутствуют явные platform-level признаки деградации; "
                    "сценарий traffic_overload подтверждён по упрощённой логике recovery."
                ),
                "incident_closed": True,
                "operator_action_required": False,
                "automatic_execution_performed": True,
                "ready_pod_count": ready_pods,
                "total_pod_count": total_pods,
                "recoveryMode": "traffic_fallback",
            }
            return recovery_result, "Resolved", int(status.get("cycleCount", 0))

        return super().assess(target=target, status=status, pods=pods)
