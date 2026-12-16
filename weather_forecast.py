"""Standalone Weather.com 7-day forecast CLI backed by weather_concierge.tools.weather_scraper."""

from __future__ import annotations

import argparse
import json
import sys
import urllib.error

from weather_concierge.tools.weather_scraper import fetch_weather_html
from weather_concierge.tools.weather_scraper import parse_daily_forecast_html
from weather_concierge.tools.weather_scraper import resolve_city_targets


def format_forecast_table(city_forecasts: list[dict]) -> str:
    """Format city forecasts as aligned ASCII tables."""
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


def main(argv: list[str] | None = None) -> int:
    """Run the Weather.com 7-day alphabetical forecast CLI."""
    parser = argparse.ArgumentParser(
        description="Pull 7-day forecasts from weather.com sorted alphabetically by city."
    )
    parser.add_argument("--days", type=int, default=7, help="Forecast days (1-15).")
    parser.add_argument("--json", action="store_true", help="Print JSON output.")
    parser.add_argument(
        "--cities",
        nargs="+",
        default=["Houston", "LA", "New York", "Miami"],
        help="Cities to fetch (always printed alphabetically).",
    )
    args = parser.parse_args(argv)

    if args.days < 1 or args.days > 15:
        sys.stderr.write("Error: --days must be between 1 and 15.\n")
        return 2

    try:
        targets = resolve_city_targets(args.cities)
        results = [
            {
                "city": target.canonical_name,
                "url": target.url,
                "forecast": parse_daily_forecast_html(
                    fetch_weather_html(target.url), days=args.days
                ),
            }
            for target in targets
        ]
    except (urllib.error.URLError, ValueError) as exc:
        sys.stderr.write(f"Error fetching weather.com forecast: {exc}\n")
        return 1

    if args.json:
        sys.stdout.write(json.dumps(results, indent=2) + "\n")
    else:
        sys.stdout.write(format_forecast_table(results) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
