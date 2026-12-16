"""ADK tools for Weather.com retrieval, multi-city risk analysis, and memory recall."""

from __future__ import annotations

from typing import TYPE_CHECKING
from typing import Any
import urllib.error

from pydantic import ValidationError

from weather_concierge.schemas import CityComparisonInput
from weather_concierge.schemas import CityComparisonOutput
from weather_concierge.schemas import CityForecastSchema
from weather_concierge.schemas import CityRiskSummary
from weather_concierge.schemas import DailyForecastSchema
from weather_concierge.schemas import ForecastBatchOutput
from weather_concierge.schemas import ForecastQueryInput
from weather_concierge.schemas import ToolErrorSchema
from weather_concierge.tools.weather_scraper import fetch_weather_html
from weather_concierge.tools.weather_scraper import parse_daily_forecast_html
from weather_concierge.tools.weather_scraper import resolve_city_targets

if TYPE_CHECKING:
    from google.adk.tools.tool_context import ToolContext


def _guided_error(
    *,
    error_code: str,
    message: str,
    recovery_instructions: str,
    retryable: bool = True,
) -> dict[str, Any]:
    """Build a structured guided error response so the LLM can self-correct."""
    return ToolErrorSchema(
        error_code=error_code,
        message=message,
        recovery_instructions=recovery_instructions,
        retryable=retryable,
    ).model_dump()


