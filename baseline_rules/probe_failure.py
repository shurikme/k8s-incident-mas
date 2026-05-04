from __future__ import annotations

from typing import Dict, List, Optional

from baseline_rules.base import BaselineRule, BaselineRuleResult
from common.models import ActionDecision, TargetRef


class ProbeFailureRule(BaselineRule):
    rule_name = "probe_failure"

    def match(
        self,
        *,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Optional[BaselineRuleResult]:
        symptom_types = {symptom.get("type") for symptom in symptoms}

        has_probe_failure = "PROBE_FAILURE" in symptom_types
        has_restarts = "POD_RESTARTS" in symptom_types

        if not has_probe_failure:
            return None

        action = ActionDecision(
            action="restart_pod",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=True,
            rationale="Baseline rule: PROBE_FAILURE -> restart_pod",
            parameters={
                "restart_scope": "single_pod",
                "baselineRule": self.rule_name,
            },
        )

        rationale = (
            "Direct baseline mapping from PROBE_FAILURE to probe_failure."
            if not has_restarts
            else "Direct baseline mapping from PROBE_FAILURE and POD_RESTARTS to probe_failure."
        )

        return BaselineRuleResult(
            hypothesis_type="probe_failure",
            hypothesis_confidence=1.0,
            hypothesis_rationale=rationale,
            selected_action=action,
            mode="automatic",
        )
