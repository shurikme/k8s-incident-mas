from __future__ import annotations

import logging
import re
from typing import List, Optional

import requests

from collectors.base import CollectorContext, SymptomCollector
from common.models import Symptom

logger = logging.getLogger("app-metrics-collector")


class AppMetricsCollector(SymptomCollector):
    """
    Прямое чтение Prometheus-совместимых метрик из `/metrics` endpoint
    приложения через Kubernetes Service, без зависимости от
    Prometheus-server / ServiceMonitor.

    Используется для сценария traffic_overload: приложение экспонирует
    ``http_request_duration_seconds`` (p95 latency) и ``http_error_rate``
    (доля 5xx); collector берёт последнюю строку с численным значением
    и проверяет её против порогов. При превышении — эмитит
    ``HIGH_LATENCY`` / ``HIGH_ERROR_RATE`` симптомы.

    Collector безопасен к «неподходящему» target: если Service не
    существует, endpoint не отвечает или метрик нет — возвращается
    пустой список симптомов и никаких исключений наружу не
    пробрасывается.
    """

    name = "app_metrics"

    # Формат Prometheus text exposition: `metric_name[{labels}] value [ts]`.
    # Хватаем именованную метрику с опциональными labels и первое число
    # после whitespace. Метки внутри {} разрешаются любые, включая
    # `quantile="0.95"`.
    _VALUE_RE = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")

    def __init__(
        self,
        *,
        enabled: bool,
        port: int,
        path: str,
        timeout_seconds: int,
        latency_threshold_seconds: float,
        error_rate_threshold: float,
        latency_metric: str,
        error_rate_metric: str,
    ) -> None:
        self.enabled = enabled
        self.port = int(port)
        self.path = path if path.startswith("/") else "/" + path
        self.timeout_seconds = int(timeout_seconds)
        self.latency_threshold_seconds = float(latency_threshold_seconds)
        self.error_rate_threshold = float(error_rate_threshold)
        self.latency_metric = latency_metric
        self.error_rate_metric = error_rate_metric

    def collect(self, context: CollectorContext) -> List[Symptom]:
        if not self.enabled:
            return []

        target = context.target
        # Имя Service по соглашению совпадает с именем workload (оно же
        # target.name). Если в проекте когда-то появится отдельный
        # Service с другим именем — достаточно будет передать его через
        # target.label_selector или spec.serviceName.
        service_url = (
            f"http://{target.name}.{target.namespace}.svc.cluster.local:"
            f"{self.port}{self.path}"
        )

        try:
            response = requests.get(service_url, timeout=self.timeout_seconds)
            response.raise_for_status()
            body = response.text
        except Exception as exc:  # noqa: BLE001
            logger.debug(
                "app-metrics fetch failed for %s: %s", service_url, exc,
            )
            return []

        latency_value = self._extract_metric(body, self.latency_metric)
        error_rate_value = self._extract_metric(body, self.error_rate_metric)

        object_ref = (
            f"{target.kind.lower()}/{target.namespace}/{target.name}"
        )
        symptoms: List[Symptom] = []

        if (
            latency_value is not None
            and latency_value > self.latency_threshold_seconds
        ):
            symptoms.append(
                Symptom(
                    type="HIGH_LATENCY",
                    source="app_metrics",
                    object_ref=object_ref,
                    value=latency_value,
                    details=(
                        f"{self.latency_metric}={latency_value:.4f}s exceeds "
                        f"threshold {self.latency_threshold_seconds:.4f}s"
                    ),
                )
            )

        if (
            error_rate_value is not None
            and error_rate_value > self.error_rate_threshold
        ):
            symptoms.append(
                Symptom(
                    type="HIGH_ERROR_RATE",
                    source="app_metrics",
                    object_ref=object_ref,
                    value=error_rate_value,
                    details=(
                        f"{self.error_rate_metric}={error_rate_value:.4f} "
                        f"exceeds threshold {self.error_rate_threshold:.4f}"
                    ),
                )
            )

        return symptoms

    @classmethod
    def _extract_metric(cls, body: str, metric_name: str) -> Optional[float]:
        """
        Возвращает последнее численное значение строки вида
        ``metric_name[{labels}] <number>`` из Prometheus text exposition.

        Последнее значение выбираем, потому что summary-метрика с
        quantile-лейблами для одного имени даёт несколько строк, и
        порядковая последняя строка обычно отражает самый "свежий"
        bucket / quantile. Для gauge-метрик всё равно будет одна строка.
        """
        if not body or not metric_name:
            return None

        escaped = re.escape(metric_name)
        # HELP/TYPE строки мы отсеиваем требованием, что после имени
        # сразу идёт либо пробел + число, либо `{...}` + пробел + число.
        pattern = re.compile(
            rf"^{escaped}(?:\{{[^}}]*\}})?[ \t]+([-+]?\d[\d.eE+-]*)\s*$",
            re.MULTILINE,
        )
        matches = pattern.findall(body)
        if not matches:
            return None

        for raw in reversed(matches):
            try:
                return float(raw)
            except ValueError:
                continue
        return None
