"""Background async memory consolidation and PII scrubbing before storage."""

from __future__ import annotations

import asyncio
import copy
import logging
from typing import Any

from weather_concierge.observability.redactor import PIIRedactor

logger = logging.getLogger(__name__)

# Strong references prevent background tasks from being garbage-collected early.
_BACKGROUND_MEMORY_TASKS: set[asyncio.Task[Any]] = set()


def _redact_session_events_copy(session: Any, redactor: PIIRedactor) -> Any:
    """Create a shallow-safe redacted copy of session events prior to memory storage."""
    sanitized_session = copy.copy(session)
    events = list(getattr(session, "events", []) or [])
    cleaned_events = []
    for event in events:
        event_copy = copy.copy(event)
        content = getattr(event, "content", None)
        if content is not None and getattr(content, "parts", None):
            content_copy = copy.copy(content)
            new_parts = []
            for part in content.parts:
                part_copy = copy.copy(part)
                if getattr(part, "text", None):
                    part_copy.text = redactor.redact_text(part.text)
                new_parts.append(part_copy)
            content_copy.parts = new_parts
            event_copy.content = content_copy
        cleaned_events.append(event_copy)
    sanitized_session.events = cleaned_events
    return sanitized_session


async def _consolidate_session_async(
    *,
    memory_service: Any,
    session: Any,
    redactor: PIIRedactor,
) -> None:
    """Run PII redaction and persist session memories asynchronously."""
    try:
        sanitized = _redact_session_events_copy(session, redactor)
        await memory_service.add_session_to_memory(sanitized)
        logger.info(
            "Async memory consolidation completed",
            extra={
                "structured_fields": {
                    "event_type": "ASYNC_MEMORY_CONSOLIDATION",
                    "session_id": getattr(session, "id", None),
                    "event_count": len(getattr(sanitized, "events", []) or []),
                }
            },
        )
    except Exception as exc:
        logger.warning(
            "Async memory consolidation failed: %s",
            exc,
            extra={
                "structured_fields": {
                    "event_type": "ASYNC_MEMORY_ERROR",
                    "session_id": getattr(session, "id", None),
                }
            },
        )


def schedule_async_memory_consolidation(
    callback_context: Any,
    *,
    redactor: PIIRedactor | None = None,
) -> asyncio.Task[Any] | None:
    """Schedule non-blocking background memory extraction after an agent turn.

    Avoids blocking the user response while consolidating long-term session memories.
    """
    invocation_ctx = getattr(callback_context, "_invocation_context", None)
    memory_service = getattr(invocation_ctx, "memory_service", None)
    session = getattr(invocation_ctx, "session", None)
    if memory_service is None or session is None:
        return None

    active_redactor = redactor or PIIRedactor()
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None

    task = loop.create_task(
        _consolidate_session_async(
            memory_service=memory_service,
            session=session,
            redactor=active_redactor,
        )
    )
    _BACKGROUND_MEMORY_TASKS.add(task)
    task.add_done_callback(_BACKGROUND_MEMORY_TASKS.discard)
    return task


async def flush_pending_memory_tasks() -> None:
    """Await all scheduled background memory consolidation tasks (used during shutdown/tests)."""
    if not _BACKGROUND_MEMORY_TASKS:
        return
    pending = list(_BACKGROUND_MEMORY_TASKS)
    await asyncio.gather(*pending, return_exceptions=True)
