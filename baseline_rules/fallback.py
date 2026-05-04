from __future__ import annotations

from typing import Dict, List, Optional

from baseline_rules.base import BaselineRule, BaselineRuleResult
from common.models import ActionDecision, TargetRef


class FallbackManualReviewRule(BaselineRule):
    rule_name = "fallback_manual_review"

    def match(
        self,
        *,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Optional[BaselineRuleResult]:
        action = ActionDecision(
            action="manual_review",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=False,
            rationale="Baseline fallback: unknown symptom combination -> manual_review",
            parameters={
                "baselineRule": self.rule_name,
            },
        )

        return BaselineRuleResult(
            hypothesis_type="unknown",
            hypothesis_confidence=0.30,
            hypothesis_rationale="Baseline fallback hypothesis for unrecognized symptom pattern.",
            selected_action=action,
            mode="semi-automatic",
        )
