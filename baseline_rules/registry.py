from __future__ import annotations

from typing import List

from baseline_rules.base import BaselineRule
from baseline_rules.fallback import FallbackManualReviewRule
from baseline_rules.image_pull_failure import ImagePullFailureRule
from baseline_rules.memory_pressure import MemoryPressureRule
from baseline_rules.probe_failure import ProbeFailureRule
from baseline_rules.startup_misconfiguration import StartupMisconfigurationRule
from baseline_rules.traffic_overload import TrafficOverloadRule


def get_baseline_rules() -> List[BaselineRule]:
    return [
        StartupMisconfigurationRule(),
        ImagePullFailureRule(),
        ProbeFailureRule(),
        MemoryPressureRule(),
        TrafficOverloadRule(),
        FallbackManualReviewRule(),
    ]
