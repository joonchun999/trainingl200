"""Persistent session state and async long-term memory services."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from weather_concierge.memory.async_memory import (
        flush_pending_memory_tasks as flush_pending_memory_tasks,
    )
    from weather_concierge.memory.async_memory import (
        schedule_async_memory_consolidation as schedule_async_memory_consolidation,
    )
    from weather_concierge.memory.session_store import (
        create_memory_service as create_memory_service,
    )
    from weather_concierge.memory.session_store import (
        create_session_service as create_session_service,
    )

_EXPORTS = {
    "create_memory_service": "weather_concierge.memory.session_store",
    "create_session_service": "weather_concierge.memory.session_store",
    "flush_pending_memory_tasks": "weather_concierge.memory.async_memory",
    "schedule_async_memory_consolidation": "weather_concierge.memory.async_memory",
}

__all__ = list(_EXPORTS)


def __getattr__(name: str) -> object:
    module_name = _EXPORTS.get(name)
    if module_name is not None:
        module = importlib.import_module(module_name)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
