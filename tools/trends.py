"""MCP tool: get_health_trends."""

from __future__ import annotations

from typing import Any

import azure.functions as func

from clients.errors import GarminNotFoundError
from clients.garmin_client import GarminClient
from models.trends import DAILY_GRANULARITY_MAX_DAYS, HealthTrends, build_health_trends
from tools.common import ToolInputError, parse_calendar_date, run_tool, tool_properties

bp = func.Blueprint()

MAX_RANGE_DAYS = 366

GET_HEALTH_TRENDS_DESCRIPTION = (
    "Get the owner's Garmin health trends between start_date and end_date, inclusive. "
    "Returns a summary (per-day averages over days with data) and rows: one per day for "
    f"ranges up to {DAILY_GRANULARITY_MAX_DAYS} days, otherwise one per Monday-to-Sunday "
    "week holding per-day averages. Metrics: steps, calories (kcal), intensity minutes, "
    "resting and max heart rate (bpm), average stress (0-100), Body Battery max/min/charged/"
    "drained, average respiration (breaths/min) and overnight HRV (ms). days_with_data and "
    "hrv_nights show coverage. Sleep is not included; use get_sleep per date. The range "
    f"can be at most {MAX_RANGE_DAYS} days. null means no value from Garmin, not zero. "
    "Read-only."
)

GET_HEALTH_TRENDS_PROPERTIES = tool_properties(
    {
        "propertyName": "start_date",
        "propertyType": "string",
        "description": "First calendar date in YYYY-MM-DD format, e.g. 2026-11-01.",
        "isRequired": True,
    },
    {
        "propertyName": "end_date",
        "propertyType": "string",
        "description": "Last calendar date (inclusive) in YYYY-MM-DD format, e.g. 2026-11-30.",
        "isRequired": True,
    },
)


def handle_get_health_trends(arguments: dict[str, Any], client: GarminClient) -> HealthTrends:
    start_date = parse_calendar_date(arguments.get("start_date"), "start_date")
    end_date = parse_calendar_date(arguments.get("end_date"), "end_date")
    if start_date > end_date:
        raise ToolInputError("'start_date' must be on or before 'end_date'.")
    if (end_date - start_date).days + 1 > MAX_RANGE_DAYS:
        raise ToolInputError(f"The date range must be at most {MAX_RANGE_DAYS} days.")

    summaries = client.get_daily_summaries(start_date, end_date)
    try:
        hrv = client.get_hrv_range(start_date, end_date)
    except GarminNotFoundError:
        hrv = []  # No HRV-capable device or no HRV data: not a failure of the whole tool.
    return build_health_trends(start_date, end_date, summaries, hrv)


@bp.mcp_tool_trigger(
    arg_name="context",
    tool_name="get_health_trends",
    description=GET_HEALTH_TRENDS_DESCRIPTION,
    tool_properties=GET_HEALTH_TRENDS_PROPERTIES,
)
def get_health_trends(context: str) -> str:
    return run_tool("get_health_trends", context, handle_get_health_trends)
