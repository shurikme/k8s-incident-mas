from __future__ import annotations

from typing import Dict


def empty_diagnostic_state() -> Dict:
    return {
        "hypotheses": [],
        "topHypothesis": {},
        "diagnosticMetrics": {},
    }


def empty_decision_state() -> Dict:
    return {
        "candidateActions": [],
        "selectedAction": {},
        "constraints": [],
        "pendingApproval": {},
        "approvalResult": {},
        "mode": "",
        "decisionMetrics": {},
    }


def empty_execution_state() -> Dict:
    return {
        "executionResult": {},
        "executionStartedAt": None,
        "recoveryNotBefore": None,
    }


def empty_recovery_state() -> Dict:
    return {
        "recoveryResult": {},
        "recoveryScenario": "",
        "finalMetrics": {},
    }


def reset_for_observation_cycle() -> Dict:
    patch: Dict = {}
    patch.update(empty_diagnostic_state())
    patch.update(empty_decision_state())
    patch.update(empty_execution_state())
    patch.update(empty_recovery_state())
    return patch


def reset_for_diagnosis_cycle() -> Dict:
    patch: Dict = {}
    patch.update(empty_decision_state())
    patch.update(empty_execution_state())
    patch.update(empty_recovery_state())
    return patch


def reset_for_decision_cycle() -> Dict:
    patch: Dict = {}
    patch.update(empty_execution_state())
    patch.update(empty_recovery_state())
    return patch


def reset_for_execution_cycle() -> Dict:
    patch: Dict = {}
    patch.update(empty_recovery_state())
    return patch
