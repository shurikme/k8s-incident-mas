from __future__ import annotations

from typing import Dict, List, Optional

from baseline_rules.base import BaselineRule, BaselineRuleResult
from common.models import ActionDecision, TargetRef


class StartupMisconfigurationRule(BaselineRule):
    rule_name = "startup_misconfiguration"

    def match(
        self,
        *,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Optional[BaselineRuleResult]:
        symptom_types = {symptom.get("type") for symptom in symptoms}

        if "CRASH_LOOP" not in symptom_types:
            return None

        action = ActionDecision(
            action="restart_pod",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=True,
            rationale="Baseline rule: CRASH_LOOP -> restart_pod",
            parameters={
                "restart_scope": "single_pod",
                "baselineRule": self.rule_name,
            },
        )

        return BaselineRuleResult(
            hypothesis_type="startup_misconfiguration",
            hypothesis_confidence=1.0,
            hypothesis_rationale="Direct baseline mapping from CRASH_LOOP to startup_misconfiguration.",
            selected_action=action,
            mode="automatic",
        )
