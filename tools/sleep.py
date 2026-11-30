"""MCP tool: get_sleep."""

from __future__ import annotations

from typing import Any

import azure.functions as func

from clients.garmin_client import GarminClient
from models.sleep import SleepSummary
from tools.common import parse_calendar_date, run_tool, tool_properties

bp = func.Blueprint()

GET_SLEEP_DESCRIPTION = (
    "Get the owner's Garmin sleep data for one calendar date (the date Garmin Connect "
    "associates the sleep with). Returns the sleep window as UTC and local wall-clock "
    "timestamps, stage durations in seconds (deep, light, REM, awake, naps), Garmin sleep "
    "scores (0-100 with qualifiers), average heart rate (bpm), respiration (breaths/min), "
    "SpO2 (%), sleep stress and naps. has_data is false when Garmin has no sleep for the "
    "date. null means no value from Garmin, not zero. Read-only."
)

GET_SLEEP_PROPERTIES = tool_properties(
    {
        "propertyName": "date",
        "propertyType": "string",
        "description": "Calendar date in YYYY-MM-DD format, e.g. 2026-11-29.",
        "isRequired": True,
    }
)


def handle_get_sleep(arguments: dict[str, Any], client: GarminClient) -> SleepSummary:
    calendar_date = parse_calendar_date(arguments.get("date"), "date")
    raw = client.get_daily_sleep(calendar_date)
    return SleepSummary.from_garmin(calendar_date, raw)


@bp.mcp_tool_trigger(
    arg_name="context",
    tool_name="get_sleep",
    description=GET_SLEEP_DESCRIPTION,
    tool_properties=GET_SLEEP_PROPERTIES,
)
def get_sleep(context: str) -> str:
    return run_tool("get_sleep", context, handle_get_sleep)
