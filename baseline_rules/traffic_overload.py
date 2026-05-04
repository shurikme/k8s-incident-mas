from __future__ import annotations

from typing import Dict, List, Optional

from baseline_rules.base import BaselineRule, BaselineRuleResult
from common.models import ActionDecision, TargetRef


class TrafficOverloadRule(BaselineRule):
    """K8s-native rule for traffic_overload.

    The baseline controller models classical rule-based operators (kured,
    descheduler, basic Kubernetes operators) that react only to k8s-native
    signals: pod state, container exit codes, kubelet events
    (OOM/ImagePull/Probe/NodePressure/Eviction). Application-level metrics
    (p95 latency, error rate) belong to the observability layer and are not
    available to a basic rule engine. The MAS, by contrast, has the full
    observation context available.

    Therefore this rule fires only on k8s-native overload signals
    (NODE_PRESSURE, POD_EVICTED). If a service experiences degradation that
    manifests purely through application metrics (elevated p95, error rate)
    without producing any k8s-native event, this rule does not fire and the
    fallback manual_review path is taken — which is the realistic behaviour
    of a rule-based controller without an app-metrics integration.
    """

    rule_name = "traffic_overload"

    def match(
        self,
        *,
        target: TargetRef,
        symptoms: List[Dict],
    ) -> Optional[BaselineRuleResult]:
        symptom_types = {symptom.get("type") for symptom in symptoms}

        # K8s-native overload signals only (no app-level metrics).
        has_node_pressure = "NODE_PRESSURE" in symptom_types
        has_eviction = "POD_EVICTED" in symptom_types

        if not has_node_pressure and not has_eviction:
            return None

        action = ActionDecision(
            action="scale_deployment",
            target=f"{target.kind.lower()}/{target.namespace}/{target.name}",
            automatic=True,
            rationale="Baseline rule: NODE_PRESSURE/POD_EVICTED -> scale_deployment",
            parameters={
                "scale_delta": 1,
                "baselineRule": self.rule_name,
            },
        )

        return BaselineRuleResult(
            hypothesis_type="traffic_overload",
            hypothesis_confidence=1.0,
            hypothesis_rationale="Direct baseline mapping from k8s-native overload signals to traffic_overload.",
            selected_action=action,
            mode="automatic",
        )
