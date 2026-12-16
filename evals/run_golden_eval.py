"""Automated golden-dataset regression evaluator for CI and offline validation."""

from __future__ import annotations

import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent


def _make_synthetic_weather_html() -> str:
    days_payload = [
        {
            "validTimeLocal": f"2026-12-{16 + idx:02d}T07:00:00-0500",
            "dayOfWeek": ["Wednesday", "Thursday", "Friday", "Saturday", "Sunday", "Monday", "Tuesday"][idx],
            "temperatureMax": 70 + idx,
            "calendarDayTemperatureMax": 70 + idx,
            "temperatureMin": 50 + idx,
            "daypart": [
                {
                    "daypartName": "Day",
                    "wxPhraseLong": "Partly Cloudy",
                    "precipChance": 10 * idx,
                    "windSpeed": 8 + idx,
                    "windDirectionCardinal": "NE",
                },
                {
                    "daypartName": "Night",
                    "wxPhraseLong": "Clear",
                    "precipChance": 5,
                    "windSpeed": 5,
                    "windDirectionCardinal": "N",
                },
            ],
        }
        for idx in range(7)
    ]
    inner = json.dumps({"get-daily-forecast": days_payload}, separators=(",", ":"))
    chunk = json.dumps(inner)
    return f"<html><body><script>self.__next_f.push([1,{chunk}])</script></body></html>"


def run_offline_golden_checks() -> int:
    """Validate golden evalset schema, alphabetical resolution, and parser regression checks."""
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))

    from weather_concierge.tools.weather_scraper import parse_daily_forecast_html
    from weather_concierge.tools.weather_scraper import resolve_city_targets

    evalset_path = ROOT / "evals" / "weather_concierge.evalset.json"
    config_path = ROOT / "evals" / "test_config.json"

    evalset = json.loads(evalset_path.read_text(encoding="utf-8"))
    eval_cfg = json.loads(config_path.read_text(encoding="utf-8"))

    assert evalset["eval_set_id"] == "weather_concierge_golden_eval_v1"
    assert len(evalset["eval_cases"]) >= 3
    assert eval_cfg["criteria"]["tool_trajectory_avg_score"] == 1.0

    case_01 = evalset["eval_cases"][0]
    first_call = case_01["conversation"][0]["intermediate_data"]["tool_uses"][0]
    requested_cities = first_call["args"]["cities"]
    resolved = [target.canonical_name for target in resolve_city_targets(requested_cities)]
    expected_alphabetical = [
        "Houston, TX",
        "Los Angeles (LA), CA",
        "Miami, FL",
        "New York, NY",
    ]
    assert resolved == expected_alphabetical, f"Expected {expected_alphabetical}, got {resolved}"

    parsed_days = parse_daily_forecast_html(_make_synthetic_weather_html(), days=7)
    assert len(parsed_days) == 7
    assert parsed_days[0]["high_f"] == 70
    assert parsed_days[6]["date"] == "2026-12-22"

    print(
        f"Golden evaluation passed ({len(evalset['eval_cases'])} eval cases verified, "
        f"alphabetical city order={resolved})."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(run_offline_golden_checks())
