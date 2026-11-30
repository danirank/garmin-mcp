"""MCP tool: get_activities."""

from __future__ import annotations

from typing import Any

import azure.functions as func

from clients.garmin_client import GarminClient
from models.activities import ActivityList, ActivitySummary, GarminActivity
from tools.common import ToolInputError, parse_calendar_date, run_tool, tool_properties

bp = func.Blueprint()

MAX_ACTIVITIES = 50
MAX_RANGE_DAYS = 366

GET_ACTIVITIES_DESCRIPTION = (
    "List the owner's Garmin activities (workouts) that started between start_date and "
    "end_date, inclusive, newest first. Each activity has its activity_id, name, type (e.g. "
    "running, cycling, walking), start time (UTC and local), durations (seconds), distance "
    "(meters), calories (kcal), heart rate (bpm) and time in heart rate zones, speed (m/s), "
    "elevation (meters), power (watts), cadence, training effect (0-5), training load and "
    f"Body Battery impact. Returns at most {MAX_ACTIVITIES} activities; truncated is true when "
    "there are more, so narrow the date range. The range can be at most "
    f"{MAX_RANGE_DAYS} days. null means no value from Garmin, not zero. Read-only."
)

GET_ACTIVITIES_PROPERTIES = tool_properties(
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


def handle_get_activities(arguments: dict[str, Any], client: GarminClient) -> ActivityList:
    start_date = parse_calendar_date(arguments.get("start_date"), "start_date")
    end_date = parse_calendar_date(arguments.get("end_date"), "end_date")
    if start_date > end_date:
        raise ToolInputError("'start_date' must be on or before 'end_date'.")
    if (end_date - start_date).days + 1 > MAX_RANGE_DAYS:
        raise ToolInputError(f"The date range must be at most {MAX_RANGE_DAYS} days.")

    # Ask for one extra activity to know whether the list was truncated.
    raw = client.get_activities(start_date, end_date, limit=MAX_ACTIVITIES + 1)
    activities = [
        ActivitySummary.from_garmin(GarminActivity.model_validate(item))
        for item in raw[:MAX_ACTIVITIES]
    ]
    return ActivityList(
        start_date=start_date,
        end_date=end_date,
        count=len(activities),
        truncated=len(raw) > MAX_ACTIVITIES,
        activities=activities,
    )


@bp.mcp_tool_trigger(
    arg_name="context",
    tool_name="get_activities",
    description=GET_ACTIVITIES_DESCRIPTION,
    tool_properties=GET_ACTIVITIES_PROPERTIES,
)
def get_activities(context: str) -> str:
    return run_tool("get_activities", context, handle_get_activities)