def fetch_seven_day_forecast(
    cities: list[str] | None = None,
    days: int = 7,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Fetch live multi-day weather forecasts from weather.com sorted alphabetically by city.

    Validates city aliases and day bounds against strict Pydantic schemas, downloads the
    canonical Weather.com 10-day forecast page for each city, normalizes daytime highs and
    overnight lows (handling evening daypart rollovers), and returns an alphabetically ordered
    JSON payload. Also saves the validated payload into ``state['latest_forecast_batch']``.

    Args:
        cities: List of city names or aliases to query. Supported cities are ``Houston``,
            ``LA`` (or ``Los Angeles``), ``Miami``, and ``New York`` (or ``NYC``).
            Defaults to all four cities when omitted.
        days: Number of forecast days to return per city, between 1 and 15 inclusive.
            Defaults to 7.
        tool_context: ADK tool execution context injected automatically by the framework.

    Returns:
        Dictionary matching ``ForecastBatchOutput`` (``status="ok"``, ``ordered_by="alphabetical"``,
        and ``cities`` list), or ``ToolErrorSchema`` with ``recovery_instructions`` on failure.
    """
    try:
        query = ForecastQueryInput(
            cities=cities or ["Houston", "LA", "New York", "Miami"],
            days=days,
        )
        targets = resolve_city_targets(query.cities)
    except (ValidationError, ValueError) as exc:
        return _guided_error(
            error_code="INVALID_FORECAST_PARAMETERS",
            message=str(exc),
            recovery_instructions=(
                "Re-call `fetch_seven_day_forecast` with `days` between 1 and 15 and "
                "cities chosen from: Houston, LA (Los Angeles), Miami, New York."
            ),
            retryable=True,
        )

    city_schemas: list[CityForecastSchema] = []
    for target in targets:
        try:
            html = fetch_weather_html(target.url)
            raw_days = parse_daily_forecast_html(html, days=query.days)
            day_models = [DailyForecastSchema(**day) for day in raw_days]
            city_schemas.append(
                CityForecastSchema(
                    city=target.canonical_name,
                    url=target.url,
                    forecast=day_models,
                )
            )
        except urllib.error.URLError as exc:
            return _guided_error(
                error_code="WEATHER_COM_NETWORK_ERROR",
                message=f"Network error fetching {target.canonical_name}: {exc}",
                recovery_instructions=(
                    "Weather.com could not be reached transiently. Retry once, or inform "
                    "the user that live retrieval from weather.com failed without inventing values."
                ),
                retryable=True,
            )
        except (ValueError, ValidationError) as exc:
            return _guided_error(
                error_code="WEATHER_COM_PARSE_ERROR",
                message=f"Failed parsing forecast payload for {target.canonical_name}: {exc}",
                recovery_instructions=(
                    "Weather.com page format changed or returned incomplete data. "
                    "Report the parsing failure transparently; do not fabricate temperatures."
                ),
                retryable=False,
            )

    batch = ForecastBatchOutput(
        days_requested=query.days,
        cities=city_schemas,
    )
    payload = batch.model_dump()
    if tool_context is not None:
        tool_context.state["latest_forecast_batch"] = payload
        tool_context.state["temp:last_fetched_cities"] = [c.city for c in city_schemas]
    return payload


def compare_city_weather_outlooks(
    city_forecasts: list[dict[str, Any]] | None = None,
    rain_alert_threshold_pct: int = 40,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Compare multi-day Weather.com outlooks across cities and compute travel risk levels.

    Evaluates average highs, coldest lows, peak precipitation chances, and rainy dates per
    city while keeping cities strictly in alphabetical order. If ``city_forecasts`` is omitted,
    automatically reads ``state['latest_forecast_batch']['cities']`` from ADK session state.

    Args:
        city_forecasts: Optional list of normalized city forecast dictionaries produced by
            ``fetch_seven_day_forecast``. When omitted, loaded from session state.
        rain_alert_threshold_pct: Percentage threshold (0 to 100, default 40) above which
            a day is flagged as a rainy travel day.
        tool_context: ADK tool execution context injected automatically by the framework.

    Returns:
        Dictionary matching ``CityComparisonOutput`` on success, or ``ToolErrorSchema`` with
        actionable ``recovery_instructions`` if input data is missing or invalid.
    """
    source_forecasts = city_forecasts
    if source_forecasts is None and tool_context is not None:
        batch = tool_context.state.get("latest_forecast_batch")
        if isinstance(batch, dict):
            source_forecasts = batch.get("cities")

    if not source_forecasts:
        return _guided_error(
            error_code="MISSING_FORECAST_DATA",
            message="No city forecast records were provided or found in session state.",
            recovery_instructions=(
                "Invoke `fetch_seven_day_forecast` first to populate weather.com data, "
                "then pass `cities` or re-run `compare_city_weather_outlooks`."
            ),
            retryable=True,
        )

    try:
        validated = CityComparisonInput(
            city_forecasts=source_forecasts,
            rain_alert_threshold_pct=rain_alert_threshold_pct,
        )
    except ValidationError as exc:
        return _guided_error(
            error_code="INVALID_COMPARISON_INPUT",
            message=str(exc),
            recovery_instructions=(
                "Pass the exact `cities` list from `fetch_seven_day_forecast` and ensure "
                "`rain_alert_threshold_pct` is between 0 and 100."
            ),
            retryable=True,
        )

    ordered = sorted(validated.city_forecasts, key=lambda c: c.city.casefold())
    summaries: list[CityRiskSummary] = []
    mildest_city: str | None = None
    best_mild_score = float("inf")

    for city_item in ordered:
        highs = [d.high_f for d in city_item.forecast if d.high_f is not None]
        lows = [d.low_f for d in city_item.forecast if d.low_f is not None]
        precip_vals = [
            max(d.precip_chance_pct or 0, d.overnight_precip_pct or 0)
            for d in city_item.forecast
        ]
        rainy_days = [
            d.date
            for d in city_item.forecast
            if max(d.precip_chance_pct or 0, d.overnight_precip_pct or 0)
            >= validated.rain_alert_threshold_pct
        ]
        max_precip = max(precip_vals) if precip_vals else 0
        avg_high = round(sum(highs) / len(highs), 1) if highs else None
        min_low = min(lows) if lows else None

        if max_precip >= 70 or len(rainy_days) >= 3:
            risk_level = "high"
        elif max_precip >= validated.rain_alert_threshold_pct or rainy_days:
            risk_level = "moderate"
        else:
            risk_level = "low"

        if avg_high is not None:
            mild_distance = abs(avg_high - 72.0) + (len(rainy_days) * 5.0)
            if mild_distance < best_mild_score:
                best_mild_score = mild_distance
                mildest_city = city_item.city

        summaries.append(
            CityRiskSummary(
                city=city_item.city,
                avg_high_f=avg_high,
                min_low_f=min_low,
                max_precip_chance_pct=max_precip,
                rainy_days=rainy_days,
                risk_level=risk_level,
            )
        )

    output = CityComparisonOutput(summaries=summaries, mildest_city=mildest_city)
    result = output.model_dump()
    if tool_context is not None:
        tool_context.state["latest_risk_comparison"] = result
    return result


async def recall_user_travel_preferences(
    query: str,
    tool_context: ToolContext | None = None,
) -> dict[str, Any]:
    """Search persistent ADK MemoryService for prior user travel and city preferences.

    Queries long-term cross-session memory for stored temperature unit preferences,
    frequent travel destinations, or packing constraints. Returns an empty memory list
    with guidance if no memory service is attached.

    Args:
        query: Natural-language search query describing preferences to retrieve
            (for example, ``preferred cities or rain sensitivity``).
        tool_context: ADK tool execution context injected automatically by the framework.

    Returns:
        Dictionary containing ``status``, ``memories`` list, and query metadata.
    """
    if not query or not query.strip():
        return _guided_error(
            error_code="EMPTY_MEMORY_QUERY",
            message="Memory search query cannot be empty.",
            recovery_instructions="Provide a descriptive query such as 'preferred travel cities'.",
            retryable=True,
        )

    if tool_context is None:
        return {
            "status": "ok",
            "memories": [],
            "note": "No active ADK ToolContext; proceeding with default preferences.",
        }

    try:
        search_response = await tool_context.search_memory(query.strip())
        memories = []
        for entry in getattr(search_response, "memories", []) or []:
            content = getattr(entry, "content", None)
            parts = getattr(content, "parts", None) or []
            text_snippets = [p.text for p in parts if getattr(p, "text", None)]
            if text_snippets:
                memories.append(" ".join(text_snippets))
        return {
            "status": "ok",
            "query": query.strip(),
            "memories": memories,
        }
    except ValueError as exc:
        return _guided_error(
            error_code="MEMORY_SERVICE_UNAVAILABLE",
            message=str(exc),
            recovery_instructions=(
                "Continue answering the weather request using session state; long-term "
                "memory service is optional for single-session queries."
            ),
            retryable=False,
        )
