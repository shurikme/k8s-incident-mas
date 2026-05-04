from __future__ import annotations

from typing import Dict, List, Tuple

from kubernetes import client

from common.models import TargetRef
from recovery_plugins.base import RecoveryPlugin


class ProbeFailureRecoveryPlugin(RecoveryPlugin):
    scenario_type = "probe_failure"

    # "Узкие" сигналы, по которым recovery-плагин считает, что
    # probe-failure сохраняется после restart_pod. Сам по себе
    # Ready=False на свежем pod'е этим признаком не является —
    # такой pod просто ещё проходит initialDelay / первые probe
    # checks.
    _HARD_FAILURE_REASONS = frozenset({
        "CrashLoopBackOff",
        "Error",
        "ProbeFailure",
    })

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
        unhealthy_reasons = self._collect_unhealthy_reasons(pods)

        probe_failure_still_present = any(
            reason in self._HARD_FAILURE_REASONS for reason in unhealthy_reasons
        )

        if total_pods == 0:
            recovery_result = {
                "status": "not_recovered",
                "details": (
                    "После выполнения restart_pod pod'ы workload не обнаружены, "
                    "поэтому восстановление не может быть подтверждено."
                ),
                "incident_closed": False,
                "operator_action_required": False,
                "automatic_execution_performed": True,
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

        if ready_pods == total_pods and not probe_failure_still_present:
            recovery_result = {
                "status": "recovered",
                "details": (
                    "После controlled restart все pod'ы Ready и отсутствуют "
                    "признаки повторяющегося probe failure."
                ),
                "incident_closed": True,
                "operator_action_required": False,
                "automatic_execution_performed": True,
                "ready_pod_count": ready_pods,
                "total_pod_count": total_pods,
                "unhealthy_reasons": unhealthy_reasons,
            }
            return recovery_result, "Resolved", cycle_count

        recovery_result = {
            "status": "not_recovered",
            "details": (
                "После controlled restart часть pod'ов не Ready либо видны "
                "устойчивые сигналы отказа контейнера."
            ),
            "incident_closed": False,
            "operator_action_required": False,
            "automatic_execution_performed": True,
            "ready_pod_count": ready_pods,
            "total_pod_count": total_pods,
            "unhealthy_reasons": unhealthy_reasons,
        }

        if next_cycle_count >= 2:
            recovery_result["status"] = "manual_review_required"
            recovery_result["operator_action_required"] = True
            recovery_result["details"] = (
                "После нескольких циклов обработки признаки probe failure "
                "сохраняются. Требуется участие оператора."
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
    def _collect_unhealthy_reasons(pods: List[client.V1Pod]) -> List[str]:
        """
        Собираем только узкие сигналы отказа контейнера — reasons из
        waiting.state (CrashLoopBackOff/Error) и terminated.reason.
        Ready=False на свежем pod'е здесь намеренно не учитывается:
        это состояние нормального старта, а не продолжающегося отказа.
        """
        reasons: List[str] = []

        for pod in pods:
            statuses = pod.status.container_statuses or []

            for container_status in statuses:
                state = container_status.state
                waiting = getattr(state, "waiting", None)
                terminated = getattr(state, "terminated", None)

                if waiting and waiting.reason:
                    if waiting.reason in {"CrashLoopBackOff", "Error"}:
                        reasons.append(waiting.reason)

                if terminated and terminated.reason:
                    reasons.append(terminated.reason)

        return sorted(set(reasons))
