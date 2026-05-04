from __future__ import annotations

from typing import Dict, List, Optional

from baseline_rules.base import BaselineRule, BaselineRuleResult
from common.models import ActionDecision, TargetRef


class MemoryPressureRule(BaselineRule):
    rule_name = "memory_pressure"

    def match(
        self,
        *,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Optional[BaselineRuleResult]:
        symptom_types = {symptom.get("type") for symptom in symptoms}

        if "OOM_KILLED" not in symptom_types:
            return None

        action = ActionDecision(
            action="scale_deployment",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=True,
            rationale="Baseline rule: OOM_KILLED -> scale_deployment",
            parameters={
                "scale_delta": 1,
                "baselineRule": self.rule_name,
            },
        )

        return BaselineRuleResult(
            hypothesis_type="memory_pressure",
            hypothesis_confidence=1.0,
            hypothesis_rationale="Direct baseline mapping from OOM_KILLED to memory_pressure.",
            selected_action=action,
            mode="automatic",
        )
