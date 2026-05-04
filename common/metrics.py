from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

_UNSET = object()
_STAGE_TIMESTAMP_KEYS = ["observedAt", "decidedAt", "approvedAt", "executedAt", "resolvedAt"]


def parse_ts(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    normalized = value.replace("Z", "+00:00")
    try:
        return datetime.fromisoformat(normalized)
    except ValueError:
        return None


def seconds_between(start: Optional[str], end: Optional[str]) -> Optional[float]:
    start_dt = parse_ts(start)
    end_dt = parse_ts(end)
    if start_dt is None or end_dt is None:
        return None
    return max((end_dt - start_dt).total_seconds(), 0.0)


def normalize_confidences(hypotheses: List[Dict]) -> List[float]:
    confidences = []
    for hypothesis in hypotheses:
        try:
            confidences.append(float(hypothesis.get("confidence", 0.0)))
        except (TypeError, ValueError):
            confidences.append(0.0)

    total = sum(confidences)
    if total <= 0:
        return []

    return [value / total for value in confidences]


def shannon_entropy(probabilities: List[float]) -> Optional[float]:
    """
    Shannon entropy H(P) = -sum p_i * log2(p_i).

    Uses log2 (bits) per the information-theory convention.
    For the normalized entropy the log base cancels out, but absolute
    values are reported in bits.
    """
    if not probabilities:
        return None

    import math

    entropy = 0.0
    for probability in probabilities:
        if probability > 0:
            entropy -= probability * math.log2(probability)
    return entropy


def normalized_entropy(probabilities: List[float]) -> Optional[float]:
    """
    Нормированная энтропия H_norm = H / H_max, где H_max = log2(n).

    Значение ∈ [0, 1]. При H_norm = 0 полная определённость (одна гипотеза),
    при H_norm = 1 максимальная неопределённость (равномерное распределение).
    """
    if not probabilities:
        return None

    import math

    entropy = shannon_entropy(probabilities)
    if entropy is None:
        return None

    n = len(probabilities)
    if n <= 1:
        return 0.0

    max_entropy = math.log2(n)
    if max_entropy <= 0:
        return 0.0

    return entropy / max_entropy


def confidence_gap(hypotheses: List[Dict]) -> Optional[float]:
    if not hypotheses:
        return None

    values = []
    for hypothesis in hypotheses:
        try:
            values.append(float(hypothesis.get("confidence", 0.0)))
        except (TypeError, ValueError):
            values.append(0.0)

    if not values:
        return None

    values.sort(reverse=True)
    if len(values) == 1:
        return values[0]

    return values[0] - values[1]


def scenario_expected_mode(scenario_hint: str) -> Optional[str]:
    mapping = {
        "startup_misconfiguration": "semi-automatic",
        "memory_pressure": "automatic",
        "image_pull_failure": "semi-automatic",
        "probe_failure": "automatic",
        "traffic_overload": "automatic",
        "crashloop_oom": "automatic",
    }
    return mapping.get(scenario_hint)


def top_hypothesis_correct(hypotheses: List[Dict], scenario_hint: str) -> Optional[bool]:
    if not hypotheses or not scenario_hint:
        return None

    top = hypotheses[0]
    return top.get("type") == scenario_hint


def covered_hypothesis_correct(hypotheses: List[Dict], scenario_hint: str) -> Optional[bool]:
    if not hypotheses or not scenario_hint:
        return None

    for hypothesis in hypotheses:
        if hypothesis.get("type") == scenario_hint:
            return True
    return False


def compute_observation_metrics(symptoms: List[Dict]) -> Dict[str, Any]:
    symptom_types = [symptom.get("type", "UNKNOWN") for symptom in symptoms]
    unique_types = sorted(set(symptom_types))

    return {
        "symptomCount": len(symptoms),
        "uniqueSymptomTypes": unique_types,
        "uniqueSymptomTypeCount": len(unique_types),
        "hasCrashLoop": "CRASH_LOOP" in unique_types,
        "hasOOMKilled": "OOM_KILLED" in unique_types,
        "hasPrometheusSignals": any(
            symptom.get("source") == "prometheus" for symptom in symptoms
        ),
    }


def compute_diagnostic_metrics(hypotheses: List[Dict], scenario_hint: str) -> Dict[str, Any]:
    probs = normalize_confidences(hypotheses)
    top = hypotheses[0] if hypotheses else {}

    return {
        "hypothesisCount": len(hypotheses),
        "topHypothesisType": top.get("type"),
        "topConfidence": top.get("confidence"),
        "entropy": shannon_entropy(probs),
        "normalizedEntropy": normalized_entropy(probs),
        "confidenceGap": confidence_gap(hypotheses),
        "topHypothesisCorrect": top_hypothesis_correct(hypotheses, scenario_hint),
        "correctHypothesisCovered": covered_hypothesis_correct(hypotheses, scenario_hint),
    }


def compute_decision_metrics(
    *,
    mode: str,
    constraints: List[str],
    candidate_action_count: int,
    scenario_hint: str,
) -> Dict[str, Any]:
    expected_mode = scenario_expected_mode(scenario_hint)
    unsafe_automatic = False
    correct_manual_capture = False

    if expected_mode == "semi-automatic" and mode == "automatic":
        unsafe_automatic = True

    if expected_mode == "semi-automatic" and mode == "semi-automatic":
        correct_manual_capture = True

    return {
        "mode": mode,
        "expectedMode": expected_mode,
        "constraintCount": len(constraints),
        "candidateActionCount": candidate_action_count,
        "unsafeAutomaticDecision": unsafe_automatic,
        "correctManualCapture": correct_manual_capture,
    }


def compute_timestamps_patch(
    existing: Optional[Dict[str, Any]] = None,
    *,
    observed_at: Any = _UNSET,
    decided_at: Any = _UNSET,
    approved_at: Any = _UNSET,
    executed_at: Any = _UNSET,
    resolved_at: Any = _UNSET,
) -> Dict[str, Dict[str, Any]]:
    existing = existing or {}
    patch: Dict[str, Any] = {key: existing.get(key) for key in _STAGE_TIMESTAMP_KEYS}

    updates = {
        "observedAt": observed_at,
        "decidedAt": decided_at,
        "approvedAt": approved_at,
        "executedAt": executed_at,
        "resolvedAt": resolved_at,
    }

    for key, value in updates.items():
        if value is not _UNSET:
            patch[key] = value

    return {"stageTimestamps": patch}
