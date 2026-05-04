from __future__ import annotations

import time
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from kubernetes import client
from kubernetes.client import ApiException

from common.models import HistoryRecord

GROUP = "incident.system"
VERSION = "v1alpha1"
PLURAL = "incidents"


def build_condition(
    condition_type: str,
    status: str,
    reason: str,
    message: str,
) -> Dict[str, Any]:
    """Создаёт Kubernetes-стандартный condition."""
    return {
        "type": condition_type,
        "status": status,
        "lastTransitionTime": datetime.now(timezone.utc).isoformat(),
        "reason": reason,
        "message": message,
    }


def update_conditions(
    existing: List[Dict[str, Any]],
    new_condition: Dict[str, Any],
) -> List[Dict[str, Any]]:
    """Обновляет или добавляет condition по типу."""
    result = [c for c in existing if c.get("type") != new_condition["type"]]
    result.append(new_condition)
    return result


class IncidentClient:
    def __init__(self, namespace: str, max_retries: int = 5, retry_delay_seconds: float = 0.3) -> None:
        self.namespace = namespace
        self.api = client.CustomObjectsApi()
        self.max_retries = max_retries
        self.retry_delay_seconds = retry_delay_seconds

    def list_incidents(self) -> List[Dict[str, Any]]:
        result = self.api.list_namespaced_custom_object(
            group=GROUP,
            version=VERSION,
            namespace=self.namespace,
            plural=PLURAL,
        )
        return result.get("items", [])

    def get_incident(self, name: str) -> Dict[str, Any]:
        return self.api.get_namespaced_custom_object(
            group=GROUP,
            version=VERSION,
            namespace=self.namespace,
            plural=PLURAL,
            name=name,
        )

    def patch_status(
        self,
        name: str,
        *,
        phase: Optional[str] = None,
        symptoms: Optional[List[Dict[str, Any]]] = None,
        history_record: Optional[HistoryRecord] = None,
        observed_generation: Optional[int] = None,
        extra_status: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        last_error: Optional[Exception] = None

        for _ in range(self.max_retries):
            try:
                current = self.get_incident(name)
                current_status = current.get("status", {})
                history = current_status.get("history", [])

                if history_record is not None:
                    history = history + [history_record.to_dict()]

                status: Dict[str, Any] = {
                    "history": history,
                }

                if phase is not None:
                    status["phase"] = phase

                if symptoms is not None:
                    status["symptoms"] = symptoms

                if observed_generation is not None:
                    status["observedGeneration"] = observed_generation

                if extra_status:
                    status.update(extra_status)

                body = {"status": status}

                return self.api.patch_namespaced_custom_object_status(
                    group=GROUP,
                    version=VERSION,
                    namespace=self.namespace,
                    plural=PLURAL,
                    name=name,
                    body=body,
                )
            except ApiException as exc:
                last_error = exc
                if exc.status in {409, 422}:
                    time.sleep(self.retry_delay_seconds)
                    continue
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc
                time.sleep(self.retry_delay_seconds)
                continue

        if last_error is not None:
            raise last_error

        raise RuntimeError("patch_status failed without explicit error")
