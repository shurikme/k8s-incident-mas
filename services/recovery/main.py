from __future__ import annotations

import logging
import os
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Tuple

from kubernetes import client, config

from common.incident_client import IncidentClient, build_condition, update_conditions
from common.metrics import compute_timestamps_patch
from common.models import HistoryRecord, TargetRef
from recovery_plugins import get_recovery_plugins

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("recovery-agent")


INCIDENT_NAMESPACE = os.getenv("INCIDENT_NAMESPACE", "incident-system")
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))
MAX_RECOVERY_CYCLES = int(os.getenv("MAX_RECOVERY_CYCLES", "3"))
RECOVERY_BACKOFF_BASE_SECONDS = int(os.getenv("RECOVERY_BACKOFF_BASE_SECONDS", "30"))
RECOVERY_BACKOFF_MULTIPLIER = float(os.getenv("RECOVERY_BACKOFF_MULTIPLIER", "2.0"))
RECOVERY_BACKOFF_MAX_SECONDS = int(os.getenv("RECOVERY_BACKOFF_MAX_SECONDS", "300"))
WATCH_MODE = os.getenv("WATCH_MODE", "true").lower() == "true"


def parse_iso(ts: str) -> datetime:
    normalized = ts.replace("Z", "+00:00")
    return datetime.fromisoformat(normalized)


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class RecoveryAgent:
    def __init__(self, incident_namespace: str) -> None:
        self.incident_namespace = incident_namespace
        self.incidents = IncidentClient(namespace=incident_namespace)
        self.core_api = client.CoreV1Api()
        self.apps_api = client.AppsV1Api()
        self.recovery_plugins = get_recovery_plugins()

    def run_forever(self) -> None:
        logger.info("recovery-agent started in namespace=%s", self.incident_namespace)
        if WATCH_MODE:
            # Hybrid mode: event-driven watch for fresh incidents + a
            # background polling loop for incidents that are "postponed"
            # by ``recoveryNotBefore``. Without the polling loop, a
            # deferred recheck never fires because no CR event would
            # wake the watcher.
            logger.info("using watch mode (event-driven) + background poll")
            poll_thread = threading.Thread(
                target=self._poll_loop,
                name="recovery-poll-loop",
                daemon=True,
            )
            poll_thread.start()
            from common.watcher import watch_incidents
            watch_incidents(
                namespace=self.incident_namespace,
                on_event=lambda event_type, incident: self.reconcile_incident(incident),
            )
        else:
            while True:
                try:
                    self.reconcile_all()
                except Exception as exc:  # noqa: BLE001
                    logger.exception("reconcile loop failed: %s", exc)
                time.sleep(POLL_INTERVAL_SECONDS)

    def _poll_loop(self) -> None:
        """Background tick so deferred recovery checks eventually run."""
        while True:
            try:
                self.reconcile_all()
            except Exception as exc:  # noqa: BLE001
                logger.exception("recovery poll loop failed: %s", exc)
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

        if phase == "ExecutionFailed":
            self.handle_execution_failed(name, metadata, status)
            return

        if phase != "Executed":
            return

        recovery_not_before = status.get("recoveryNotBefore")
        if recovery_not_before:
            due_at = parse_iso(recovery_not_before)
            if utc_now() < due_at:
                logger.info(
                    "incident=%s recovery check postponed until %s",
                    name,
                    recovery_not_before,
                )
                return

        target = TargetRef.from_spec(spec)
        logger.info(
            "assessing recovery for incident=%s target=%s/%s",
            name,
            target.kind,
            target.name,
        )

        pods = self.get_target_pods(target)
        scenario_type = self.resolve_recovery_scenario(status, spec)
        plugin = self.recovery_plugins.get(
            scenario_type,
            self.recovery_plugins["default"],
        )

        recovery_result, next_phase, next_cycle_count = plugin.assess(
            target=target,
            status=status,
            pods=pods,
        )

        history_record = HistoryRecord(
            stage="recovery",
            message="Recovery assessment completed by recovery-agent",
            data={
                "recoveryResult": recovery_result,
                "nextPhase": next_phase,
                "recoveryScenario": scenario_type,
            },
        )

        conditions = status.get("conditions", [])
        if next_phase == "Resolved":
            conditions = update_conditions(conditions, build_condition(
                condition_type="Recovered",
                status="True",
                reason="RecoveryConfirmed",
                message=f"Incident resolved after scenario: {scenario_type}",
            ))
        else:
            conditions = update_conditions(conditions, build_condition(
                condition_type="Recovered",
                status="False",
                reason="RecoveryPending",
                message=f"Recovery assessment: {recovery_result.get('status', 'unknown')}",
            ))

        extra_status = {
            "recoveryResult": recovery_result,
            "lastRecoveryCheckAt": history_record.recorded_at,
            "recoveryAgent": "recovery-agent",
            "cycleCount": next_cycle_count,
            "recoveryScenario": scenario_type,
            "conditions": conditions,
        }
        if next_phase == "Resolved":
            extra_status.update(compute_timestamps_patch(resolved_at=history_record.recorded_at))

        if next_phase == "ReobserveRequired":
            backoff_seconds = recovery_result.get("backoffSeconds", RECOVERY_BACKOFF_BASE_SECONDS)
            not_before = utc_now() + timedelta(seconds=backoff_seconds)
            extra_status["recoveryNotBefore"] = not_before.isoformat()

        self.incidents.patch_status(
            name,
            phase=next_phase,
            history_record=history_record,
            observed_generation=metadata.get("generation", 1),
            extra_status=extra_status,
        )

    def handle_execution_failed(self, name: str, metadata: Dict, status: Dict) -> None:
        execution_result = status.get("executionResult", {})

        recovery_result = {
            "status": "manual_review_required",
            "details": (
                "Автоматическое исполнение завершилось ошибкой. "
                "Требуется анализ оператора."
            ),
            "incident_closed": False,
            "operator_action_required": True,
            "automatic_execution_performed": True,
            "execution_result": execution_result,
        }

        history_record = HistoryRecord(
            stage="recovery",
            message="Execution failure escalated to manual review by recovery-agent",
            data={"recoveryResult": recovery_result},
        )

        self.incidents.patch_status(
            name,
            phase="ManualReviewRequired",
            history_record=history_record,
            observed_generation=metadata.get("generation", 1),
            extra_status={
                "recoveryResult": recovery_result,
                "lastRecoveryCheckAt": history_record.recorded_at,
                "recoveryAgent": "recovery-agent",
            },
        )

    def get_target_pods(self, target: TargetRef) -> List[client.V1Pod]:
        label_selector = target.label_selector or self.resolve_label_selector(target)
        return self.core_api.list_namespaced_pod(
            namespace=target.namespace,
            label_selector=label_selector,
        ).items

    @staticmethod
    def resolve_recovery_scenario(status: Dict, spec: Dict) -> str:
        top_hypothesis = status.get("topHypothesis", {})
        hypothesis_type = top_hypothesis.get("type")
        if hypothesis_type:
            return hypothesis_type

        hypotheses = status.get("hypotheses", [])
        if hypotheses:
            return hypotheses[0].get("type", "default")

        return spec.get("scenarioHint", "default") or "default"

    def resolve_label_selector(self, target: TargetRef) -> str:
        if target.kind.lower() != "deployment":
            raise ValueError(f"unsupported target kind for selector resolution: {target.kind}")

        deployment = self.apps_api.read_namespaced_deployment(
            name=target.name,
            namespace=target.namespace,
        )
        labels = deployment.spec.selector.match_labels or {}

        if not labels:
            raise RuntimeError("deployment selector is empty")

        return ",".join(f"{key}={value}" for key, value in labels.items())


def load_kube_config() -> None:
    try:
        config.load_incluster_config()
        logger.info("loaded in-cluster config")
    except config.ConfigException:
        config.load_kube_config()
        logger.info("loaded local kubeconfig")


def main() -> None:
    load_kube_config()
    agent = RecoveryAgent(incident_namespace=INCIDENT_NAMESPACE)
    agent.run_forever()


if __name__ == "__main__":
    main()
