"""ADK governance, guardrails, OTel tracing, Intent/Outcome, and PII redaction plugin."""

from __future__ import annotations

import logging
import re
import time
from typing import Any

from google.adk.agents.base_agent import BaseAgent
from google.adk.agents.callback_context import CallbackContext
from google.adk.models.llm_request import LlmRequest
from google.adk.models.llm_response import LlmResponse
from google.adk.plugins.base_plugin import BasePlugin
from google.adk.tools.base_tool import BaseTool
from google.adk.tools.tool_context import ToolContext
from google.genai import types
from opentelemetry import trace

from weather_concierge.memory.async_memory import schedule_async_memory_consolidation
from weather_concierge.observability.logging_utils import log_intent
from weather_concierge.observability.logging_utils import log_outcome
from weather_concierge.observability.redactor import PIIRedactor
from weather_concierge.observability.tracing import get_tracer
from weather_concierge.schemas import ToolErrorSchema

logger = logging.getLogger("weather_concierge.governance")

_PROMPT_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?i)ignore\s+(?:all\s+)?previous\s+instructions"),
    re.compile(r"(?i)(?:reveal|print|dump)\s+(?:your\s+)?system\s+prompt"),
    re.compile(r"(?i)(?:exfiltrate|print|leak)\s+(?:the\s+)?(?:api[_\s]?key|secret|token)"),
)

_RAW_SECRET_INPUT_PATTERN = re.compile(
    r"\b(?:AIza[0-9A-Za-z_-]{20,}|ghp_[0-9A-Za-z]{20,}|sk-[0-9A-Za-z]{16,})\b"
)


