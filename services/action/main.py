from __future__ import annotations

import logging
import os
import time
import uuid
from typing import Dict, List, Optional

from kubernetes import config

from common.incident_client import IncidentClient, build_condition, update_conditions
from common.metrics import compute_decision_metrics, compute_timestamps_patch
from common.models import ActionDecision, HistoryRecord, TargetRef
from common.state_reset import reset_for_decision_cycle
from plugins import get_plugins

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("action-agent")


INCIDENT_NAMESPACE = os.getenv("INCIDENT_NAMESPACE", "incident-system")
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))
WATCH_MODE = os.getenv("WATCH_MODE", "true").lower() == "true"


class ActionAgent:
    def __init__(self, incident_namespace: str) -> None:
        self.incident_namespace = incident_namespace
        self.incidents = IncidentClient(namespace=incident_namespace)
        self.plugins = {plugin.name: plugin for plugin in get_plugins()}

    def run_forever(self) -> None:
        logger.info("action-agent started in namespace=%s", self.incident_namespace)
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
        status = incident.get("status", {})
        phase = status.get("phase", "New")

        if phase == "Diagnosed":
            self.reconcile_diagnosed(incident)
            return

        if phase == "ManualReviewRequired":
            self.reconcile_manual_review(incident)
            return

    def reconcile_diagnosed(self, incident: Dict) -> None:
        metadata = incident.get("metadata", {})
        spec = incident.get("spec", {})
        status = incident.get("status", {})

        name = metadata["name"]
        target = TargetRef.from_spec(spec)
        hypotheses = status.get("hypotheses", [])
        symptoms = status.get("symptoms", [])

        logger.info(
            "deciding action for incident=%s hypotheses=%s",
            name,
            len(hypotheses),
        )

        candidate_actions = self.build_candidate_actions(target, hypotheses)
        candidate_actions = self.enrich_restart_actions(candidate_actions, symptoms)

        constraints = self.evaluate_constraints(hypotheses, candidate_actions)
        selected_action = self.select_action(target, candidate_actions)
        mode = self.decide_mode(constraints, selected_action)

        pending_approval: Dict = {}
        approval_result: Dict = {}

        if mode == "semi-automatic":
            decision_id = str(uuid.uuid4())
            selected_action = self.wrap_manual_review(
                hypotheses=hypotheses,
                constraints=constraints,
                selected_action=selected_action,
                decision_id=decision_id,
            )
            pending_approval = {
                "decisionId": decision_id,
                "status": "waiting",
            }

        next_phase = "ApprovedForExecution" if mode == "automatic" else "ManualReviewRequired"

        conditions = status.get("conditions", [])
        conditions = update_conditions(conditions, build_condition(
            condition_type="ActionDecided",
            status="True",
            reason="AutomaticDecision" if mode == "automatic" else "ManualReviewRequired",
            message=f"Selected action: {selected_action.action}, mode: {mode}",
        ))

        scenario_hint = spec.get("scenarioHint", "")
        decision_metrics = compute_decision_metrics(
            mode=mode,
            constraints=constraints,
            candidate_action_count=len(candidate_actions),
            scenario_hint=scenario_hint,
        )
        decision_metrics["decisionApproach"] = "mas"
        decision_metrics["preferredPodAssigned"] = selected_action.parameters.get("preferredPodRef") is not None

        history_record = HistoryRecord(
            stage="action_decision",
            message="Action decision completed by action-agent",
            data={
                "candidate_action_count": len(candidate_actions),
                "constraint_count": len(constraints),
                "mode": mode,
                "selected_action": selected_action.to_dict(),
            },
        )

        extra_status = {
            "candidateActions": [action.to_dict() for action in candidate_actions],
            "constraints": constraints,
            "selectedAction": selected_action.to_dict(),
            "mode": mode,
            "pendingApproval": pending_approval,
            "approvalResult": approval_result,
            "lastDecisionAt": history_record.recorded_at,
            "actionAgent": "action-agent",
            "decisionMetrics": decision_metrics,
            "conditions": conditions,
        }
        extra_status.update(reset_for_decision_cycle())
        extra_status.update(compute_timestamps_patch(decided_at=history_record.recorded_at))

        self.incidents.patch_status(
            name,
            phase=next_phase,
            history_record=history_record,
            observed_generation=metadata.get("generation", 1),
            extra_status=extra_status,
        )

    def reconcile_manual_review(self, incident: Dict) -> None:
        metadata = incident.get("metadata", {})
        spec = incident.get("spec", {})
        status = incident.get("status", {})

        name = metadata["name"]
        operator_decision = spec.get("operatorDecision", {})
        pending_approval = status.get("pendingApproval", {})
        selected_action = status.get("selectedAction", {})

        pending_decision_id = pending_approval.get("decisionId")
        approved = operator_decision.get("approved", False)
        approval_decision_id = operator_decision.get("decisionId")

        if not pending_decision_id or not approved:
            return

        if approval_decision_id != pending_decision_id:
            logger.warning(
                "incident=%s approval ignored: decisionId mismatch (expected=%s, got=%s)",
                name,
                pending_decision_id,
                approval_decision_id,
            )
            return

        restored_action = self.restore_approved_action(selected_action)
        approval_comment = operator_decision.get("comment", "")

        history_record = HistoryRecord(
            stage="manual_approval",
            message="Operator approved manual-review decision",
            data={
                "decisionId": pending_decision_id,
                "approvedAction": restored_action.to_dict(),
                "comment": approval_comment,
            },
        )

        extra_status = {
            "selectedAction": restored_action.to_dict(),
            "mode": "semi-automatic",
            "pendingApproval": {
                "decisionId": pending_decision_id,
                "status": "approved",
            },
            "approvalResult": {
                "approved": True,
                "decisionId": pending_decision_id,
                "comment": approval_comment,
                "approvedByOperator": True,
            },
            "lastDecisionAt": history_record.recorded_at,
            "actionAgent": "action-agent",
        }
        extra_status.update(compute_timestamps_patch(approved_at=history_record.recorded_at))

        self.incidents.patch_status(
            name,
            phase="ApprovedForExecution",
            history_record=history_record,
            observed_generation=metadata.get("generation", 1),
            extra_status=extra_status,
        )

    def build_candidate_actions(
        self,
        target: TargetRef,
        hypotheses: List[Dict],
    ) -> List[ActionDecision]:
        candidates: List[ActionDecision] = []

        for hypothesis in hypotheses:
            plugin = self.plugins.get(hypothesis.get("type"))
            if plugin is None:
                continue

            try:
                decision = plugin.decide_action(target, hypothesis)
            except Exception as exc:  # noqa: BLE001
                logger.exception("plugin %s decide_action failed: %s", plugin.name, exc)
                continue

            if decision is not None:
                candidates.append(decision)

        return candidates

    def enrich_restart_actions(
        self,
        candidate_actions: List[ActionDecision],
        symptoms: List[Dict],
    ) -> List[ActionDecision]:
        preferred_pod_ref = self.infer_preferred_pod_ref(symptoms)

        enriched: List[ActionDecision] = []
        for action in candidate_actions:
            if action.action == "restart_pod" and preferred_pod_ref:
                params = dict(action.parameters)
                params["preferredPodRef"] = preferred_pod_ref
                action = ActionDecision(
                    action=action.action,
                    target=action.target,
                    automatic=action.automatic,
                    rationale=action.rationale,
                    parameters=params,
                )
            enriched.append(action)
        return enriched

    @staticmethod
    def infer_preferred_pod_ref(symptoms: List[Dict]) -> Optional[str]:
        if not symptoms:
            return None

        scored: Dict[str, float] = {}

        for symptom in symptoms:
            object_ref = symptom.get("object_ref", "")
            if not object_ref.startswith("pod/"):
                continue

            symptom_type = symptom.get("type")
            score = 0.0

            if symptom_type == "CRASH_LOOP":
                score += 10.0
            elif symptom_type == "OOM_KILLED":
                score += 9.0
            elif symptom_type == "LOG_ERROR":
                score += 4.0
            elif symptom_type == "POD_RESTARTS":
                try:
                    score += float(symptom.get("value", 0))
                except (TypeError, ValueError):
                    score += 1.0

            scored[object_ref] = scored.get(object_ref, 0.0) + score

        if not scored:
            return None

        best_ref = sorted(scored.items(), key=lambda item: (-item[1], item[0]))[0][0]
        return best_ref

    @staticmethod
    def evaluate_constraints(
        hypotheses: List[Dict],
        candidate_actions: List[ActionDecision],
    ) -> List[str]:
        constraints: List[str] = []

        if not hypotheses:
            constraints.append("no_hypotheses")
            return constraints

        top = hypotheses[0]
        top_confidence = float(top.get("confidence", 0.0))
        top_type = top.get("type", "unknown")

        if top_confidence < 0.60:
            constraints.append("low_confidence")

        if len(hypotheses) > 1:
            second_confidence = float(hypotheses[1].get("confidence", 0.0))
            if (top_confidence - second_confidence) < 0.20:
                constraints.append("competing_hypotheses")

        if top_type in {"startup_misconfiguration", "unknown"}:
            constraints.append("needs_operator_confirmation")

        if top_type == "image_pull_failure":
            constraints.append("requires_human_review:registry_credentials")

        # probe_failure: auto-remediation is allowed only at high certainty
        # (allowsAutoRemediation = conditional).
        if top_type == "probe_failure":
            gap = 0.0
            if len(hypotheses) > 1:
                gap = top_confidence - float(hypotheses[1].get("confidence", 0.0))
            if top_confidence < 0.60 or gap < 0.20:
                constraints.append("low_diagnostic_certainty")

        if not candidate_actions:
            constraints.append("no_candidate_actions")

        return constraints

    @staticmethod
    def select_action(
        target: TargetRef,
        candidate_actions: List[ActionDecision],
    ) -> ActionDecision:
        if candidate_actions:
            return candidate_actions[0]

        return ActionDecision(
            action="manual_review",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=False,
            rationale="Не найдено безопасного автоматического воздействия.",
            parameters={"reason": "no_candidate_actions"},
        )

    @staticmethod
    def decide_mode(
        constraints: List[str],
        selected_action: ActionDecision,
    ) -> str:
        if selected_action.action == "manual_review":
            return "semi-automatic"

        if constraints:
            return "semi-automatic"

        return "automatic"

    @staticmethod
    def wrap_manual_review(
        hypotheses: List[Dict],
        constraints: List[str],
        selected_action: ActionDecision,
        decision_id: str,
    ) -> ActionDecision:
        top = hypotheses[0] if hypotheses else {"type": "unknown", "confidence": 0.0}

        return ActionDecision(
            action="manual_review",
            target=selected_action.target,
            automatic=False,
            rationale=(
                "Автоматическое исполнение заблокировано текущими ограничениями. "
                "Сформировано предложение оператору."
            ),
            parameters={
                "decisionId": decision_id,
                "proposed_action": selected_action.action,
                "proposed_action_rationale": selected_action.rationale,
                "proposed_parameters": dict(selected_action.parameters),
                "constraints": list(constraints),
                "top_hypothesis": top.get("type", "unknown"),
                "top_hypothesis_confidence": float(top.get("confidence", 0.0)),
                "operator_guidance": (
                    "Проверить контекст инцидента, логи и ограничения перед "
                    "подтверждением воздействия."
                ),
            },
        )

    @staticmethod
    def restore_approved_action(selected_action: Dict) -> ActionDecision:
        params = selected_action.get("parameters", {})
        proposed_action = params.get("proposed_action", "manual_review")
        proposed_parameters = params.get("proposed_parameters", {})
        proposed_rationale = params.get(
            "proposed_action_rationale",
            "Operator-approved action.",
        )

        automatic = proposed_action != "manual_review"

        return ActionDecision(
            action=proposed_action,
            target=selected_action.get("target", ""),
            automatic=automatic,
            rationale=proposed_rationale,
            parameters=proposed_parameters,
        )


def load_kube_config() -> None:
    try:
        config.load_incluster_config()
        logger.info("loaded in-cluster config")
    except config.ConfigException:
        config.load_kube_config()
        logger.info("loaded local kubeconfig")


def main() -> None:
    load_kube_config()
    agent = ActionAgent(incident_namespace=INCIDENT_NAMESPACE)
    agent.run_forever()


if __name__ == "__main__":
    main()
