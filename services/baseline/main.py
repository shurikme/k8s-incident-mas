from __future__ import annotations

import logging
import os
import time
from typing import Dict, List, Tuple

from kubernetes import config

from baseline_rules import get_baseline_rules
from baseline_rules.base import BaselineRuleResult
from common.incident_client import IncidentClient
from common.metrics import (
    compute_decision_metrics,
    compute_timestamps_patch,
)
from common.models import HistoryRecord, Hypothesis, TargetRef
from common.state_reset import reset_for_decision_cycle

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("baseline-controller")


INCIDENT_NAMESPACE = os.getenv("INCIDENT_NAMESPACE", "incident-system-baseline")
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))
WATCH_MODE = os.getenv("WATCH_MODE", "true").lower() == "true"


class BaselineController:
    def __init__(self, incident_namespace: str) -> None:
        self.incident_namespace = incident_namespace
        self.incidents = IncidentClient(namespace=incident_namespace)
        self.rules = get_baseline_rules()

    def run_forever(self) -> None:
        logger.info("baseline-controller started in namespace=%s", self.incident_namespace)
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
        if phase != "Observed":
            return

        target = TargetRef.from_spec(spec)
        symptoms = status.get("symptoms", [])

        logger.info("baseline deciding incident=%s symptoms=%s", name, len(symptoms))

        matched_result, matched_rule_name = self.decide(target, symptoms)

        selected_action = matched_result.selected_action
        mode = matched_result.mode
        next_phase = "ApprovedForExecution" if mode == "automatic" else "ManualReviewRequired"

        baseline_hypothesis = Hypothesis(
            type=matched_result.hypothesis_type,
            confidence=matched_result.hypothesis_confidence,
            supporting_symptoms=[],
            rationale=matched_result.hypothesis_rationale,
        )
        hypotheses = [baseline_hypothesis.to_dict()]
        candidate_actions = [] if selected_action.action == "manual_review" else [selected_action.to_dict()]

        scenario_hint = spec.get("scenarioHint", "")
        decision_metrics = compute_decision_metrics(
            mode=mode,
            constraints=[] if mode == "automatic" else ["baseline_manual_review"],
            candidate_action_count=len(candidate_actions),
            scenario_hint=scenario_hint,
        )
        decision_metrics["matchedRule"] = matched_rule_name
        decision_metrics["decisionApproach"] = "baseline"

        history_record = HistoryRecord(
            stage="baseline_decision",
            message="Decision completed by baseline-controller",
            data={
                "matchedRule": matched_rule_name,
                "mode": mode,
                "selectedAction": selected_action.to_dict(),
            },
        )

        extra_status = {
            "hypotheses": hypotheses,
            "topHypothesis": baseline_hypothesis.to_dict(),
            "candidateActions": candidate_actions,
            "selectedAction": selected_action.to_dict(),
            "mode": mode,
            "decisionMetrics": decision_metrics,
            "lastDecisionAt": history_record.recorded_at,
            "decisionController": "baseline-controller",
            "baselinePseudoHypothesis": baseline_hypothesis.to_dict(),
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

    def decide(
        self,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Tuple[BaselineRuleResult, str]:
        for rule in self.rules:
            result = rule.match(target=target, symptoms=symptoms)
            if result is not None:
                return result, rule.rule_name

        raise RuntimeError("No baseline rule matched. Registry must include fallback rule.")


def load_kube_config() -> None:
    try:
        config.load_incluster_config()
        logger.info("loaded in-cluster config")
    except config.ConfigException:
        config.load_kube_config()
        logger.info("loaded local kubeconfig")


def main() -> None:
    load_kube_config()
    controller = BaselineController(incident_namespace=INCIDENT_NAMESPACE)
    controller.run_forever()


if __name__ == "__main__":
    main()
