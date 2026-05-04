from __future__ import annotations

import logging
import os
import time
from typing import Dict, List

from kubernetes import client, config

from collectors import get_collectors
from collectors.base import CollectorContext
from common.incident_client import IncidentClient, build_condition, update_conditions
from common.metrics import compute_observation_metrics, compute_timestamps_patch
from common.models import HistoryRecord, Symptom, TargetRef
from common.state_reset import reset_for_observation_cycle

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("observer-agent")


INCIDENT_NAMESPACE = os.getenv("INCIDENT_NAMESPACE", "incident-system")
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))
WATCH_MODE = os.getenv("WATCH_MODE", "true").lower() == "true"

ENABLE_PROMETHEUS_METRICS = os.getenv("ENABLE_PROMETHEUS_METRICS", "false").lower() == "true"
PROMETHEUS_BASE_URL = os.getenv("PROMETHEUS_BASE_URL", "").rstrip("/")
PROMETHEUS_TIMEOUT_SECONDS = int(os.getenv("PROMETHEUS_TIMEOUT_SECONDS", "5"))

LATENCY_THRESHOLD_SECONDS = float(os.getenv("LATENCY_THRESHOLD_SECONDS", "0.5"))
ERROR_RATE_THRESHOLD = float(os.getenv("ERROR_RATE_THRESHOLD", "0.05"))

LATENCY_QUERY_TEMPLATE = os.getenv(
    "PROMETHEUS_LATENCY_QUERY",
    'histogram_quantile(0.95, sum(rate(http_request_duration_seconds_bucket{namespace="{namespace}",app="{app}"}[2m])) by (le))',
)
ERROR_RATE_QUERY_TEMPLATE = os.getenv(
    "PROMETHEUS_ERROR_RATE_QUERY",
    'sum(rate(http_requests_total{namespace="{namespace}",app="{app}",status=~"5.."}[2m])) / sum(rate(http_requests_total{namespace="{namespace}",app="{app}"}[2m]))',
)

# Прямой scrape метрик приложения через его Service (без Prometheus).
# Нужен для сценария traffic_overload, где приложение экспонирует
# http_request_duration_seconds (summary) и http_error_rate (gauge).
ENABLE_APP_METRICS = os.getenv("ENABLE_APP_METRICS", "true").lower() == "true"
APP_METRICS_PORT = int(os.getenv("APP_METRICS_PORT", "8080"))
APP_METRICS_PATH = os.getenv("APP_METRICS_PATH", "/metrics")
APP_METRICS_TIMEOUT_SECONDS = int(os.getenv("APP_METRICS_TIMEOUT_SECONDS", "3"))
APP_METRICS_LATENCY_METRIC = os.getenv(
    "APP_METRICS_LATENCY_METRIC", "http_request_duration_seconds"
)
APP_METRICS_ERROR_RATE_METRIC = os.getenv(
    "APP_METRICS_ERROR_RATE_METRIC", "http_error_rate"
)


