from __future__ import annotations

import logging
import os
import time
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional, Tuple

from kubernetes import client, config

from common.incident_client import IncidentClient, build_condition, update_conditions
from common.metrics import compute_timestamps_patch
from common.models import HistoryRecord, TargetRef
from common.state_reset import reset_for_execution_cycle

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("executor-agent")


INCIDENT_NAMESPACE = os.getenv("INCIDENT_NAMESPACE", "incident-system")
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))
RECOVERY_GRACE_SECONDS = int(os.getenv("RECOVERY_GRACE_SECONDS", "30"))
WATCH_MODE = os.getenv("WATCH_MODE", "true").lower() == "true"


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def iso_after_seconds(seconds: int) -> str:
    return (datetime.now(timezone.utc) + timedelta(seconds=seconds)).isoformat()


class ExecutorAgent:
    def __init__(self, incident_namespace: str) -> None:
        self.incident_namespace = incident_namespace
        self.incidents = IncidentClient(namespace=incident_namespace)
        self.core_api = client.CoreV1Api()
        self.apps_api = client.AppsV1Api()

    def run_forever(self) -> None:
        logger.info("executor-agent started in namespace=%s", self.incident_namespace)
        if WATCH_MODE:
            from common.watcher import watch_incidents
            logger.info("using watch mode (event-driven)")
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

    def reconcile_all(self) -> None:
        for incident in self.incidents.list_incidents():
            self.reconcile_incident(incident)

    def reconcile_incident(self, incident: Dict) -> None:
        metadata = incident.get("metadata", {})
        spec = incident.get("spec", {})
        status = incident.get("status", {})

        name = metadata["name"]
        phase = status.get("phase", "New")

        if phase != "ApprovedForExecution":
            return

        target = TargetRef.from_spec(spec)
        selected_action = status.get("selectedAction", {})
        symptoms = status.get("symptoms", [])
        action_name = selected_action.get("action")

        logger.info(
            "executing incident=%s action=%s target=%s/%s",
            name,
            action_name,
            target.kind,
            target.name,
        )

        try:
            execution_result = self.execute_action(target, selected_action, symptoms)
            executed_at = utc_now_iso()
            recovery_not_before = iso_after_seconds(RECOVERY_GRACE_SECONDS)

            history_record = HistoryRecord(
                stage="execution",
                message="Execution completed by executor-agent",
                data={"executionResult": execution_result},
            )

            conditions = status.get("conditions", [])
            conditions = update_conditions(conditions, build_condition(
                condition_type="Executed",
                status="True",
                reason="ActionExecuted",
                message=f"Executed action: {action_name}",
            ))

            extra_status = {
                "executionResult": execution_result,
                "lastExecutedAt": history_record.recorded_at,
                "executorAgent": "executor-agent",
                "executionStartedAt": executed_at,
                "recoveryNotBefore": recovery_not_before,
                "conditions": conditions,
            }
            extra_status.update(reset_for_execution_cycle())
            extra_status.update(compute_timestamps_patch(executed_at=executed_at))

            self.incidents.patch_status(
                name,
                phase="Executed",
                history_record=history_record,
                observed_generation=metadata.get("generation", 1),
                extra_status=extra_status,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("execution failed for incident=%s: %s", name, exc)

            execution_result = {
                "status": "failed",
                "action": action_name,
                "details": str(exc),
            }

            history_record = HistoryRecord(
                stage="execution",
                message="Execution failed in executor-agent",
                data={"executionResult": execution_result},
            )

            self.incidents.patch_status(
                name,
                phase="ExecutionFailed",
                history_record=history_record,
                observed_generation=metadata.get("generation", 1),
                extra_status={
                    "executionResult": execution_result,
                    "lastExecutedAt": history_record.recorded_at,
                    "executorAgent": "executor-agent",
                },
            )

    def execute_action(self, target: TargetRef, selected_action: Dict, symptoms: List[Dict]) -> Dict:
        action = selected_action.get("action")
        parameters = selected_action.get("parameters", {})

        if action == "restart_pod":
            return self.restart_pod(target, parameters, symptoms)

        if action == "scale_deployment":
            scale_delta = int(parameters.get("scale_delta", 1))
            return self.scale_deployment(target, scale_delta)

        if action == "patch_deployment":
            return self.patch_deployment(target, parameters)

        if action == "no_action":
            return {
                "status": "skipped",
                "action": action,
                "details": "No action requested.",
            }

        raise ValueError(f"unsupported action: {action}")

    def restart_pod(self, target: TargetRef, parameters: Dict, symptoms: List[Dict]) -> Dict:
        label_selector = target.label_selector or self.resolve_label_selector(target)
        pods = self.core_api.list_namespaced_pod(
            namespace=target.namespace,
            label_selector=label_selector,
        ).items

        if not pods:
            raise RuntimeError("no pods found for restart_pod action")

        preferred_pod_ref = parameters.get("preferredPodRef")
        pod, selection_reason = self.select_restart_candidate(
            pods=pods,
            namespace=target.namespace,
            preferred_pod_ref=preferred_pod_ref,
            symptoms=symptoms,
        )

        pod_name = pod.metadata.name

        self.core_api.delete_namespaced_pod(
            name=pod_name,
            namespace=target.namespace,
            body=client.V1DeleteOptions(grace_period_seconds=0),
        )

        return {
            "status": "executed",
            "action": "restart_pod",
            "target": f"pod/{target.namespace}/{pod_name}",
            "details": "Pod deleted for controlled restart; Kubernetes will recreate it.",
            "selectionReason": selection_reason,
            "preferredPodRef": preferred_pod_ref,
        }

    def select_restart_candidate(
        self,
        pods: List[client.V1Pod],
        namespace: str,
        preferred_pod_ref: Optional[str],
        symptoms: List[Dict],
    ) -> Tuple[client.V1Pod, str]:
        if preferred_pod_ref:
            for pod in pods:
                pod_ref = f"pod/{namespace}/{pod.metadata.name}"
                if pod_ref == preferred_pod_ref:
                    return pod, "preferredPodRef"

        scored: List[Tuple[float, int, str, client.V1Pod]] = []

        for pod in pods:
            score = 0.0
            restart_count = 0
            statuses = pod.status.container_statuses or []

            for container_status in statuses:
                restart_count += int(getattr(container_status, "restart_count", 0))
                waiting = getattr(container_status.state, "waiting", None)
                terminated = getattr(container_status.state, "terminated", None)

                if waiting and waiting.reason == "CrashLoopBackOff":
                    score += 10.0
                if terminated and terminated.reason == "OOMKilled":
                    score += 9.0

            pod_ref = f"pod/{namespace}/{pod.metadata.name}"
            for symptom in symptoms:
                if symptom.get("object_ref") != pod_ref:
                    continue
                symptom_type = symptom.get("type")
                if symptom_type == "CRASH_LOOP":
                    score += 5.0
                elif symptom_type == "LOG_ERROR":
                    score += 2.0
                elif symptom_type == "POD_RESTARTS":
                    try:
                        score += float(symptom.get("value", 0))
                    except (TypeError, ValueError):
                        score += 1.0

            scored.append((score, restart_count, pod.metadata.name, pod))

        scored.sort(key=lambda item: (-item[0], -item[1], item[2]))
        return scored[0][3], "deterministic_scoring"

    def scale_deployment(self, target: TargetRef, scale_delta: int) -> Dict:
        if target.kind.lower() != "deployment":
            raise ValueError("scale_deployment supports only Deployment target kind")

        deployment = self.apps_api.read_namespaced_deployment(
            name=target.name,
            namespace=target.namespace,
        )

        current_replicas = deployment.spec.replicas or 0
        desired_replicas = max(current_replicas + scale_delta, 1)

        body = {"spec": {"replicas": desired_replicas}}
        self.apps_api.patch_namespaced_deployment(
            name=target.name,
            namespace=target.namespace,
            body=body,
        )

        return {
            "status": "executed",
            "action": "scale_deployment",
            "target": f"deployment/{target.namespace}/{target.name}",
            "details": f"Scaled deployment from {current_replicas} to {desired_replicas} replicas.",
            "previousReplicas": current_replicas,
            "desiredReplicas": desired_replicas,
        }

    def patch_deployment(self, target: TargetRef, parameters: Dict) -> Dict:
        """
        Patch the first container of a deployment with new resource
        requests/limits. Used to remediate memory_pressure incidents
        by raising the memory limit so a subsequent pod start no
        longer hits the OOM killer.
        """
        if target.kind.lower() != "deployment":
            raise ValueError("patch_deployment supports only Deployment target kind")

        memory_limit = parameters.get("memory_limit")
        memory_request = parameters.get("memory_request")
        cpu_limit = parameters.get("cpu_limit")
        cpu_request = parameters.get("cpu_request")

        limits: Dict[str, str] = {}
        requests: Dict[str, str] = {}
        if memory_limit:
            limits["memory"] = memory_limit
        if memory_request:
            requests["memory"] = memory_request
        if cpu_limit:
            limits["cpu"] = cpu_limit
        if cpu_request:
            requests["cpu"] = cpu_request

        if not limits and not requests:
            raise ValueError(
                "patch_deployment requires at least one of "
                "memory_limit / memory_request / cpu_limit / cpu_request"
            )

        deployment = self.apps_api.read_namespaced_deployment(
            name=target.name,
            namespace=target.namespace,
        )

        containers = deployment.spec.template.spec.containers or []
        if not containers:
            raise RuntimeError("deployment has no containers to patch")
        container_name = containers[0].name

        resources_patch: Dict = {}
        if limits:
            resources_patch["limits"] = limits
        if requests:
            resources_patch["requests"] = requests

        body = {
            "spec": {
                "template": {
                    "spec": {
                        "containers": [
                            {
                                "name": container_name,
                                "resources": resources_patch,
                            }
                        ]
                    }
                }
            }
        }
        self.apps_api.patch_namespaced_deployment(
            name=target.name,
            namespace=target.namespace,
            body=body,
        )

        return {
            "status": "executed",
            "action": "patch_deployment",
            "target": f"deployment/{target.namespace}/{target.name}",
            "details": (
                f"Patched container {container_name} with "
                f"resources.limits={limits or '{}'} "
                f"resources.requests={requests or '{}'}"
            ),
            "container": container_name,
            "newLimits": limits,
            "newRequests": requests,
        }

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
    agent = ExecutorAgent(incident_namespace=INCIDENT_NAMESPACE)
    agent.run_forever()


if __name__ == "__main__":
    main()
