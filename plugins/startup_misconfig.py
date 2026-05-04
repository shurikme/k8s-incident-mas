from __future__ import annotations

from typing import Dict, List, Optional

from common.models import ActionDecision, Hypothesis, TargetRef
from plugins.base import IncidentPlugin


class StartupMisconfigPlugin(IncidentPlugin):
    name = "startup_misconfiguration"

    def diagnose(self, symptoms: List[Dict]) -> Optional[Hypothesis]:
        symptom_types = [symptom.get("type") for symptom in symptoms]

        supporting: List[str] = []

        if "CRASH_LOOP" in symptom_types:
            supporting.append("CRASH_LOOP")

        if "LOG_ERROR" in symptom_types:
            supporting.append("LOG_ERROR")

        if "POD_RESTARTS" in symptom_types:
            supporting.append("POD_RESTARTS")

        if not supporting:
            return None

        confidence = self._estimate_confidence(supporting)

        return Hypothesis(
            type=self.name,
            confidence=confidence,
            supporting_symptoms=supporting,
            rationale=(
                "Набор симптомов указывает на отказ запуска контейнера "
                "или некорректную конфигурацию приложения."
            ),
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
                "Для сценария ошибки запуска технически возможным воздействием "
                "является controlled pod restart."
            ),
            parameters={
                "restart_scope": "single_pod",
                "hypothesis_type": hypothesis.get("type", self.name),
                "recommended_next_step_if_blocked": "inspect_logs_and_configuration",
            },
        )

    @staticmethod
    def _estimate_confidence(supporting: List[str]) -> float:
        score = 0.0

        if "CRASH_LOOP" in supporting:
            score += 0.45
        if "LOG_ERROR" in supporting:
            score += 0.25
        if "POD_RESTARTS" in supporting:
            score += 0.15

        return min(max(score, 0.55), 0.90)