class ObserverAgent:
    def __init__(self, incident_namespace: str) -> None:
        self.incident_namespace = incident_namespace
        self.incidents = IncidentClient(namespace=incident_namespace)
        self.core_api = client.CoreV1Api()
        self.apps_api = client.AppsV1Api()
        self.collectors = get_collectors(
            enable_prometheus_metrics=ENABLE_PROMETHEUS_METRICS,
            prometheus_base_url=PROMETHEUS_BASE_URL,
            prometheus_timeout_seconds=PROMETHEUS_TIMEOUT_SECONDS,
            latency_threshold_seconds=LATENCY_THRESHOLD_SECONDS,
            error_rate_threshold=ERROR_RATE_THRESHOLD,
            latency_query_template=LATENCY_QUERY_TEMPLATE,
            error_rate_query_template=ERROR_RATE_QUERY_TEMPLATE,
            enable_app_metrics=ENABLE_APP_METRICS,
            app_metrics_port=APP_METRICS_PORT,
            app_metrics_path=APP_METRICS_PATH,
            app_metrics_timeout_seconds=APP_METRICS_TIMEOUT_SECONDS,
            app_metrics_latency_metric=APP_METRICS_LATENCY_METRIC,
            app_metrics_error_rate_metric=APP_METRICS_ERROR_RATE_METRIC,
        )

    def run_forever(self) -> None:
        logger.info("observer-agent started in namespace=%s", self.incident_namespace)
        if WATCH_MODE:
            from common.watcher import watch_incidents
            logger.info("using watch mode (event-driven)")
            watch_incidents(
                namespace=self.incident_namespace,
                on_event=lambda event_type, incident: self.reconcile_incident(incident),
            )
        else:
            logger.info("using polling mode (interval=%ds)", POLL_INTERVAL_SECONDS)
            while True:
                try:
                    self.reconcile_all()
                except Exception as exc:  # noqa: BLE001
                    logger.exception("reconcile loop failed: %s", exc)
                time.sleep(POLL_INTERVAL_SECONDS)

    def reconcile_all(self) -> None:
        for incident in self.incidents.list_incidents():
            self.reconcile_incident(incident)

    def reconcile_incident(self, incident: Dict) -> None:
        metadata = incident.get("metadata", {})
        spec = incident.get("spec", {})
        status = incident.get("status", {})

        name = metadata["name"]
        phase = status.get("phase", "New")

        if phase not in {"New", "ReobserveRequired"}:
            return

        target = TargetRef.from_spec(spec)
        logger.info("observing incident=%s target=%s/%s", name, target.kind, target.name)

        symptoms = self.collect_symptoms(target)

        history_record = HistoryRecord(
            stage="observation",
            message="Observation completed by observer-agent",
            data={
                "symptom_count": len(symptoms),
                "target": {
                    "namespace": target.namespace,
                    "kind": target.kind,
                    "name": target.name,
                },
            },
        )

        observation_metrics = compute_observation_metrics([symptom.to_dict() for symptom in symptoms])

        conditions = status.get("conditions", [])
        conditions = update_conditions(conditions, build_condition(
            condition_type="Observed",
            status="True",
            reason="SymptomsCollected",
            message=f"Collected {len(symptoms)} symptoms from target {target.name}",
        ))

        extra_status = {
            "lastObservedAt": history_record.recorded_at,
            "observer": "observer-agent",
            "observationMetrics": observation_metrics,
            "conditions": conditions,
        }
        extra_status.update(reset_for_observation_cycle())
        extra_status.update(compute_timestamps_patch(observed_at=history_record.recorded_at))

        self.incidents.patch_status(
            name,
            phase="Observed",
            symptoms=[symptom.to_dict() for symptom in symptoms],
            history_record=history_record,
            observed_generation=metadata.get("generation", 1),
            extra_status=extra_status,
        )

    def collect_symptoms(self, target: TargetRef) -> List[Symptom]:
        label_selector = target.label_selector or self.resolve_label_selector(target)
        pods = self.core_api.list_namespaced_pod(
            namespace=target.namespace,
            label_selector=label_selector,
        ).items

        context = CollectorContext(
            target=target,
            label_selector=label_selector,
            pods=pods,
            core_api=self.core_api,
            apps_api=self.apps_api,
        )

        symptoms: List[Symptom] = []
        for collector in self.collectors:
            try:
                collector_symptoms = collector.collect(context)
                symptoms.extend(collector_symptoms)
            except Exception as exc:  # noqa: BLE001
                logger.exception("collector %s failed: %s", collector.name, exc)

        return self._deduplicate_symptoms(symptoms)

    @staticmethod
    def _deduplicate_symptoms(symptoms: List[Symptom]) -> List[Symptom]:
        """
        Дедупликация симптомов по паре (type, object_ref).

        Несколько collectors могут породить одинаковый симптом для одного pod
        (например, IMAGE_PULL_ERROR из k8s_status и k8s_events).
        Оставляем первый найденный экземпляр каждой уникальной пары.
        """
        seen: set = set()
        unique: List[Symptom] = []
        for symptom in symptoms:
            key = (symptom.type, symptom.object_ref)
            if key not in seen:
                seen.add(key)
                unique.append(symptom)
        return unique

    def resolve_label_selector(self, target: TargetRef) -> str:
        if target.kind.lower() != "deployment":
            raise ValueError(f"unsupported target kind: {target.kind}")

        deployment = self.apps_api.read_namespaced_deployment(
            name=target.name,
            namespace=target.namespace,
        )
        labels = deployment.spec.selector.match_labels or {}
        if not labels:
            raise ValueError("deployment selector is empty")

        selector = ",".join(f"{key}={value}" for key, value in labels.items())
        logger.info("resolved labelSelector=%s for %s", selector, target.name)
        return selector


def load_kube_config() -> None:
    try:
        config.load_incluster_config()
        logger.info("loaded in-cluster config")
    except config.ConfigException:
        config.load_kube_config()
        logger.info("loaded local kubeconfig")


def main() -> None:
    load_kube_config()
    agent = ObserverAgent(incident_namespace=INCIDENT_NAMESPACE)
    agent.run_forever()


if __name__ == "__main__":
    main()
