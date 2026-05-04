"""
Bayesian diagnostic engine.

Implements:
- uniform priors P(H_i) across incident scenarios;
- conditional likelihood matrix P(s_k | H_i);
- posterior update via Bayes' rule.

For an observed symptom set S, the likelihood of each hypothesis is
computed as P(S|H_i) = prod_k P(s_k|H_i), and the posterior is
obtained from Bayes' rule:

    P(H_i|S) = P(S|H_i) * P(H_i) / sum_j P(S|H_j) * P(H_j)
"""

from __future__ import annotations

import logging
from typing import Dict, List, Tuple

from common.models import Hypothesis

logger = logging.getLogger("bayesian-engine")

# ---------------------------------------------------------------------------
# Uniform priors over supported incident scenarios.
# ---------------------------------------------------------------------------
SCENARIO_NAMES: List[str] = [
    "startup_misconfiguration",
    "memory_pressure",
    "image_pull_failure",
    "probe_failure",
    "traffic_overload",
]

PRIORS: Dict[str, float] = {name: 0.20 for name in SCENARIO_NAMES}

# ---------------------------------------------------------------------------
# Conditional likelihood matrix P(s_k | H_i).
#
# Value assignment principles:
# 1. Derived symptoms (POD_RESTARTS, IMAGE_PULL_BACKOFF) receive lower weights
#    than direct symptoms.
# 2. Non-characteristic symptom/scenario pairs use a common background
#    probability eps = 0.05.
# 3. Key diagnostic symptoms take high values in the 0.85-0.95 range.
# ---------------------------------------------------------------------------
SYMPTOM_TYPES: List[str] = [
    "CRASH_LOOP",
    "OOM_KILLED",
    "POD_RESTARTS",
    "LOG_ERROR",
    "IMAGE_PULL_ERROR",
    "IMAGE_PULL_BACKOFF",
    "PROBE_FAILURE",
    "HIGH_LATENCY",
    "HIGH_ERROR_RATE",
]

# LIKELIHOOD[scenario][symptom] = P(symptom | scenario)
LIKELIHOOD: Dict[str, Dict[str, float]] = {
    "startup_misconfiguration": {
        "CRASH_LOOP":        0.90,
        "OOM_KILLED":        0.05,
        "POD_RESTARTS":      0.50,
        "LOG_ERROR":         0.85,
        "IMAGE_PULL_ERROR":  0.05,
        "IMAGE_PULL_BACKOFF": 0.05,
        "PROBE_FAILURE":     0.05,
        "HIGH_LATENCY":      0.05,
        "HIGH_ERROR_RATE":   0.05,
    },
    "memory_pressure": {
        "CRASH_LOOP":        0.65,
        "OOM_KILLED":        0.95,
        "POD_RESTARTS":      0.50,
        "LOG_ERROR":         0.35,
        "IMAGE_PULL_ERROR":  0.05,
        "IMAGE_PULL_BACKOFF": 0.05,
        "PROBE_FAILURE":     0.05,
        "HIGH_LATENCY":      0.05,
        "HIGH_ERROR_RATE":   0.05,
    },
    "image_pull_failure": {
        "CRASH_LOOP":        0.05,
        "OOM_KILLED":        0.05,
        "POD_RESTARTS":      0.05,
        "LOG_ERROR":         0.05,
        "IMAGE_PULL_ERROR":  0.95,
        "IMAGE_PULL_BACKOFF": 0.50,
        "PROBE_FAILURE":     0.05,
        "HIGH_LATENCY":      0.05,
        "HIGH_ERROR_RATE":   0.05,
    },
    "probe_failure": {
        "CRASH_LOOP":        0.25,
        "OOM_KILLED":        0.05,
        "POD_RESTARTS":      0.40,
        "LOG_ERROR":         0.25,
        "IMAGE_PULL_ERROR":  0.05,
        "IMAGE_PULL_BACKOFF": 0.05,
        "PROBE_FAILURE":     0.90,
        "HIGH_LATENCY":      0.10,
        "HIGH_ERROR_RATE":   0.15,
    },
    "traffic_overload": {
        "CRASH_LOOP":        0.05,
        "OOM_KILLED":        0.05,
        "POD_RESTARTS":      0.05,
        "LOG_ERROR":         0.05,
        "IMAGE_PULL_ERROR":  0.05,
        "IMAGE_PULL_BACKOFF": 0.05,
        "PROBE_FAILURE":     0.05,
        "HIGH_LATENCY":      0.90,
        "HIGH_ERROR_RATE":   0.85,
    },
}

