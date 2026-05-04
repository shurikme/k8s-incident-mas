from __future__ import annotations

import os
from typing import Dict

from recovery_plugins.base import RecoveryPlugin
from recovery_plugins.default import DefaultRecoveryPlugin
from recovery_plugins.image_pull_failure import ImagePullFailureRecoveryPlugin
from recovery_plugins.memory_pressure import MemoryPressureRecoveryPlugin
from recovery_plugins.probe_failure import ProbeFailureRecoveryPlugin
from recovery_plugins.startup_misconfiguration import StartupMisconfigurationRecoveryPlugin
from recovery_plugins.traffic_overload import TrafficOverloadRecoveryPlugin


def _backoff_kwargs() -> Dict:
    """Считывает параметры backoff из переменных окружения."""
    return {
        "max_cycles": int(os.getenv("MAX_RECOVERY_CYCLES", "3")),
        "backoff_base": int(os.getenv("RECOVERY_BACKOFF_BASE_SECONDS", "30")),
        "backoff_multiplier": float(os.getenv("RECOVERY_BACKOFF_MULTIPLIER", "2.0")),
        "backoff_max": int(os.getenv("RECOVERY_BACKOFF_MAX_SECONDS", "300")),
    }


def get_recovery_plugins() -> Dict[str, RecoveryPlugin]:
    kwargs = _backoff_kwargs()

    return {
        "default": DefaultRecoveryPlugin(**kwargs),
        "startup_misconfiguration": StartupMisconfigurationRecoveryPlugin(**kwargs),
        "image_pull_failure": ImagePullFailureRecoveryPlugin(),
        "probe_failure": ProbeFailureRecoveryPlugin(),
        "memory_pressure": MemoryPressureRecoveryPlugin(**kwargs),
        "traffic_overload": TrafficOverloadRecoveryPlugin(**kwargs),
    }
