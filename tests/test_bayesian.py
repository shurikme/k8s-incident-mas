"""
Unit tests for the Bayesian diagnostic engine.

Validate the implementation of the formal model: uniform priors,
the conditional likelihood matrix, and posterior ranking.
"""

import math

import pytest

from common.bayesian import (
    EPSILON,
    LIKELIHOOD,
    PRIORS,
    SCENARIO_NAMES,
    SCENARIO_RATIONALE,
    SYMPTOM_TYPES,
    build_hypotheses_bayesian,
    compute_posteriors,
)


# -----------------------------------------------------------------------
# Priors
# -----------------------------------------------------------------------
class TestPriors:
    """Validate the prior distribution."""

    def test_priors_sum_to_one(self):
        total = sum(PRIORS.values())
        assert abs(total - 1.0) < 1e-9

    def test_uniform_prior(self):
        expected = 1.0 / len(SCENARIO_NAMES)
        for name in SCENARIO_NAMES:
            assert abs(PRIORS[name] - expected) < 1e-9

    def test_all_scenarios_have_prior(self):
        for name in SCENARIO_NAMES:
            assert name in PRIORS

    def test_five_hypothesis_classes(self):
        assert len(SCENARIO_NAMES) == 5


# -----------------------------------------------------------------------
# Likelihood matrix
# -----------------------------------------------------------------------
class TestLikelihoodMatrix:
    """Validate the conditional likelihood matrix."""

    def test_all_scenarios_covered(self):
        for name in SCENARIO_NAMES:
            assert name in LIKELIHOOD

    def test_all_symptom_types_covered(self):
        for scenario, table in LIKELIHOOD.items():
            for symptom in SYMPTOM_TYPES:
                assert symptom in table, (
                    f"P({symptom}|{scenario}) missing from likelihood matrix"
                )

    def test_probabilities_in_valid_range(self):
        for scenario, table in LIKELIHOOD.items():
            for symptom, prob in table.items():
                assert 0.0 < prob <= 1.0, (
                    f"P({symptom}|{scenario})={prob} outside (0, 1]"
                )

    def test_key_diagnostic_symptoms(self):
        """A key symptom must receive a high probability for its scenario."""
        assert LIKELIHOOD["startup_misconfiguration"]["CRASH_LOOP"] >= 0.85
        assert LIKELIHOOD["memory_pressure"]["OOM_KILLED"] >= 0.90
        assert LIKELIHOOD["image_pull_failure"]["IMAGE_PULL_ERROR"] >= 0.90
        assert LIKELIHOOD["probe_failure"]["PROBE_FAILURE"] >= 0.85
        assert LIKELIHOOD["traffic_overload"]["HIGH_LATENCY"] >= 0.85

    def test_background_noise_epsilon(self):
        """Non-characteristic pairs use the background value eps = 0.05."""
        assert LIKELIHOOD["memory_pressure"]["IMAGE_PULL_ERROR"] == EPSILON
        assert LIKELIHOOD["image_pull_failure"]["OOM_KILLED"] == EPSILON
        assert LIKELIHOOD["traffic_overload"]["CRASH_LOOP"] == EPSILON

    def test_derived_symptoms_lower_than_primary(self):
        """Derived symptoms must have lower weight than primary symptoms."""
        # POD_RESTARTS is derived from CRASH_LOOP
        assert (
            LIKELIHOOD["startup_misconfiguration"]["POD_RESTARTS"]
            < LIKELIHOOD["startup_misconfiguration"]["CRASH_LOOP"]
        )
        # IMAGE_PULL_BACKOFF is derived from IMAGE_PULL_ERROR
        assert (
            LIKELIHOOD["image_pull_failure"]["IMAGE_PULL_BACKOFF"]
            < LIKELIHOOD["image_pull_failure"]["IMAGE_PULL_ERROR"]
        )


# -----------------------------------------------------------------------
# Bayes rule — compute_posteriors
# -----------------------------------------------------------------------
class TestComputePosteriors:
    """Validate Bayes-rule posterior update."""

    def test_posteriors_sum_to_one(self):
        symptoms = ["OOM_KILLED", "POD_RESTARTS"]
        posteriors = compute_posteriors(symptoms)
        total = sum(p for _, p in posteriors)
        assert abs(total - 1.0) < 1e-4

    def test_empty_symptoms_return_uniform(self):
        posteriors = compute_posteriors([])
        for _, p in posteriors:
            assert abs(p - 0.2) < 1e-9

    def test_single_unknown_symptom_returns_uniform(self):
        """Unknown symptom => all P(s|H) = EPSILON => uniform posterior."""
        posteriors = compute_posteriors(["TOTALLY_UNKNOWN_SYMPTOM"])
        for _, p in posteriors:
            assert abs(p - 0.2) < 1e-4

    def test_posteriors_sorted_descending(self):
        posteriors = compute_posteriors(["OOM_KILLED"])
        confidences = [p for _, p in posteriors]
        assert confidences == sorted(confidences, reverse=True)

    def test_all_scenarios_present(self):
        posteriors = compute_posteriors(["CRASH_LOOP"])
        scenario_names = {name for name, _ in posteriors}
        assert scenario_names == set(SCENARIO_NAMES)

    def test_duplicate_symptoms_same_as_single(self):
        """Duplicate symptoms are deduplicated (unique_symptoms)."""
        single = compute_posteriors(["OOM_KILLED"])
        double = compute_posteriors(["OOM_KILLED", "OOM_KILLED"])
        for (s1, p1), (s2, p2) in zip(single, double):
            assert s1 == s2
            assert abs(p1 - p2) < 1e-9


