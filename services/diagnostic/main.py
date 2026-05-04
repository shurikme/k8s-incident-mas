from __future__ import annotations

import logging
import os
import time
from typing import Dict, List

from kubernetes import config

from common.bayesian import build_hypotheses_bayesian
from common.incident_client import IncidentClient, build_condition, update_conditions
from common.metrics import (
    confidence_gap,
    covered_hypothesis_correct,
    normalize_confidences,
    normalized_entropy,
    shannon_entropy,
    top_hypothesis_correct,
)
from common.models import HistoryRecord, Hypothesis
from common.state_reset import reset_for_diagnosis_cycle
from plugins import get_plugins

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("diagnostic-agent")


INCIDENT_NAMESPACE = os.getenv("INCIDENT_NAMESPACE", "incident-system")
POLL_INTERVAL_SECONDS = int(os.getenv("POLL_INTERVAL_SECONDS", "10"))
WATCH_MODE = os.getenv("WATCH_MODE", "true").lower() == "true"


class DiagnosticAgent:
    def __init__(self, incident_namespace: str) -> None:
        self.incident_namespace = incident_namespace
        self.incidents = IncidentClient(namespace=incident_namespace)
        self.plugins = get_plugins()

    def run_forever(self) -> None:
        logger.info("diagnostic-agent started in namespace=%s", self.incident_namespace)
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

        symptoms = status.get("symptoms", [])
        logger.info(
            "diagnosing incident=%s symptoms=%s",
            name,
            len(symptoms),
        )

        hypotheses = self.build_hypotheses(symptoms)
        top_hypothesis = hypotheses[0] if hypotheses else self.build_unknown_hypothesis(symptoms)

        if not hypotheses:
            hypotheses = [top_hypothesis]

        scenario_hint = spec.get("scenarioHint", "")
        probabilities = normalize_confidences([hypothesis.to_dict() for hypothesis in hypotheses])

        current_entropy = shannon_entropy(probabilities)
        current_gap = confidence_gap([hypothesis.to_dict() for hypothesis in hypotheses])

        # Compute the entropy decrease ΔH between diagnostic cycles.
        prev_metrics = status.get("diagnosticMetrics", {})
        prev_entropy = prev_metrics.get("entropy")
        prev_gap = prev_metrics.get("confidenceGap")

        delta_entropy = None
        delta_gap = None
        if prev_entropy is not None and current_entropy is not None:
            delta_entropy = round(prev_entropy - current_entropy, 6)
        if prev_gap is not None and current_gap is not None:
            delta_gap = round(current_gap - prev_gap, 6)

        diagnostic_metrics = {
            "hypothesisCount": len(hypotheses),
            "topHypothesisType": top_hypothesis.type,
            "topConfidence": top_hypothesis.confidence,
            "entropy": current_entropy,
            "normalizedEntropy": normalized_entropy(probabilities),
            "confidenceGap": current_gap,
            "topHypothesisCorrect": top_hypothesis_correct(
                [hypothesis.to_dict() for hypothesis in hypotheses],
                scenario_hint,
            ),
            "correctHypothesisCovered": covered_hypothesis_correct(
                [hypothesis.to_dict() for hypothesis in hypotheses],
                scenario_hint,
            ),
            "deltaEntropy": delta_entropy,
            "deltaGap": delta_gap,
            "previousEntropy": prev_entropy,
            "previousGap": prev_gap,
        }

        history_record = HistoryRecord(
            stage="diagnostics",
            message="Diagnostic completed by diagnostic-agent",
            data={
                "hypothesis_count": len(hypotheses),
                "top_hypothesis": top_hypothesis.to_dict(),
            },
        )

        conditions = status.get("conditions", [])
        conditions = update_conditions(conditions, build_condition(
            condition_type="Diagnosed",
            status="True",
            reason="HypothesesGenerated",
            message=f"Generated {len(hypotheses)} hypotheses, top: {top_hypothesis.type} ({top_hypothesis.confidence:.2f})",
        ))

        extra_status = {
            "hypotheses": [hypothesis.to_dict() for hypothesis in hypotheses],
            "topHypothesis": top_hypothesis.to_dict(),
            "lastDiagnosedAt": history_record.recorded_at,
            "diagnosticAgent": "diagnostic-agent",
            "diagnosticMetrics": diagnostic_metrics,
            "conditions": conditions,
        }
        extra_status.update(reset_for_diagnosis_cycle())

        self.incidents.patch_status(
            name,
            phase="Diagnosed",
            history_record=history_record,
            observed_generation=metadata.get("generation", 1),
            extra_status=extra_status,
        )

    def build_hypotheses(self, symptoms: List[Dict]) -> List[Hypothesis]:
        """
        Build the hypothesis list via Bayesian posterior update.

        Priors P(H_i) and the likelihood matrix P(s_k|H_i) are defined
        in ``common/bayesian.py``.
        """
        return build_hypotheses_bayesian(symptoms)

    @staticmethod
    def build_unknown_hypothesis(symptoms: List[Dict]) -> Hypothesis:
        symptom_types = [symptom.get("type", "UNKNOWN") for symptom in symptoms]
        return Hypothesis(
            type="unknown",
            confidence=0.30,
            supporting_symptoms=symptom_types,
            rationale=(
                "Доступные симптомы не позволяют с достаточной уверенностью "
                "отнести инцидент к известному классу."
            ),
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
    agent = DiagnosticAgent(incident_namespace=INCIDENT_NAMESPACE)
    agent.run_forever()


if __name__ == "__main__":
    main()
