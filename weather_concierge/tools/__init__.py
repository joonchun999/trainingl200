"""ADK tool exports for Weather.com retrieval, comparison, memory recall, and HITL advisories."""

from __future__ import annotations

import importlib
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from weather_concierge.tools.advisory_tools import (
        dispatch_weather_travel_advisory as dispatch_weather_travel_advisory,
    )
    from weather_concierge.tools.weather_tools import (
        compare_city_weather_outlooks as compare_city_weather_outlooks,
    )
    from weather_concierge.tools.weather_tools import (
        fetch_seven_day_forecast as fetch_seven_day_forecast,
    )
    from weather_concierge.tools.weather_tools import (
        recall_user_travel_preferences as recall_user_travel_preferences,
    )

_TOOL_MODULES = {
    "compare_city_weather_outlooks": "weather_concierge.tools.weather_tools",
    "fetch_seven_day_forecast": "weather_concierge.tools.weather_tools",
    "recall_user_travel_preferences": "weather_concierge.tools.weather_tools",
    "dispatch_weather_travel_advisory": "weather_concierge.tools.advisory_tools",
}

__all__ = list(_TOOL_MODULES)


def __getattr__(name: str) -> object:
    module_name = _TOOL_MODULES.get(name)
    if module_name is not None:
        module = importlib.import_module(module_name)
        return getattr(module, name)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
