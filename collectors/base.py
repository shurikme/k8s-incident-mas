from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import List

from kubernetes import client

from common.models import Symptom, TargetRef


@dataclass
class CollectorContext:
    target: TargetRef
    label_selector: str
    pods: List[client.V1Pod]
    core_api: client.CoreV1Api
    apps_api: client.AppsV1Api


class SymptomCollector(ABC):
    name: str = "base"

    @abstractmethod
    def collect(self, context: CollectorContext) -> List[Symptom]:
        raise NotImplementedError
