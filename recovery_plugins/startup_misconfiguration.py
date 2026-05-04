from __future__ import annotations

from typing import Dict, List, Tuple

from kubernetes import client

from common.models import TargetRef
from recovery_plugins.default import DefaultRecoveryPlugin


class StartupMisconfigurationRecoveryPlugin(DefaultRecoveryPlugin):
    scenario_type = "startup_misconfiguration"

    def assess(
        self,
        *,
        target: TargetRef,
        status: Dict,
        pods: List[client.V1Pod],
    ) -> Tuple[Dict, str, int]:
        total_pods = len(pods)
        ready_pods = 0
        crash_loop_objects: List[str] = []
        pod_failed_objects: List[str] = []

        for pod in pods:
            pod_name = pod.metadata.name
            pod_ref = f"pod/{target.namespace}/{pod_name}"

            if self._is_pod_ready(pod):
                ready_pods += 1

            container_statuses = pod.status.container_statuses or []
            for container_status in container_statuses:
                waiting = getattr(container_status.state, "waiting", None)
                if waiting and waiting.reason == "CrashLoopBackOff":
                    crash_loop_objects.append(pod_ref)

            if pod.status.phase == "Failed":
                pod_failed_objects.append(pod_ref)

        if total_pods == 0:
            recovery_result = {
                "status": "manual_review_required",
                "details": "После исполнения отсутствуют pod'ы workload. Требуется анализ оператора.",
                "incident_closed": False,
                "operator_action_required": True,
                "automatic_execution_performed": True,
                "unhealthy_reasons": ["NoPodsFound"],
            }
            return recovery_result, "ManualReviewRequired", int(status.get("cycleCount", 0)) + 1

        if not crash_loop_objects and not pod_failed_objects and ready_pods > 0:
            recovery_result = {
                "status": "recovered",
                "details": (
                    "Признаки повторного сбоя запуска не наблюдаются, имеется Ready pod."
                ),
                "incident_closed": True,
                "operator_action_required": False,
                "automatic_execution_performed": True,
                "ready_pod_count": ready_pods,
                "total_pod_count": total_pods,
            }
            return recovery_result, "Resolved", int(status.get("cycleCount", 0))

        cycle_count = int(status.get("cycleCount", 0))
        next_cycle_count = cycle_count + 1

        recovery_result = {
            "status": "manual_review_required",
            "details": (
                "Даже после воздействия сохраняются признаки ошибки запуска. "
                "Требуется анализ конфигурации и логов оператором."
            ),
            "incident_closed": False,
            "operator_action_required": True,
            "automatic_execution_performed": True,
            "ready_pod_count": ready_pods,
            "total_pod_count": total_pods,
            "unhealthy_reasons": ["CrashLoopBackOff" if crash_loop_objects else "PodFailed"],
            "affected_objects": sorted(set(crash_loop_objects + pod_failed_objects)),
        }
        return recovery_result, "ManualReviewRequired", next_cycle_count
