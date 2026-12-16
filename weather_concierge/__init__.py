"""Weather Concierge ADK package exposing ``app`` and ``root_agent`` for ``adk`` CLI."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from weather_concierge.agent import app as app
    from weather_concierge.agent import build_agent_app as build_agent_app
    from weather_concierge.agent import root_agent as root_agent

__all__ = ["app", "build_agent_app", "root_agent"]


def __getattr__(name: str) -> object:
    if name in __all__:
        module = importlib.import_module("weather_concierge.agent")
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
