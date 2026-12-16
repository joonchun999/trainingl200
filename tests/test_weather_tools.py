"""Tests for Weather.com scraping, ADK tool schemas, guided errors, and HITL gating."""

from __future__ import annotations

import json
import unittest
from unittest import mock

from weather_concierge.tools.advisory_tools import dispatch_weather_travel_advisory
from weather_concierge.tools.weather_scraper import parse_daily_forecast_html
from weather_concierge.tools.weather_scraper import resolve_city_targets
from weather_concierge.tools.weather_tools import compare_city_weather_outlooks
from weather_concierge.tools.weather_tools import fetch_seven_day_forecast


def _make_sample_html(days_payload: list[dict]) -> str:
    inner = json.dumps({"get-daily-forecast": days_payload}, separators=(",", ":"))
    escaped = json.dumps(inner)
    return f"<html><body><script>self.__next_f.push([1,{escaped}])</script></body></html>"


class _FakeToolConfirmation:
    def __init__(self, confirmed: bool) -> None:
        self.confirmed = confirmed


class _FakeToolContext:
    def __init__(self, confirmation: _FakeToolConfirmation | None = None) -> None:
        self.state: dict = {}
        self.function_call_id = "fc_001"
        self.tool_confirmation = confirmation
        self.confirmation_requests: list[dict] = []

    def request_confirmation(self, *, hint: str | None = None, payload=None) -> None:
        self.confirmation_requests.append({"hint": hint, "payload": payload})


class WeatherToolsTest(unittest.TestCase):
    """Verify Weather.com parsing, schema validation, alphabetical order, and HITL."""

    def test_resolve_city_targets_sorts_alphabetically(self) -> None:
        targets = resolve_city_targets(["New York", "Miami", "LA", "Houston"])
        self.assertEqual(
            [t.canonical_name for t in targets],
            ["Houston, TX", "Los Angeles (LA), CA", "Miami, FL", "New York, NY"],
        )

    def test_parse_handles_evening_rollover(self) -> None:
        html = _make_sample_html(
            [
                {
                    "validTimeLocal": "2026-12-16T07:00:00-0500",
                    "dayOfWeek": "Wednesday",
                    "temperatureMax": "$undefined",
                    "calendarDayTemperatureMax": 72,
                    "temperatureMin": 66,
                    "daypart": [
                        "$undefined",
                        {
                            "daypartName": "Tonight",
                            "wxPhraseLong": "Thundershowers",
                            "precipChance": 60,
                            "windSpeed": 14,
                            "windDirectionCardinal": "NE",
                        },
                    ],
                }
            ]
        )
        parsed = parse_daily_forecast_html(html, days=1)
        self.assertEqual(parsed[0]["high_f"], 72)
        self.assertEqual(parsed[0]["low_f"], 66)
        self.assertEqual(parsed[0]["conditions"], "Thundershowers")
        self.assertEqual(parsed[0]["wind"], "14 mph NE")

    def test_fetch_and_compare_tools_preserve_alphabetical_order(self) -> None:
        sample_html = _make_sample_html(
            [
                {
                    "validTimeLocal": "2026-12-16T07:00:00-0600",
                    "dayOfWeek": "Wednesday",
                    "temperatureMax": 74,
                    "temperatureMin": 55,
                    "daypart": [
                        {
                            "daypartName": "Today",
                            "wxPhraseLong": "Sunny",
                            "precipChance": 10,
                            "windSpeed": 8,
                            "windDirectionCardinal": "S",
                        },
                        {
                            "daypartName": "Tonight",
                            "wxPhraseLong": "Clear",
                            "precipChance": 5,
                            "windSpeed": 4,
                            "windDirectionCardinal": "S",
                        },
                    ],
                }
            ]
        )
        ctx = _FakeToolContext()
        with mock.patch(
            "weather_concierge.tools.weather_tools.fetch_weather_html",
            return_value=sample_html,
        ):
            batch = fetch_seven_day_forecast(
                cities=["New York", "Miami", "LA", "Houston"],
                days=1,
                tool_context=ctx,
            )
        self.assertEqual(batch["status"], "ok")
        self.assertEqual(
            [c["city"] for c in batch["cities"]],
            ["Houston, TX", "Los Angeles (LA), CA", "Miami, FL", "New York, NY"],
        )

        comparison = compare_city_weather_outlooks(tool_context=ctx)
        self.assertEqual(comparison["status"], "ok")
        self.assertEqual(len(comparison["summaries"]), 4)
        self.assertEqual(comparison["summaries"][0]["risk_level"], "low")

    def test_guided_error_returned_for_invalid_inputs(self) -> None:
        bad_city = fetch_seven_day_forecast(cities=["Atlantis"], days=7)
        self.assertEqual(bad_city["status"], "error")
        self.assertEqual(bad_city["error_code"], "INVALID_FORECAST_PARAMETERS")
        self.assertIn("Houston", bad_city["recovery_instructions"])

        missing_state = compare_city_weather_outlooks(tool_context=_FakeToolContext())
        self.assertEqual(missing_state["status"], "error")
        self.assertEqual(missing_state["error_code"], "MISSING_FORECAST_DATA")

    def test_advisory_dispatch_enforces_hitl_confirmation(self) -> None:
        ctx_initial = _FakeToolContext(confirmation=None)
        paused = dispatch_weather_travel_advisory(
            recipient_channel="ops-travel-alerts",
            cities=["Miami, FL"],
            advisory_summary="Heavy thunderstorms expected across Miami tomorrow.",
            severity="warning",
            tool_context=ctx_initial,
        )
        self.assertEqual(paused["status"], "confirmation_required")
        self.assertEqual(len(ctx_initial.confirmation_requests), 1)

        ctx_denied = _FakeToolContext(confirmation=_FakeToolConfirmation(False))
        denied = dispatch_weather_travel_advisory(
            recipient_channel="ops-travel-alerts",
            cities=["Miami, FL"],
            advisory_summary="Heavy thunderstorms expected across Miami tomorrow.",
            severity="warning",
            tool_context=ctx_denied,
        )
        self.assertEqual(denied["status"], "cancelled")

        ctx_approved = _FakeToolContext(confirmation=_FakeToolConfirmation(True))
        sent = dispatch_weather_travel_advisory(
            recipient_channel="ops-travel-alerts",
            cities=["Miami, FL"],
            advisory_summary="Heavy thunderstorms expected across Miami tomorrow.",
            severity="warning",
            tool_context=ctx_approved,
        )
        self.assertEqual(sent["status"], "sent")
        self.assertEqual(len(ctx_approved.state["user:dispatched_advisories"]), 1)


if __name__ == "__main__":
    unittest.main()
