from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional



def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@dataclass
class Symptom:
    type: str
    source: str
    object_ref: str
    value: Any
    details: str = ""
    observed_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class Hypothesis:
    type: str
    confidence: float
    supporting_symptoms: List[str]
    rationale: str
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class ActionDecision:
    action: str
    target: str
    automatic: bool
    rationale: str
    parameters: Dict[str, Any] = field(default_factory=dict)
    created_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class HistoryRecord:
    stage: str
    message: str
    data: Dict[str, Any] = field(default_factory=dict)
    recorded_at: str = field(default_factory=utc_now_iso)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TargetRef:
    namespace: str
    kind: str
    name: str
    label_selector: Optional[str] = None

    @staticmethod
    def from_spec(spec: Dict[str, Any]) -> "TargetRef":
        target = spec.get("targetRef", {})
        return TargetRef(
            namespace=target.get("namespace", "default"),
            kind=target.get("kind", "Deployment"),
            name=target["name"],
            label_selector=target.get("labelSelector"),
        )
