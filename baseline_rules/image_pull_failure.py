from __future__ import annotations

from typing import Dict, List, Optional

from baseline_rules.base import BaselineRule, BaselineRuleResult
from common.models import ActionDecision, TargetRef


class ImagePullFailureRule(BaselineRule):
    rule_name = "image_pull_failure"

    def match(
        self,
        *,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Optional[BaselineRuleResult]:
        symptom_types = {symptom.get("type") for symptom in symptoms}

        has_pull_error = "IMAGE_PULL_ERROR" in symptom_types
        has_pull_backoff = "IMAGE_PULL_BACKOFF" in symptom_types

        if not has_pull_error and not has_pull_backoff:
            return None

        action = ActionDecision(
            action="manual_review",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=False,
            rationale=(
                "Baseline rule: IMAGE_PULL_ERROR/IMAGE_PULL_BACKOFF -> manual_review"
            ),
            parameters={
                "baselineRule": self.rule_name,
                "reason": "image_pull_failure",
            },
        )

        return BaselineRuleResult(
            hypothesis_type="image_pull_failure",
            hypothesis_confidence=1.0,
            hypothesis_rationale=(
                "Direct baseline mapping from image pull failure symptoms "
                "to image_pull_failure."
            ),
            selected_action=action,
            mode="semi-automatic",
        )
