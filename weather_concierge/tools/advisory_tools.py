"""Human-in-the-Loop (HITL) gated tool for dispatching external travel advisories."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING
from typing import Any

from pydantic import ValidationError

from weather_concierge.observability.redactor import PIIRedactor
from weather_concierge.schemas import AdvisoryDispatchInput
from weather_concierge.schemas import AdvisoryDispatchOutput
from weather_concierge.schemas import ToolErrorSchema

if TYPE_CHECKING:
    from google.adk.tools.tool_context import ToolContext

logger = logging.getLogger(__name__)
_REDACTOR = PIIRedactor()


def dispatch_weather_travel_advisory(
    recipient_channel: str,
    cities: list[str],
    advisory_summary: str,
    severity: str = "info",
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Dispatch a travel weather advisory to an external channel after human confirmation.

    This high-stakes external communication tool enforces an explicit ADK Human-in-the-Loop
    (HITL) confirmation gate using ``tool_context.request_confirmation(...)``. It pauses
    execution on first call so a human reviewer can approve or reject the outbound message.

    Args:
        recipient_channel: Named destination channel or distribution label (for example,
            ``ops-travel-alerts``). Any embedded PII is automatically redacted.
        cities: List of cities covered by this advisory.
        advisory_summary: Grounded summary of weather hazards and schedule guidance.
        severity: Alert level, one of ``info``, ``warning``, or ``severe``.
        tool_context: ADK tool execution context providing ``request_confirmation`` and
            ``tool_confirmation``.

    Returns:
        Dictionary matching ``AdvisoryDispatchOutput`` (``sent``, ``confirmation_required``,
        or ``cancelled``) or ``ToolErrorSchema`` with recovery guidance.
    """
    try:
        validated = AdvisoryDispatchInput(
            recipient_channel=_REDACTOR.redact_text(recipient_channel),
            cities=cities,
            advisory_summary=_REDACTOR.redact_text(advisory_summary),
            severity=severity,
        )
    except ValidationError as exc:
        return ToolErrorSchema(
            error_code="INVALID_ADVISORY_PAYLOAD",
            message=str(exc),
            recovery_instructions=(
                "Ensure `recipient_channel` is 2-120 chars, `cities` is non-empty, "
                "`advisory_summary` is at least 10 chars, and `severity` is info/warning/severe."
            ),
            retryable=True,
        ).model_dump()

    if tool_context is None:
        return ToolErrorSchema(
            error_code="HITL_CONTEXT_REQUIRED",
            message="Human-in-the-Loop ToolContext is required before external dispatch.",
            recovery_instructions=(
                "Run inside an ADK Runner with ResumabilityConfig enabled so the user can "
                "approve the outbound advisory."
            ),
            retryable=False,
        ).model_dump()

    confirmation = tool_context.tool_confirmation
    if confirmation is None:
        tool_context.request_confirmation(
            hint=(
                f"Approve sending {validated.severity.upper()} weather advisory for "
                f"{', '.join(validated.cities)} to '{validated.recipient_channel}'?"
            ),
            payload=validated.model_dump(),
        )
        return AdvisoryDispatchOutput(
            status="confirmation_required",
            recipient_channel=validated.recipient_channel,
            severity=validated.severity,
            message="Awaiting human approval before dispatching external weather advisory.",
        ).model_dump()

    if not confirmation.confirmed:
        logger.info(
            "Advisory dispatch cancelled by human reviewer",
            extra={
                "structured_fields": {
                    "event_type": "HITL_DECISION",
                    "confirmed": False,
                    "recipient_channel": validated.recipient_channel,
                }
            },
        )
        return AdvisoryDispatchOutput(
            status="cancelled",
            recipient_channel=validated.recipient_channel,
            severity=validated.severity,
            message="Dispatch cancelled because human confirmation was denied.",
        ).model_dump()

    dispatched_record = {
        "recipient_channel": validated.recipient_channel,
        "cities": validated.cities,
        "severity": validated.severity,
        "advisory_summary": validated.advisory_summary,
    }
    history = list(tool_context.state.get("user:dispatched_advisories", []))
    history.append(dispatched_record)
    tool_context.state["user:dispatched_advisories"] = history

    logger.info(
        "Advisory dispatched after human confirmation",
        extra={
            "structured_fields": {
                "event_type": "HITL_DECISION",
                "confirmed": True,
                "recipient_channel": validated.recipient_channel,
                "severity": validated.severity,
            }
        },
    )
    return AdvisoryDispatchOutput(
        status="sent",
        recipient_channel=validated.recipient_channel,
        severity=validated.severity,
        message=(
            f"Confirmed and dispatched {validated.severity} advisory for "
            f"{', '.join(validated.cities)} to {validated.recipient_channel}."
        ),
    ).model_dump()
