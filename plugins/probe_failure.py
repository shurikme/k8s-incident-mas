from __future__ import annotations

from typing import Dict, List, Optional

from common.models import ActionDecision, Hypothesis, TargetRef
from plugins.base import IncidentPlugin


class ProbeFailurePlugin(IncidentPlugin):
    name = "probe_failure"

    def diagnose(self, symptoms: List[Dict]) -> Optional[Hypothesis]:
        symptom_types = {symptom.get("type") for symptom in symptoms}

        has_probe_failure = "PROBE_FAILURE" in symptom_types
        has_restarts = "POD_RESTARTS" in symptom_types
        has_log_error = "LOG_ERROR" in symptom_types

        if not has_probe_failure:
            return None

        if has_probe_failure and has_restarts and has_log_error:
            confidence = 0.88
            rationale = (
                "Наблюдаются симптомы PROBE_FAILURE, POD_RESTARTS и LOG_ERROR, "
                "что указывает на деградацию readiness/liveness probe с влиянием "
                "на стабильность pod."
            )
        elif has_probe_failure and has_restarts:
            confidence = 0.82
            rationale = (
                "Наблюдаются PROBE_FAILURE и POD_RESTARTS, что указывает на "
                "повторяющееся нарушение readiness/liveness probe."
            )
        else:
            confidence = 0.75
            rationale = (
                "Наблюдается PROBE_FAILURE, что указывает на нарушение "
                "readiness/liveness probe."
            )

        supporting_symptoms = sorted(
            symptom_type
            for symptom_type in symptom_types
            if symptom_type in {"PROBE_FAILURE", "POD_RESTARTS", "LOG_ERROR"}
        )

        return Hypothesis(
            type="probe_failure",
            confidence=confidence,
            supporting_symptoms=supporting_symptoms,
            rationale=rationale,
        )

    def decide_action(
        self,
        target: TargetRef,
        hypothesis: Dict,
    ) -> Optional[ActionDecision]:
        return ActionDecision(
            action="restart_pod",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=True,
            rationale=(
                "Сбой readiness/liveness probe интерпретируется как operational "
                "degradation, для которой допустим controlled restart problem pod."
            ),
            parameters={
                "reason": "probe_failure",
                "restart_scope": "single_pod",
            },
        )
