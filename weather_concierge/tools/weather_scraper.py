"""Low-level Weather.com 10-day HTML scraper and Next.js RSC forecast parser."""

from __future__ import annotations

from dataclasses import dataclass
import json
import re
from typing import Any
import urllib.request


@dataclass(frozen=True)
class CityTarget:
    """Canonical Weather.com city metadata."""

    canonical_name: str
    url: str
    aliases: tuple[str, ...]


CITY_CATALOG: tuple[CityTarget, ...] = (
    CityTarget(
        canonical_name="Houston, TX",
        url="https://weather.com/us/texas/city/houston/tenday",
        aliases=("houston", "houston, tx", "houston tx", "hou"),
    ),
    CityTarget(
        canonical_name="Los Angeles (LA), CA",
        url="https://weather.com/us/california/city/los-angeles/tenday",
        aliases=("la", "los angeles", "los angeles, ca", "los angeles (la), ca", "lax"),
    ),
    CityTarget(
        canonical_name="Miami, FL",
        url="https://weather.com/us/florida/city/miami/tenday",
        aliases=("miami", "miami, fl", "miami fl", "mia"),
    ),
    CityTarget(
        canonical_name="New York, NY",
        url="https://weather.com/us/new-york/city/new-york-city/tenday",
        aliases=("new york", "new york city", "nyc", "new york, ny", "new york ny"),
    ),
)

_ALIAS_MAP: dict[str, CityTarget] = {
    alias: target
    for target in CITY_CATALOG
    for alias in target.aliases
}

NEXT_FLIGHT_MARKER = "self.__next_f.push([1,"
DEFAULT_TIMEOUT_SECONDS = 15
USER_AGENT = "Mozilla/5.0 (compatible; WeatherConciergeADK/1.0)"


def resolve_city_targets(city_queries: list[str]) -> list[CityTarget]:
    """Resolve user-provided city names/aliases into deduplicated alphabetical CityTargets.

    Raises:
        ValueError: If any city name is not in the supported Weather.com catalog.
    """
    resolved: dict[str, CityTarget] = {}
    unknown: list[str] = []
    for raw in city_queries:
        key = " ".join(raw.strip().lower().split())
        target = _ALIAS_MAP.get(key)
        if target is None:
            unknown.append(raw)
        else:
            resolved[target.canonical_name] = target

    if unknown:
        supported = ", ".join(c.canonical_name for c in CITY_CATALOG)
        raise ValueError(
            f"Unsupported city name(s): {', '.join(unknown)}. "
            f"Supported cities are: {supported}."
        )

    return sorted(resolved.values(), key=lambda c: c.canonical_name.casefold())


def fetch_weather_html(url: str, timeout: int = DEFAULT_TIMEOUT_SECONDS) -> str:
    """Fetch HTML content from a canonical Weather.com forecast page."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read().decode("utf-8", errors="replace")


def _as_int_temp(value: Any) -> int | None:
    return value if isinstance(value, int) and not isinstance(value, bool) else None


def _extract_daypart(daypart_list: Any, index: int) -> dict[str, Any] | None:
    if not isinstance(daypart_list, list) or index >= len(daypart_list):
        return None
    entry = daypart_list[index]
    return entry if isinstance(entry, dict) else None


def _format_wind(daypart: dict[str, Any] | None) -> str:
    if not daypart:
        return "N/A"
    speed = daypart.get("windSpeed")
    direction = daypart.get("windDirectionCardinal")
    if isinstance(speed, int) and direction:
        return f"{speed} mph {direction}"
    return str(daypart.get("windPhrase") or "N/A")


def _normalize_day(entry: dict[str, Any]) -> dict[str, Any]:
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


def parse_daily_forecast_html(html: str, days: int = 7) -> list[dict[str, Any]]:
    """Extract normalized daily forecast entries from a Weather.com Next.js RSC payload."""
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

    raise ValueError("Could not locate 'get-daily-forecast' payload in Weather.com HTML.")
