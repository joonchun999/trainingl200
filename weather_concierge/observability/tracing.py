"""OpenTelemetry distributed tracing setup and span context helpers."""

from __future__ import annotations

from opentelemetry import trace
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export import SpanExporter

_TRACER_NAME = "weather_concierge"
_CONFIGURED = False


def configure_tracing(
    service_name: str = "weather-concierge-adk",
    exporter: SpanExporter | None = None,
    use_simple_processor: bool = False,
) -> trace.Tracer:
    """Initialize OpenTelemetry TracerProvider and return the package tracer.

    Args:
        service_name: OpenTelemetry ``service.name`` resource attribute.
        exporter: Optional span exporter (e.g., Cloud Trace, OTLP, or InMemorySpanExporter).
        use_simple_processor: Use synchronous ``SimpleSpanProcessor`` (ideal for unit tests).

    Returns:
        Configured OpenTelemetry ``Tracer``.
    """
    global _CONFIGURED
    if exporter is not None or not _CONFIGURED:
        resource = Resource.create({"service.name": service_name})
        provider = TracerProvider(resource=resource)
        if exporter is not None:
            processor = (
                SimpleSpanProcessor(exporter)
                if use_simple_processor
                else BatchSpanProcessor(exporter)
            )
            provider.add_span_processor(processor)
        trace.set_tracer_provider(provider)
        _CONFIGURED = True
    return trace.get_tracer(_TRACER_NAME)


def get_tracer() -> trace.Tracer:
    """Return the package OpenTelemetry tracer."""
    return trace.get_tracer(_TRACER_NAME)


def get_current_trace_context() -> tuple[str | None, str | None]:
    """Return active ``(trace_id, span_id)`` formatted as hex strings, if valid."""
    span = trace.get_current_span()
    span_ctx = span.get_span_context() if span is not None else None
    if span_ctx is not None and span_ctx.is_valid:
        return (
            format(span_ctx.trace_id, "032x"),
            format(span_ctx.span_id, "016x"),
        )
    return None, None
