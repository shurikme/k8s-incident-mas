"""
Универсальный Watch-клиент для Incident CRD.

Заменяет polling-цикл на event-driven reconciliation
через Kubernetes Watch API (HTTP long-polling / chunked transfer).

При обрыве соединения выполняется автоматический re-list + re-watch
с использованием resourceVersion для consistency.
"""

from __future__ import annotations

import logging
import time
from typing import Callable, Dict, Optional

from kubernetes import client, watch

logger = logging.getLogger("incident-watcher")

GROUP = "incident.system"
VERSION = "v1alpha1"
PLURAL = "incidents"


def watch_incidents(
    namespace: str,
    on_event: Callable[[str, Dict], None],
    resource_version: Optional[str] = None,
    timeout_seconds: int = 300,
) -> None:
    """
    Бесконечный цикл watch → reconcile.

    При timeout или разрыве — re-list для получения актуального
    resourceVersion, затем повторный watch.
    """
    api = client.CustomObjectsApi()
    w = watch.Watch()

    while True:
        try:
            if resource_version is None:
                result = api.list_namespaced_custom_object(
                    group=GROUP,
                    version=VERSION,
                    namespace=namespace,
                    plural=PLURAL,
                )
                resource_version = result["metadata"]["resourceVersion"]

                for item in result.get("items", []):
                    on_event("ADDED", item)

            stream = w.stream(
                api.list_namespaced_custom_object,
                group=GROUP,
                version=VERSION,
                namespace=namespace,
                plural=PLURAL,
                resource_version=resource_version,
                timeout_seconds=timeout_seconds,
            )

            for event in stream:
                event_type = event["type"]
                obj = event["object"]
                resource_version = obj["metadata"]["resourceVersion"]

                if event_type in ("ADDED", "MODIFIED"):
                    on_event(event_type, obj)
                elif event_type == "ERROR":
                    logger.warning("Watch error event: %s", obj)
                    resource_version = None
                    break

        except client.ApiException as exc:
            if exc.status == 410:  # Gone — resourceVersion too old
                logger.info("Watch 410 Gone, re-listing")
                resource_version = None
            else:
                logger.exception("Watch API error: %s", exc)
                resource_version = None
        except Exception as exc:  # noqa: BLE001
            logger.exception("Watch failed: %s", exc)
            resource_version = None

        time.sleep(1)  # Brief pause before reconnect