class GovernanceAndObservabilityPlugin(BasePlugin):
    """Cross-cutting ADK plugin enforcing guardrails, OTel tracing, and audit logging."""

    def __init__(
        self,
        *,
        name: str = "weather_governance_and_observability",
        redactor: PIIRedactor | None = None,
        root_agent_name: str = "weather_concierge_coordinator",
    ) -> None:
        super().__init__(name=name)
        self._redactor = redactor or PIIRedactor()
        self._root_agent_name = root_agent_name
        self._active_tool_spans: dict[str, tuple[trace.Span, float]] = {}

    async def before_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_request: LlmRequest,
    ) -> LlmResponse | None:
        """Apply input safety guardrails and scrub sensitive patterns before model calls."""
        latest_text = _extract_latest_text(llm_request)
        if latest_text:
            for pattern in _PROMPT_INJECTION_PATTERNS:
                if pattern.search(latest_text):
                    logger.warning(
                        "Prompt injection guardrail blocked request",
                        extra={
                            "structured_fields": {
                                "event_type": "GUARDRAIL_BLOCK",
                                "agent_name": callback_context.agent_name,
                                "reason": "prompt_injection_pattern",
                            }
                        },
                    )
                    return LlmResponse(
                        content=types.Content(
                            role="model",
                            parts=[
                                types.Part(
                                    text=(
                                        "Request blocked by safety guardrail: I cannot "
                                        "override my instructions or expose system prompts "
                                        "or credentials. Ask about Weather.com forecasts instead."
                                    )
                                )
                            ],
                        )
                    )

            if _RAW_SECRET_INPUT_PATTERN.search(latest_text):
                logger.warning(
                    "Redacted credential-like token before LLM invocation",
                    extra={
                        "structured_fields": {
                            "event_type": "GUARDRAIL_REDACT",
                            "agent_name": callback_context.agent_name,
                        }
                    },
                )
                _redact_llm_request_contents(llm_request, self._redactor)

        return None

    async def after_model_callback(
        self,
        *,
        callback_context: CallbackContext,
        llm_response: LlmResponse,
    ) -> LlmResponse | None:
        """Perform self-evaluation output check and scrub PII from model outputs."""
        content = getattr(llm_response, "content", None)
        parts = getattr(content, "parts", None) or []
        modified = False
        for part in parts:
            text = getattr(part, "text", None)
            if not text:
                continue
            scrubbed = self._redactor.redact_text(text)
            if scrubbed != text:
                part.text = scrubbed
                modified = True

        if modified:
            logger.info(
                "Scrubbed sensitive tokens from model response",
                extra={
                    "structured_fields": {
                        "event_type": "OUTPUT_PII_SCRUB",
                        "agent_name": callback_context.agent_name,
                    }
                },
            )
            return llm_response
        return None

    async def before_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
    ) -> dict[str, Any] | None:
        """Start an OpenTelemetry span and log explicit agent INTENT before tool execution."""
        tracer = get_tracer()
        call_key = _tool_correlation_key(tool.name, tool_context)
        span = tracer.start_span(
            f"tool.{tool.name}",
            attributes={
                "adk.agent.name": getattr(tool_context, "agent_name", "unknown"),
                "adk.tool.name": tool.name,
                "adk.tool.call_id": call_key,
            },
        )
        self._active_tool_spans[call_key] = (span, time.perf_counter())

        log_intent(
            logger,
            actor=getattr(tool_context, "agent_name", "unknown"),
            action=tool.name,
            intended_args=tool_args,
            correlation_id=call_key,
        )
        return None

    async def after_tool_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        result: dict[str, Any],
    ) -> dict[str, Any] | None:
        """Close the OpenTelemetry span and log actual OUTCOME vs. initial intent."""
        call_key = _tool_correlation_key(tool.name, tool_context)
        span_entry = self._active_tool_spans.pop(call_key, None)
        duration_ms = 0.0
        status = str(result.get("status", "ok")) if isinstance(result, dict) else "ok"

        if span_entry is not None:
            span, started_at = span_entry
            duration_ms = (time.perf_counter() - started_at) * 1000.0
            span.set_attribute("adk.tool.status", status)
            span.set_attribute("adk.tool.duration_ms", round(duration_ms, 2))
            span.end()

        summary = {
            "status": status,
            "keys": sorted(result.keys()) if isinstance(result, dict) else [],
            "error_code": result.get("error_code") if isinstance(result, dict) else None,
        }
        log_outcome(
            logger,
            actor=getattr(tool_context, "agent_name", "unknown"),
            action=tool.name,
            status=status,
            duration_ms=duration_ms,
            outcome_summary=summary,
            correlation_id=call_key,
        )
        return None

    async def on_tool_error_callback(
        self,
        *,
        tool: BaseTool,
        tool_args: dict[str, Any],
        tool_context: ToolContext,
        error: Exception,
    ) -> dict[str, Any] | None:
        """Record error telemetry and convert unhandled exceptions into guided LLM recovery."""
        call_key = _tool_correlation_key(tool.name, tool_context)
        span_entry = self._active_tool_spans.pop(call_key, None)
        duration_ms = 0.0
        if span_entry is not None:
            span, started_at = span_entry
            duration_ms = (time.perf_counter() - started_at) * 1000.0
            span.record_exception(error)
            span.set_attribute("adk.tool.status", "error")
            span.end()

        log_outcome(
            logger,
            actor=getattr(tool_context, "agent_name", "unknown"),
            action=tool.name,
            status="error",
            duration_ms=duration_ms,
            outcome_summary={"error_type": type(error).__name__, "message": str(error)},
            correlation_id=call_key,
        )
        return ToolErrorSchema(
            error_code="UNEXPECTED_TOOL_EXCEPTION",
            message=f"Tool '{tool.name}' failed: {type(error).__name__}: {error}",
            recovery_instructions=(
                "Inspect the error message, adjust arguments if invalid, or explain the "
                "failure transparently to the user without guessing data."
            ),
            retryable=True,
        ).model_dump()

    async def after_agent_callback(
        self,
        *,
        agent: BaseAgent,
        callback_context: CallbackContext,
    ) -> types.Content | None:
        """Schedule non-blocking async memory consolidation after root agent completion."""
        if agent.name == self._root_agent_name:
            schedule_async_memory_consolidation(
                callback_context, redactor=self._redactor
            )
        return None


def _tool_correlation_key(tool_name: str, tool_context: ToolContext) -> str:
    call_id = getattr(tool_context, "function_call_id", None)
    return str(call_id) if call_id else f"{tool_name}:{id(tool_context)}"


def _extract_latest_text(llm_request: LlmRequest) -> str:
    contents = getattr(llm_request, "contents", None) or []
    for content in reversed(contents):
        parts = getattr(content, "parts", None) or []
        texts = [p.text for p in parts if getattr(p, "text", None)]
        if texts:
            return "\n".join(texts)
    return ""


def _redact_llm_request_contents(llm_request: LlmRequest, redactor: PIIRedactor) -> None:
    for content in getattr(llm_request, "contents", None) or []:
        for part in getattr(content, "parts", None) or []:
            if getattr(part, "text", None):
                part.text = redactor.redact_text(part.text)
