from __future__ import annotations

from typing import Dict, List, Optional

from common.models import ActionDecision, Hypothesis, TargetRef
from plugins.base import IncidentPlugin


class TrafficOverloadPlugin(IncidentPlugin):
    name = "traffic_overload"

    def diagnose(self, symptoms: List[Dict]) -> Optional[Hypothesis]:
        symptom_types = [symptom.get("type") for symptom in symptoms]

        supporting: List[str] = []

        if "HIGH_LATENCY" in symptom_types:
            supporting.append("HIGH_LATENCY")

        if "HIGH_ERROR_RATE" in symptom_types:
            supporting.append("HIGH_ERROR_RATE")

        if not supporting:
            return None

        confidence = 0.80 if len(supporting) == 2 else 0.65

        return Hypothesis(
            type=self.name,
            confidence=confidence,
            supporting_symptoms=supporting,
            rationale=(
                "Комбинация метрик пользовательской деградации указывает "
                "на перегрузку сервиса или нагрузочную деградацию."
            ),
        )

    def decide_action(
        self,
        target: TargetRef,
        hypothesis: Dict,
    ) -> Optional[ActionDecision]:
        return ActionDecision(
            action="scale_deployment",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=True,
            rationale=(
                "Для сценария traffic_overload допустимым воздействием "
                "является масштабирование deployment."
            ),
            parameters={
                "scale_delta": 1,
                "hypothesis_type": hypothesis.get("type", self.name),
            },
        )
