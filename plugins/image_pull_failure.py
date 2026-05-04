from __future__ import annotations

from typing import Dict, List, Optional

from common.models import ActionDecision, Hypothesis, TargetRef
from plugins.base import IncidentPlugin


class ImagePullFailurePlugin(IncidentPlugin):
    name = "image_pull_failure"

    def diagnose(self, symptoms: List[Dict]) -> Optional[Hypothesis]:
        symptom_types = {symptom.get("type") for symptom in symptoms}

        has_pull_error = "IMAGE_PULL_ERROR" in symptom_types
        has_pull_backoff = "IMAGE_PULL_BACKOFF" in symptom_types

        if not has_pull_error and not has_pull_backoff:
            return None

        if has_pull_error and has_pull_backoff:
            confidence = 0.95
            rationale = (
                "Наблюдаются симптомы IMAGE_PULL_ERROR и IMAGE_PULL_BACKOFF, "
                "что указывает на невозможность загрузки контейнерного образа."
            )
        elif has_pull_backoff:
            confidence = 0.90
            rationale = (
                "Наблюдается IMAGE_PULL_BACKOFF, что указывает на повторяющиеся "
                "неудачные попытки загрузки контейнерного образа."
            )
        else:
            confidence = 0.82
            rationale = (
                "Наблюдается IMAGE_PULL_ERROR, что указывает на ошибку "
                "получения контейнерного образа."
            )

        supporting_symptoms = sorted(
            symptom_type
            for symptom_type in symptom_types
            if symptom_type in {"IMAGE_PULL_ERROR", "IMAGE_PULL_BACKOFF", "LOG_ERROR"}
        )

        return Hypothesis(
            type="image_pull_failure",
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
            action="manual_review",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=False,
            rationale=(
                "Ошибка загрузки контейнерного образа обычно требует проверки "
                "имени образа, тега, registry credentials или доступности registry. "
                "Автоматическое воздействие не выполняется."
            ),
            parameters={
                "reason": "image_pull_failure",
                "recommended_checks": [
                    "verify_image_name_and_tag",
                    "verify_registry_credentials",
                    "verify_registry_availability",
                ],
            },
        )
