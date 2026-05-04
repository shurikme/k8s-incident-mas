from __future__ import annotations

from typing import List

from plugins.base import IncidentPlugin
from plugins.image_pull_failure import ImagePullFailurePlugin
from plugins.memory_pressure import MemoryPressurePlugin
from plugins.probe_failure import ProbeFailurePlugin
from plugins.startup_misconfig import StartupMisconfigPlugin
from plugins.traffic_overload import TrafficOverloadPlugin


def get_plugins() -> List[IncidentPlugin]:
    return [
        StartupMisconfigPlugin(),
        ImagePullFailurePlugin(),
        ProbeFailurePlugin(),
        MemoryPressurePlugin(),
        TrafficOverloadPlugin(),
    ]
