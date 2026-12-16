"""Strict Pydantic JSON schemas constraining tool inputs, outputs, and agent responses."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel
from pydantic import ConfigDict
from pydantic import Field


class StrictSchema(BaseModel):
    """Base schema rejecting undeclared keys for deterministic JSON contracts."""

    model_config = ConfigDict(extra="forbid")


class ForecastQueryInput(StrictSchema):
    """Input schema for retrieving Weather.com multi-day city forecasts."""

    cities: list[str] = Field(
        default_factory=lambda: ["Houston", "LA", "New York", "Miami"],
        min_length=1,
        max_length=10,
        description=(
            "List of city names or aliases (supported: Houston, LA/Los Angeles, "
            "Miami, New York/NYC). Output is always sorted alphabetically."
        ),
    )
    days: int = Field(
        default=7,
        ge=1,
        le=15,
        description="Number of forecast days to retrieve (1 to 15; default 7).",
    )


class DailyForecastSchema(StrictSchema):
    """Normalized daily forecast record from Weather.com."""

    date: str = Field(..., description="ISO date YYYY-MM-DD in city local time.")
    day_of_week: str = Field(..., description="Weekday name.")
    period_label: str = Field(..., description="Active Weather.com daypart label.")
    high_f: int | None = Field(default=None, description="Daytime high in Fahrenheit.")
    low_f: int | None = Field(default=None, description="Overnight low in Fahrenheit.")
    conditions: str = Field(..., description="Primary weather condition summary.")
    precip_chance_pct: int | None = Field(
        default=None, ge=0, le=100, description="Precipitation probability percent."
    )
    wind: str = Field(..., description="Wind speed and cardinal direction.")
    overnight_conditions: str = Field(..., description="Overnight condition summary.")
    overnight_precip_pct: int | None = Field(
        default=None, ge=0, le=100, description="Overnight precipitation percent."
    )


class CityForecastSchema(StrictSchema):
    """Weather.com multi-day forecast for one city."""

    city: str = Field(..., description="Canonical display name, sorted alphabetically.")
    url: str = Field(..., description="Canonical Weather.com 10-day forecast URL.")
    forecast: list[DailyForecastSchema] = Field(
        ..., description="Ordered daily forecast records."
    )


class ForecastBatchOutput(StrictSchema):
    """Structured tool response containing alphabetically ordered city forecasts."""

    status: Literal["ok"] = "ok"
    source: str = "weather.com"
    ordered_by: Literal["alphabetical"] = "alphabetical"
    days_requested: int
    cities: list[CityForecastSchema]


class CityComparisonInput(StrictSchema):
    """Input schema for analyzing weather risk and travel suitability across cities."""

    city_forecasts: list[CityForecastSchema] = Field(
        ...,
        min_length=1,
        description="Normalized forecast records returned by fetch_seven_day_forecast.",
    )
    rain_alert_threshold_pct: int = Field(
        default=40,
        ge=0,
        le=100,
        description="Precipitation probability threshold flagging wet-weather risk.",
    )


class CityRiskSummary(StrictSchema):
    """Computed weather summary metrics for a single city."""

    city: str
    avg_high_f: float | None
    min_low_f: int | None
    max_precip_chance_pct: int
    rainy_days: list[str]
    risk_level: Literal["low", "moderate", "high"]


class CityComparisonOutput(StrictSchema):
    """Structured multi-city comparison output sorted alphabetically."""

    status: Literal["ok"] = "ok"
    ordered_by: Literal["alphabetical"] = "alphabetical"
    summaries: list[CityRiskSummary]
    mildest_city: str | None


class AdvisoryDispatchInput(StrictSchema):
    """Input schema for high-stakes external weather travel advisory dispatch."""

    recipient_channel: str = Field(
        ...,
        min_length=2,
        max_length=120,
        description="Target notification channel or label (no raw PII).",
    )
    cities: list[str] = Field(
        ...,
        min_length=1,
        description="Cities covered by the travel advisory.",
    )
    advisory_summary: str = Field(
        ...,
        min_length=10,
        max_length=1000,
        description="Concise weather advisory summary grounded in Weather.com data.",
    )
    severity: Literal["info", "warning", "severe"] = Field(
        default="info",
        description="Advisory severity level.",
    )


class AdvisoryDispatchOutput(StrictSchema):
    """Structured result returned after HITL confirmation and advisory dispatch."""

    status: Literal["sent", "confirmation_required", "cancelled"]
    recipient_channel: str
    severity: Literal["info", "warning", "severe"]
    message: str


class ToolErrorSchema(StrictSchema):
    """Guided error response instructing the LLM how to recover safely."""

    status: Literal["error"] = "error"
    error_code: str
    message: str
    recovery_instructions: str
    retryable: bool = True


class TravelItineraryOutput(StrictSchema):
    """Final structured synthesis produced by the itinerary planning agent."""

    ordered_cities: list[str] = Field(
        ..., description="Cities ordered strictly alphabetically."
    )
    executive_summary: str = Field(
        ..., description="Concise cross-city weather and travel takeaway."
    )
    city_highlights: list[CityRiskSummary] = Field(
        ..., description="Per-city metrics in alphabetical order."
    )
    packing_recommendations: list[str] = Field(
        ..., description="Actionable clothing and travel readiness guidance."
    )