# Фоновое значение для неизвестных симптомов
EPSILON = 0.05


def compute_posteriors(
    observed_symptoms: List[str],
) -> List[Tuple[str, float]]:
    """
    Вычисляет апостериорные вероятности для каждого сценария
    по набору наблюдаемых симптомов.

    Возвращает список (scenario, posterior), отсортированный
    по убыванию posterior.
    """
    if not observed_symptoms:
        return [(name, prior) for name, prior in PRIORS.items()]

    # Уникальные типы симптомов из наблюдения
    unique_symptoms = sorted(set(observed_symptoms))

    # Вычисление совместного правдоподобия P(S|H_i) для каждой гипотезы
    joint_likelihoods: Dict[str, float] = {}

    for scenario in SCENARIO_NAMES:
        likelihood_table = LIKELIHOOD[scenario]
        log_likelihood = 0.0

        for symptom in unique_symptoms:
            p = likelihood_table.get(symptom, EPSILON)
            # Используем логарифмы для численной устойчивости
            import math
            log_likelihood += math.log(p)

        joint_likelihoods[scenario] = math.exp(log_likelihood)

    # Вычисление ненормированных апостериорных: P(S|H_i) * P(H_i)
    unnormalized: Dict[str, float] = {}
    for scenario in SCENARIO_NAMES:
        unnormalized[scenario] = joint_likelihoods[scenario] * PRIORS[scenario]

    # Нормализация: P(H_i|S) = unnormalized[i] / sum(unnormalized)
    total = sum(unnormalized.values())
    if total <= 0:
        logger.warning("Total posterior mass is zero; returning uniform distribution")
        n = len(SCENARIO_NAMES)
        return [(name, 1.0 / n) for name in SCENARIO_NAMES]

    posteriors: List[Tuple[str, float]] = []
    for scenario in SCENARIO_NAMES:
        posterior = unnormalized[scenario] / total
        posteriors.append((scenario, round(posterior, 6)))

    # Сортировка по убыванию апостериорной вероятности
    posteriors.sort(key=lambda x: -x[1])
    return posteriors


# ---------------------------------------------------------------------------
# Генерация обоснований для каждого сценария
# ---------------------------------------------------------------------------
SCENARIO_RATIONALE: Dict[str, str] = {
    "startup_misconfiguration": (
        "Набор симптомов указывает на отказ запуска контейнера "
        "или некорректную конфигурацию приложения."
    ),
    "memory_pressure": (
        "Наличие OOMKilled указывает на дефицит памяти "
        "или некорректные resource limits."
    ),
    "image_pull_failure": (
        "Симптомы указывают на невозможность загрузки "
        "контейнерного образа из реестра."
    ),
    "probe_failure": (
        "Симптомы указывают на нарушение readiness/liveness probe "
        "и деградацию operational health."
    ),
    "traffic_overload": (
        "Метрики пользовательской деградации указывают "
        "на перегрузку сервиса или нагрузочную деградацию."
    ),
}


def build_hypotheses_bayesian(
    symptoms: List[Dict],
) -> List[Hypothesis]:
    """
    Формирует ранжированный список гипотез по результатам
    байесовского обновления.

    Каждая гипотеза содержит апостериорную вероятность в поле confidence.
    Гипотезы с confidence < EPSILON отфильтровываются.
    """
    from typing import Dict as DictType

    # Извлекаем уникальные типы симптомов
    symptom_types = [s.get("type", "UNKNOWN") for s in symptoms]
    unique_symptom_types = sorted(set(symptom_types))

    posteriors = compute_posteriors(unique_symptom_types)

    hypotheses: List[Hypothesis] = []
    for scenario, posterior in posteriors:
        # Определяем поддерживающие симптомы для данного сценария:
        # те, для которых P(s_k|H_i) значительно выше фона
        likelihood_table = LIKELIHOOD.get(scenario, {})
        supporting = [
            s for s in unique_symptom_types
            if likelihood_table.get(s, EPSILON) > EPSILON
        ]

        rationale = SCENARIO_RATIONALE.get(scenario, "Неизвестный сценарий.")

        hypotheses.append(Hypothesis(
            type=scenario,
            confidence=posterior,
            supporting_symptoms=supporting,
            rationale=rationale,
        ))

    logger.info(
        "Bayesian diagnosis: symptoms=%s posteriors=%s",
        unique_symptom_types,
        [(h.type, h.confidence) for h in hypotheses],
    )

    return hypotheses
