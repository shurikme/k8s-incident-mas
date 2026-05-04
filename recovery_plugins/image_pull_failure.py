from __future__ import annotations

from typing import Dict, List, Tuple

from kubernetes import client

from common.models import TargetRef
from recovery_plugins.base import RecoveryPlugin


class ImagePullFailureRecoveryPlugin(RecoveryPlugin):
    scenario_type = "image_pull_failure"

    def assess(
        self,
        *,
        target: TargetRef,
        status: Dict,
        pods: List[client.V1Pod],
    ) -> Tuple[Dict, str, int]:
        cycle_count = int(status.get("cycleCount", 0))
        next_cycle_count = cycle_count + 1

        total_pods = len(pods)
        ready_pods = sum(1 for pod in pods if self._is_pod_ready(pod))

        unhealthy_reasons = self._collect_pull_failure_reasons(pods)
        still_failing = any(
            reason in {"ErrImagePull", "ImagePullBackOff"} for reason in unhealthy_reasons
        )

        if total_pods == 0:
            recovery_result = {
                "status": "not_recovered",
                "details": (
                    "После обработки не обнаружены pod'ы workload, поэтому восстановление "
                    "не может быть подтверждено."
                ),
                "incident_closed": False,
                "operator_action_required": False,
                "automatic_execution_performed": False,
                "ready_pod_count": 0,
                "total_pod_count": 0,
                "unhealthy_reasons": ["NoPodsFound"],
            }

            if next_cycle_count >= 2:
                recovery_result["status"] = "manual_review_required"
                recovery_result["operator_action_required"] = True
                recovery_result["details"] = (
                    "После нескольких циклов pod'ы workload отсутствуют. "
                    "Требуется участие оператора."
                )
                return recovery_result, "ManualReviewRequired", next_cycle_count

            return recovery_result, "ReobserveRequired", next_cycle_count

        if still_failing:
            recovery_result = {
                "status": "not_recovered",
                "details": (
                    "Симптомы ошибки загрузки контейнерного образа сохраняются: "
                    "обнаружены состояния ErrImagePull и/или ImagePullBackOff."
                ),
                "incident_closed": False,
                "operator_action_required": False,
                "automatic_execution_performed": False,
                "ready_pod_count": ready_pods,
                "total_pod_count": total_pods,
                "unhealthy_reasons": unhealthy_reasons,
            }

            if next_cycle_count >= 2:
                recovery_result["status"] = "manual_review_required"
                recovery_result["operator_action_required"] = True
                recovery_result["details"] = (
                    "После нескольких циклов обработки сохраняются симптомы "
                    "ошибки загрузки контейнерного образа. Требуется участие оператора."
                )
                return recovery_result, "ManualReviewRequired", next_cycle_count

            return recovery_result, "ReobserveRequired", next_cycle_count

        if ready_pods > 0:
            recovery_result = {
                "status": "recovered",
                "details": (
                    "Симптомы ошибки загрузки контейнерного образа более не наблюдаются, "
                    "обнаружены Ready pod'ы workload."
                ),
                "incident_closed": True,
                "operator_action_required": False,
                "automatic_execution_performed": False,
                "ready_pod_count": ready_pods,
                "total_pod_count": total_pods,
                "unhealthy_reasons": unhealthy_reasons,
            }
            return recovery_result, "Resolved", cycle_count

        recovery_result = {
            "status": "not_recovered",
            "details": (
                "Явные симптомы image pull failure исчезли, однако Ready pod'ы "
                "по-прежнему отсутствуют. Требуется повторное наблюдение."
            ),
            "incident_closed": False,
            "operator_action_required": False,
            "automatic_execution_performed": False,
            "ready_pod_count": ready_pods,
            "total_pod_count": total_pods,
            "unhealthy_reasons": unhealthy_reasons,
        }

        if next_cycle_count >= 2:
            recovery_result["status"] = "manual_review_required"
            recovery_result["operator_action_required"] = True
            recovery_result["details"] = (
                "После нескольких циклов Ready pod'ы так и не появились. "
                "Требуется участие оператора."
            )
            return recovery_result, "ManualReviewRequired", next_cycle_count

        return recovery_result, "ReobserveRequired", next_cycle_count

    @staticmethod
    def _is_pod_ready(pod: client.V1Pod) -> bool:
        conditions = pod.status.conditions or []
        for condition in conditions:
            if condition.type == "Ready" and condition.status == "True":
                return True
        return False

    @staticmethod
    def _collect_pull_failure_reasons(pods: List[client.V1Pod]) -> List[str]:
        reasons: List[str] = []

        for pod in pods:
            statuses = pod.status.container_statuses or []
            for container_status in statuses:
                waiting = getattr(container_status.state, "waiting", None)
                if waiting and waiting.reason in {"ErrImagePull", "ImagePullBackOff"}:
                    reasons.append(waiting.reason)

        return sorted(set(reasons))
