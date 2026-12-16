"""Observability helpers: structured JSON logging, PII redaction, and OpenTelemetry tracing."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from weather_concierge.observability.logging_utils import (
        configure_structured_logging as configure_structured_logging,
    )
    from weather_concierge.observability.logging_utils import log_intent as log_intent
    from weather_concierge.observability.logging_utils import log_outcome as log_outcome
    from weather_concierge.observability.redactor import PIIRedactor as PIIRedactor
    from weather_concierge.observability.tracing import (
        configure_tracing as configure_tracing,
    )
    from weather_concierge.observability.tracing import (
        get_current_trace_context as get_current_trace_context,
    )
    from weather_concierge.observability.tracing import get_tracer as get_tracer

_EXPORTS = {
    "PIIRedactor": "weather_concierge.observability.redactor",
    "configure_structured_logging": "weather_concierge.observability.logging_utils",
    "log_intent": "weather_concierge.observability.logging_utils",
    "log_outcome": "weather_concierge.observability.logging_utils",
    "configure_tracing": "weather_concierge.observability.tracing",
    "get_current_trace_context": "weather_concierge.observability.tracing",
    "get_tracer": "weather_concierge.observability.tracing",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> object:
    module_name = _EXPORTS.get(name)
    if module_name is not None:
        module = importlib.import_module(module_name)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
