1. weather_forecast.py (local copy)
python
"""Fetch and display 7-day weather forecasts from weather.com sorted alphabetically by city."""
from __future__ import annotations
import argparse
from dataclasses import dataclass
import json
import re
import sys
from typing import Any
import urllib.error
import urllib.request
@dataclass(frozen=True)
class CityConfig:
    """Weather.com city metadata."""
    name: str
    url: str
CITIES: tuple[CityConfig, ...] = (
    CityConfig(
        name="Houston, TX",
        url="https://weather.com/us/texas/city/houston/tenday",
    ),
    CityConfig(
        name="Los Angeles (LA), CA",
        url="https://weather.com/us/california/city/los-angeles/tenday",
    ),
    CityConfig(
        name="Miami, FL",
        url="https://weather.com/us/florida/city/miami/tenday",
    ),
    CityConfig(
        name="New York, NY",
        url="https://weather.com/us/new-york/city/new-york-city/tenday",
    ),
)
NEXT_FLIGHT_MARKER = "self.__next_f.push([1,"
DEFAULT_TIMEOUT_SECONDS = 15
USER_AGENT = "Mozilla/5.0 (compatible; WeatherForecastCLI/1.0)"
def fetch_html(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> str:
    """Fetch HTML content from a weather.com forecast URL."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")
def _as_int_temp(value: Any) -> int | None:
    """Return an integer temperature when present, otherwise None."""
    return value if isinstance(value, int) and not isinstance(value, bool) else None
def _extract_daypart(daypart_list: Any, index: int) -> dict[str, Any] | None:
    """Safely extract a daypart dictionary at the given index."""
    if not isinstance(daypart_list, list) or index >= len(daypart_list):
        return None
    entry = daypart_list[index]
    return entry if isinstance(entry, dict) else None
def _format_wind(daypart: dict[str, Any] | None) -> str:
    """Format wind speed and cardinal direction from a daypart payload."""
    if not daypart:
        return "N/A"
    speed = daypart.get("windSpeed")
    direction = daypart.get("windDirectionCardinal")
    if isinstance(speed, int) and direction:
        return f"{speed} mph {direction}"
    return str(daypart.get("windPhrase") or "N/A")
def parse_daily_forecast(html: str, days: int = 7) -> list[dict[str, Any]]:
    """Parse daily forecast entries from a weather.com Next.js RSC HTML page."""
    decoder = json.JSONDecoder()
    search_idx = 0
    while True:
        marker_pos = html.find(NEXT_FLIGHT_MARKER, search_idx)
        if marker_pos == -1:
            break
        chunk_start = marker_pos + len(NEXT_FLIGHT_MARKER)
        decoded, search_idx = decoder.raw_decode(html, chunk_start)
        if not isinstance(decoded, str) or "get-daily-forecast" not in decoded:
            continue
        forecast_pos = decoded.find("get-daily-forecast")
        array_match = re.search(r":\s*(?=\[\s*\{)", decoded[forecast_pos:])
        if not array_match:
            continue
        array_start = forecast_pos + array_match.end()
        raw_days, _ = decoder.raw_decode(decoded, array_start)
        if not isinstance(raw_days, list):
            continue
        return [_normalize_day(entry) for entry in raw_days[:days]]
    raise ValueError("Could not locate 'get-daily-forecast' payload in HTML")
def _normalize_day(entry: dict[str, Any]) -> dict[str, Any]:
    """Normalize a single weather.com daily forecast record."""
    dayparts = entry.get("daypart")
    day_dp = _extract_daypart(dayparts, 0)
    night_dp = _extract_daypart(dayparts, 1)
    primary_dp = day_dp or night_dp
    high_f = _as_int_temp(entry.get("temperatureMax"))
    if high_f is None:
        high_f = _as_int_temp(entry.get("calendarDayTemperatureMax"))
    low_f = _as_int_temp(entry.get("temperatureMin"))
    if low_f is None:
        low_f = _as_int_temp(entry.get("calendarDayTemperatureMin"))
    valid_local = str(entry.get("validTimeLocal") or "")
    return {
        "date": valid_local[:10],
        "day_of_week": str(entry.get("dayOfWeek") or ""),
        "period_label": str((primary_dp or {}).get("daypartName") or ""),
        "high_f": high_f,
        "low_f": low_f,
        "conditions": str((primary_dp or {}).get("wxPhraseLong") or "N/A"),
        "precip_chance_pct": (primary_dp or {}).get("precipChance"),
        "wind": _format_wind(primary_dp),
        "overnight_conditions": str((night_dp or {}).get("wxPhraseLong") or "N/A"),
        "overnight_precip_pct": (night_dp or {}).get("precipChance"),
    }
def get_forecasts(
    cities: tuple[CityConfig, ...] = CITIES,
    days: int = 7,
) -> list[dict[str, Any]]:
    """Fetch and parse forecasts for cities sorted alphabetically by name."""
    ordered_cities = sorted(cities, key=lambda city: city.name.casefold())
    results: list[dict[str, Any]] = []
    for city in ordered_cities:
        html = fetch_html(city.url)
        results.append(
            {
                "city": city.name,
                "url": city.url,
                "forecast": parse_daily_forecast(html, days=days),
            }
        )
    return results
def format_table(city_forecasts: list[dict[str, Any]]) -> str:
    """Render city forecasts as human-readable tables."""
    sections: list[str] = []
    for item in city_forecasts:
        lines = [
            f"=== {item['city']} ({item['url']}) ===",
            f"{'Date':<14} {'High/Low':<12} {'Conditions':<24} {'Precip':<8} {'Wind':<12} {'Overnight'}",
            "-" * 92,
        ]
        for day in item["forecast"]:
            date_label = f"{day['day_of_week'][:3]} {day['date'][5:]}"
            high = f"{day['high_f']}F" if day["high_f"] is not None else "--"
            low = f"{day['low_f']}F" if day["low_f"] is not None else "--"
            precip = (
                f"{day['precip_chance_pct']}%"
                if day["precip_chance_pct"] is not None
                else "--"
            )
            overnight_precip = (
                f" ({day['overnight_precip_pct']}%)"
                if day["overnight_precip_pct"] is not None
                else ""
            )
            overnight = f"{day['overnight_conditions']}{overnight_precip}"
            lines.append(
                f"{date_label:<14} {f'{high} / {low}':<12} "
                f"{day['conditions']:<24} {precip:<8} {day['wind']:<12} {overnight}"
            )
        sections.append("\n".join(lines))
    return "\n\n".join(sections)
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description="Pull 7-day forecasts from weather.com for Houston, LA, Miami, and New York."
    )
    parser.add_argument(
        "--days",
        type=int,
        default=7,
        help="Number of forecast days to display (default: 7, max: 15).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output forecast data as JSON instead of formatted tables.",
    )
    return parser.parse_args(argv)
def main(argv: list[str] | None = None) -> int:
    """CLI entrypoint."""
    args = parse_args(argv)
    if args.days < 1 or args.days > 15:
        print("Error: --days must be between 1 and 15.", file=sys.stderr)
        return 2
    try:
        forecasts = get_forecasts(days=args.days)
    except (urllib.error.URLError, ValueError) as exc:
        print(f"Error fetching weather.com forecast: {exc}", file=sys.stderr)
        return 1
    if args.json:
        print(json.dumps(forecasts, indent=2))
    else:
        print(format_table(forecasts))
    return 0
if __name__ == "__main__":
    raise SystemExit(main())
2. Optional: README.md (local copy)
markdown
Weather.com 7-Day Forecast CLI

Fetches and displays the 7-day weather forecast from weather.com for Houston, Los Angeles (LA), Miami, and New York, sorted alphabetically by city.

Requirements
Python 3.10+ (uses only the Python standard library; no external packages required).
Usage

Run the formatted 7-day forecast table:

bash
python3 weather_forecast.py

Output JSON instead of tables:

bash
python3 weather_forecast.py --json

Specify a custom number of days (1 to 15):

bash
python3 weather_forecast.py --days 7
Tests
bash
python3 -m unittest discover -v
3. Optional: test_weather_forecast.py (local copy)
python
"""Unit tests for weather_forecast.py."""
import json
import unittest
from unittest import mock
import weather_forecast
def _make_sample_html(days_payload: list[dict]) -> str:
    """Build a minimal Next.js RSC payload mimicking weather.com HTML."""
    inner_payload = json.dumps({"get-daily-forecast": days_payload})
    escaped_chunk = json.dumps(inner_payload)
    return f"<html><body><script>self.__next_f.push([1,{escaped_chunk}])</script></body></html>"
class WeatherForecastTest(unittest.TestCase):
    """Tests for parsing, rollover handling, and alphabetical sorting."""
    def test_parse_daily_forecast_with_day_and_evening_rollover(self) -> None:
        sample_days = [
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
            },
            {
                "validTimeLocal": "2026-12-17T07:00:00-0500",
                "dayOfWeek": "Thursday",
                "temperatureMax": 75,
                "calendarDayTemperatureMax": 75,
                "temperatureMin": 70,
                "daypart": [
                    {
                        "daypartName": "Tomorrow",
                        "wxPhraseLong": "Thunderstorms",
                        "precipChance": 100,
                        "windSpeed": 11,
                        "windDirectionCardinal": "ENE",
                    },
                    {
                        "daypartName": "Tomorrow night",
                        "wxPhraseLong": "Cloudy",
                        "precipChance": 24,
                        "windSpeed": 7,
                        "windDirectionCardinal": "N",
                    },
                ],
            },
        ]
        html = _make_sample_html(sample_days)
        parsed = weather_forecast.parse_daily_forecast(html, days=2)
        self.assertEqual(len(parsed), 2)
        self.assertEqual(parsed[0]["high_f"], 72)
        self.assertEqual(parsed[0]["low_f"], 66)
        self.assertEqual(parsed[0]["conditions"], "Thundershowers")
        self.assertEqual(parsed[0]["wind"], "14 mph NE")
        self.assertEqual(parsed[1]["conditions"], "Thunderstorms")
        self.assertEqual(parsed[1]["overnight_conditions"], "Cloudy")
    def test_get_forecasts_sorts_cities_alphabetically(self) -> None:
        unsorted = (
            weather_forecast.CityConfig("New York, NY", "https://example.com/ny"),
            weather_forecast.CityConfig("Miami, FL", "https://example.com/mia"),
            weather_forecast.CityConfig("Houston, TX", "https://example.com/hou"),
            weather_forecast.CityConfig("Los Angeles (LA), CA", "https://example.com/la"),
        )
        sample_html = _make_sample_html(
            [
                {
                    "validTimeLocal": "2026-12-16T07:00:00-0600",
                    "dayOfWeek": "Wednesday",
                    "temperatureMax": 68,
                    "temperatureMin": 47,
                    "daypart": [
                        {
                            "daypartName": "Today",
                            "wxPhraseLong": "Sunny",
                            "precipChance": 0,
                            "windSpeed": 10,
                            "windDirectionCardinal": "S",
                        },
                        {
                            "daypartName": "Tonight",
                            "wxPhraseLong": "Clear",
                            "precipChance": 0,
                            "windSpeed": 5,
                            "windDirectionCardinal": "SW",
                        },
                    ],
                }
            ]
        )
        with mock.patch("weather_forecast.fetch_html", return_value=sample_html):
            results = weather_forecast.get_forecasts(cities=unsorted, days=1)
        self.assertEqual(
            [item["city"] for item in results],
            ["Houston, TX", "Los Angeles (LA), CA", "Miami, FL", "New York, NY"],
        )
    def test_parse_daily_forecast_raises_when_missing_payload(self) -> None:
        with self.assertRaises(ValueError):
            weather_forecast.parse_daily_forecast("<html><body>empty</body></html>")
if __name__ == "__main__":
    unittest.main()
