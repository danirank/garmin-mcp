"""MCP tool: get_daily_health."""

from __future__ import annotations

from typing import Any

import azure.functions as func

from clients.garmin_client import GarminClient
from models.daily_health import DailyHealthSummary
from tools.common import parse_calendar_date, run_tool, tool_properties

bp = func.Blueprint()

GET_DAILY_HEALTH_DESCRIPTION = (
    "Get the owner's Garmin daily health summary for one calendar date (local day). "
    "Returns movement (steps, distance in meters, floors, goals), calories (kcal), activity "
    "time (seconds) and intensity minutes, heart rate (resting, min, max, 7-day resting "
    "average, bpm), stress (levels 0-100, qualifier, seconds per stress band), Body Battery "
    "(levels 0-100, charged and drained), waking respiration (breaths/min) and SpO2 (%). "
    "For the current day the values are partial. has_data is false when Garmin has no "
    "data for the date. null means no value from Garmin, not zero. Read-only."
)

GET_DAILY_HEALTH_PROPERTIES = tool_properties(
    {
        "propertyName": "date",
        "propertyType": "string",
        "description": "Calendar date in YYYY-MM-DD format, e.g. 2026-11-29.",
        "isRequired": True,
    }
)


def handle_get_daily_health(arguments: dict[str, Any], client: GarminClient) -> DailyHealthSummary:
    calendar_date = parse_calendar_date(arguments.get("date"), "date")
    raw = client.get_daily_summary(calendar_date)
    return DailyHealthSummary.from_garmin(calendar_date, raw)


@bp.mcp_tool_trigger(
    arg_name="context",
    tool_name="get_daily_health",
    description=GET_DAILY_HEALTH_DESCRIPTION,
    tool_properties=GET_DAILY_HEALTH_PROPERTIES,
)
def get_daily_health(context: str) -> str:
    return run_tool("get_daily_health", context, handle_get_daily_health)
