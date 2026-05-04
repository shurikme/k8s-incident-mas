from __future__ import annotations

from typing import Dict, List, Optional

from common.models import ActionDecision, Hypothesis, TargetRef
from plugins.base import IncidentPlugin


class MemoryPressurePlugin(IncidentPlugin):
    name = "memory_pressure"

    def diagnose(self, symptoms: List[Dict]) -> Optional[Hypothesis]:
        symptom_types = [symptom.get("type") for symptom in symptoms]

        supporting: List[str] = []

        if "OOM_KILLED" in symptom_types:
            supporting.append("OOM_KILLED")

        if "POD_RESTARTS" in symptom_types:
            supporting.append("POD_RESTARTS")

        if not supporting or "OOM_KILLED" not in supporting:
            return None

        confidence = 0.85 if "POD_RESTARTS" in supporting else 0.75

        return Hypothesis(
            type=self.name,
            confidence=confidence,
            supporting_symptoms=supporting,
            rationale=(
                "Наличие OOMKilled указывает на дефицит памяти "
                "или некорректные resource limits."
            ),
        )

    def decide_action(
        self,
        target: TargetRef,
        hypothesis: Dict,
    ) -> Optional[ActionDecision]:
        return ActionDecision(
            action="patch_deployment",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=True,
            rationale=(
                "For memory_pressure the remediation is to raise the "
                "container's memory limit so the root cause (too-tight "
                "resource envelope) is removed and the next pod start "
                "no longer hits the OOM killer."
            ),
            parameters={
                "memory_limit": "256Mi",
                "memory_request": "128Mi",
                "hypothesis_type": hypothesis.get("type", self.name),
            },
        )