# -----------------------------------------------------------------------
# Ranking correctness for each of the five diagnostic hypothesis classes.
# -----------------------------------------------------------------------
class TestScenarioRanking:
    """Characteristic symptoms must rank their scenario first."""

    def test_oom_killed_ranks_memory_pressure_first(self):
        posteriors = compute_posteriors(["OOM_KILLED"])
        assert posteriors[0][0] == "memory_pressure"

    def test_crash_loop_log_error_ranks_startup_first(self):
        posteriors = compute_posteriors(["CRASH_LOOP", "LOG_ERROR"])
        assert posteriors[0][0] == "startup_misconfiguration"

    def test_image_pull_error_ranks_correctly(self):
        posteriors = compute_posteriors(["IMAGE_PULL_ERROR"])
        assert posteriors[0][0] == "image_pull_failure"

    def test_image_pull_both_symptoms_ranks_correctly(self):
        posteriors = compute_posteriors(["IMAGE_PULL_ERROR", "IMAGE_PULL_BACKOFF"])
        assert posteriors[0][0] == "image_pull_failure"

    def test_probe_failure_ranks_correctly(self):
        posteriors = compute_posteriors(["PROBE_FAILURE"])
        assert posteriors[0][0] == "probe_failure"

    def test_high_latency_ranks_traffic(self):
        posteriors = compute_posteriors(["HIGH_LATENCY", "HIGH_ERROR_RATE"])
        assert posteriors[0][0] == "traffic_overload"

    def test_high_latency_alone_ranks_traffic(self):
        posteriors = compute_posteriors(["HIGH_LATENCY"])
        assert posteriors[0][0] == "traffic_overload"

    def test_oom_with_restarts_still_memory_pressure(self):
        """OOM_KILLED + POD_RESTARTS must rank memory_pressure, not startup."""
        posteriors = compute_posteriors(["OOM_KILLED", "POD_RESTARTS"])
        assert posteriors[0][0] == "memory_pressure"

    def test_probe_with_restarts_still_probe_failure(self):
        posteriors = compute_posteriors(["PROBE_FAILURE", "POD_RESTARTS"])
        assert posteriors[0][0] == "probe_failure"


# -----------------------------------------------------------------------
# build_hypotheses_bayesian — integration
# -----------------------------------------------------------------------
class TestBuildHypotheses:
    """Validate hypothesis construction."""

    def test_returns_all_scenarios(self):
        symptoms = [{"type": "OOM_KILLED"}]
        hypotheses = build_hypotheses_bayesian(symptoms)
        types = {h.type for h in hypotheses}
        assert types == set(SCENARIO_NAMES)

    def test_top_hypothesis_highest_confidence(self):
        symptoms = [{"type": "OOM_KILLED"}]
        hypotheses = build_hypotheses_bayesian(symptoms)
        confidences = [h.confidence for h in hypotheses]
        assert confidences[0] == max(confidences)

    def test_confidences_sum_to_one(self):
        symptoms = [{"type": "CRASH_LOOP"}, {"type": "LOG_ERROR"}]
        hypotheses = build_hypotheses_bayesian(symptoms)
        total = sum(h.confidence for h in hypotheses)
        assert abs(total - 1.0) < 1e-4

    def test_supporting_symptoms_not_empty_for_top(self):
        symptoms = [{"type": "OOM_KILLED"}, {"type": "POD_RESTARTS"}]
        hypotheses = build_hypotheses_bayesian(symptoms)
        top = hypotheses[0]
        assert len(top.supporting_symptoms) > 0

    def test_supporting_symptoms_only_relevant(self):
        """supporting_symptoms only contains above-background symptoms."""
        symptoms = [{"type": "IMAGE_PULL_ERROR"}]
        hypotheses = build_hypotheses_bayesian(symptoms)
        # For image_pull_failure, IMAGE_PULL_ERROR > EPSILON.
        ipf = next(h for h in hypotheses if h.type == "image_pull_failure")
        assert "IMAGE_PULL_ERROR" in ipf.supporting_symptoms
        # For memory_pressure, IMAGE_PULL_ERROR == EPSILON -> excluded.
        mp = next(h for h in hypotheses if h.type == "memory_pressure")
        assert "IMAGE_PULL_ERROR" not in mp.supporting_symptoms

    def test_rationale_not_empty(self):
        symptoms = [{"type": "PROBE_FAILURE"}]
        hypotheses = build_hypotheses_bayesian(symptoms)
        for h in hypotheses:
            assert h.rationale
            assert len(h.rationale) > 10

    def test_all_scenarios_have_rationale(self):
        for name in SCENARIO_NAMES:
            assert name in SCENARIO_RATIONALE
            assert len(SCENARIO_RATIONALE[name]) > 10
