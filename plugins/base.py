from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, Optional

from common.models import ActionDecision, Hypothesis, TargetRef


class IncidentPlugin(ABC):
    """
    Base contract for an incident plugin.

    Separation of concerns:
    - **Diagnosis** is performed centrally via ``common/bayesian.py``.
      The ``diagnose()`` method is kept for backward compatibility
      and can be used as a fallback.
    - **Action selection** is performed per-scenario via ``decide_action()``.
      This is the primary method invoked by the action-selection agent.
    """

    name: str = "base"

    def diagnose(self, symptoms: List[Dict]) -> Optional[Hypothesis]:
        """
        Heuristic diagnosis (legacy fallback).

        Diagnosis is performed centrally by the Bayesian engine in
        ``common/bayesian.py``. This method is preserved for backward
        compatibility and is not called by the main pipeline.
        """
        return None

    @abstractmethod
    def decide_action(
        self,
        target: TargetRef,
        hypothesis: Dict,
    ) -> Optional[ActionDecision]:
        raise NotImplementedError
