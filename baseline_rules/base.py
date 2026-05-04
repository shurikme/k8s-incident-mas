from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Dict, List, Optional

from common.models import ActionDecision, TargetRef


@dataclass
class BaselineRuleResult:
    hypothesis_type: str
    hypothesis_confidence: float
    hypothesis_rationale: str
    selected_action: ActionDecision
    mode: str


class BaselineRule(ABC):
    rule_name: str = "base"

    @abstractmethod
    def match(
        self,
        *,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Optional[BaselineRuleResult]:
        raise NotImplementedError
