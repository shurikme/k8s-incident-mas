from __future__ import annotations

from typing import Dict, List, Tuple

from kubernetes import client

from common.models import TargetRef
from recovery_plugins.base import RecoveryPlugin


class DefaultRecoveryPlugin(RecoveryPlugin):
    scenario_type = "default"

    def __init__(
        self,
        max_cycles: int = 3,
        backoff_base: int = 30,
        backoff_multiplier: float = 2.0,
        backoff_max: int = 300,
    ) -> None:
        self.max_cycles = max_cycles
        self.backoff_base = backoff_base
        self.backoff_multiplier = backoff_multiplier
        self.backoff_max = backoff_max

    def compute_backoff_seconds(self, cycle_count: int) -> int:
        """Экспоненциальный backoff: base * multiplier^cycle."""
        delay = self.backoff_base * (self.backoff_multiplier ** cycle_count)
        return min(int(delay), self.backoff_max)

    def assess(
        self,
        *,
        target: TargetRef,
        status: Dict,
        pods: List[client.V1Pod],
    ) -> Tuple[Dict, str, int]:
        total_pods = len(pods)
        ready_pods = 0
        unhealthy_reasons: List[str] = []
        unhealthy_objects: List[str] = []

        for pod in pods:
            pod_name = pod.metadata.name
            pod_ref = f"pod/{target.namespace}/{pod_name}"

            if self._is_pod_ready(pod):
                ready_pods += 1

            container_statuses = pod.status.container_statuses or []
            for container_status in container_statuses:
                waiting = getattr(container_status.state, "waiting", None)
                terminated = getattr(container_status.state, "terminated", None)

                if waiting and waiting.reason == "CrashLoopBackOff":
                    unhealthy_reasons.append("CrashLoopBackOff")
                    unhealthy_objects.append(pod_ref)

                if terminated and terminated.reason == "OOMKilled":
                    unhealthy_reasons.append("OOMKilled")
                    unhealthy_objects.append(pod_ref)

            if pod.status.phase == "Failed":
                unhealthy_reasons.append("PodFailed")
                unhealthy_objects.append(pod_ref)

        if total_pods == 0:
            unhealthy_reasons.append("NoPodsFound")

        if ready_pods == 0:
            unhealthy_reasons.append("NoReadyPods")

        unique_reasons = sorted(set(unhealthy_reasons))
        unique_objects = sorted(set(unhealthy_objects))

        if not unique_reasons and ready_pods > 0:
            recovery_result = {
                "status": "recovered",
                "details": (
                    "После выполнения воздействия не обнаружены блокирующие "
                    "признаки нештатного состояния, и имеется хотя бы один Ready pod."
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

        if next_cycle_count >= self.max_cycles:
            recovery_result = {
                "status": "manual_review_required",
                "details": (
                    f"После {next_cycle_count} циклов автоматического воздействия "
                    "сохраняются признаки нештатного состояния. "
                    "Исчерпан лимит повторных попыток. Требуется участие оператора."
                ),
                "incident_closed": False,
                "operator_action_required": True,
                "automatic_execution_performed": True,
                "unhealthy_reasons": unique_reasons,
                "affected_objects": unique_objects,
                "ready_pod_count": ready_pods,
                "total_pod_count": total_pods,
                "max_cycles_reached": True,
            }
            return recovery_result, "ManualReviewRequired", next_cycle_count

        backoff_seconds = self.compute_backoff_seconds(next_cycle_count)
        recovery_result = {
            "status": "not_recovered",
            "details": (
                f"После автоматического воздействия признаки инцидента "
                f"сохраняются. Повторный цикл анализа через {backoff_seconds}с "
                f"(цикл {next_cycle_count}/{self.max_cycles})."
            ),
            "incident_closed": False,
            "operator_action_required": False,
            "automatic_execution_performed": True,
            "unhealthy_reasons": unique_reasons,
            "affected_objects": unique_objects,
            "ready_pod_count": ready_pods,
            "total_pod_count": total_pods,
            "nextCycleCount": next_cycle_count,
            "backoffSeconds": backoff_seconds,
        }
        return recovery_result, "ReobserveRequired", next_cycle_count

    @staticmethod
    def _is_pod_ready(pod: client.V1Pod) -> bool:
        conditions = pod.status.conditions or []
        for condition in conditions:
            if condition.type == "Ready" and condition.status == "True":
                return True
        return False
