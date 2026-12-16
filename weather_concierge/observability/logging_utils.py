"""Structured JSON logging with trace correlation, PII redaction, and Intent/Outcome records."""

from __future__ import annotations

from datetime import datetime
from datetime import timezone
import json
import logging
import sys
from typing import Any

from weather_concierge.observability.redactor import PIIRedactor
from weather_concierge.observability.tracing import get_current_trace_context


class JsonLogFormatter(logging.Formatter):
    """Formats Python log records as single-line JSON with OTel trace IDs and PII scrubbing."""

    def __init__(self, redactor: PIIRedactor | None = None) -> None:
        super().__init__()
        self._redactor = redactor or PIIRedactor()

    def format(self, record: logging.LogRecord) -> str:
        """Serialize a log record into a scrubbed JSON line."""
        trace_id, span_id = get_current_trace_context()
        payload: dict[str, Any] = {
            "timestamp": datetime.fromtimestamp(record.created, tz=timezone.utc).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": self._redactor.redact_text(record.getMessage()),
        }
        if trace_id:
            payload["trace_id"] = trace_id
        if span_id:
            payload["span_id"] = span_id

        extra_fields = getattr(record, "structured_fields", None)
        if isinstance(extra_fields, dict):
            payload.update(self._redactor.redact_value(extra_fields))

        if record.exc_info:
            payload["exception"] = self._redactor.redact_text(
                self.formatException(record.exc_info)
            )
        return json.dumps(payload, default=str)


def configure_structured_logging(
    level: int = logging.INFO,
    redactor: PIIRedactor | None = None,
    stream: Any | None = None,
) -> logging.Logger:
    """Configure root structured JSON logging for the Weather Concierge service."""
    root_logger = logging.getLogger("weather_concierge")
    root_logger.setLevel(level)
    root_logger.handlers.clear()

    handler = logging.StreamHandler(stream or sys.stderr)
    handler.setFormatter(JsonLogFormatter(redactor=redactor))
    root_logger.addHandler(handler)
    root_logger.propagate = False
    return root_logger


def log_intent(
    logger: logging.Logger,
    *,
    actor: str,
    action: str,
    intended_args: dict[str, Any],
    correlation_id: str | None = None,
) -> None:
    """Log the agent's explicit intent prior to tool or action execution."""
    logger.info(
        "agent_intent",
        extra={
            "structured_fields": {
                "event_type": "INTENT",
                "actor": actor,
                "action": action,
                "correlation_id": correlation_id,
                "intended_args": intended_args,
            }
        },
    )


def log_outcome(
    logger: logging.Logger,
    *,
    actor: str,
    action: str,
    status: str,
    duration_ms: float,
    outcome_summary: dict[str, Any],
    correlation_id: str | None = None,
) -> None:
    """Log the observed outcome after tool or action execution completes."""
    log_fn = logger.warning if status != "ok" else logger.info
    log_fn(
        "agent_outcome",
        extra={
            "structured_fields": {
                "event_type": "OUTCOME",
                "actor": actor,
                "action": action,
                "status": status,
                "duration_ms": round(duration_ms, 2),
                "correlation_id": correlation_id,
                "outcome": outcome_summary,
            }
        },
    )
