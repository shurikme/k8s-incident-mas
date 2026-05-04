from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Dict, List, Tuple

from kubernetes import client

from common.models import TargetRef


class RecoveryPlugin(ABC):
    scenario_type: str = "default"

    @abstractmethod
    def assess(
        self,
        *,
        target: TargetRef,
        status: Dict,
        pods: List[client.V1Pod],
    ) -> Tuple[Dict, str, int]:
        raise NotImplementedError
