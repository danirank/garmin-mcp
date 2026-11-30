"""MCP tool: get_activity_details."""

from __future__ import annotations

from typing import Any

import azure.functions as func

from clients.errors import GarminNotFoundError
from clients.garmin_client import GarminClient
from models.activity_details import ActivityDetails, GarminActivityDetails
from tools.common import ToolInputError, run_tool, tool_properties

bp = func.Blueprint()

GET_ACTIVITY_DETAILS_DESCRIPTION = (
    "Get details for one of the owner's Garmin activities by activity_id (from "
    "get_activities). Returns type, start time (UTC, local and time zone), durations "
    "(seconds), distance (meters), calories (kcal), heart rate (avg/max/min bpm), speed "
    "(m/s, including grade-adjusted), elevation (meters), power (watts), running dynamics "
    "(cadence spm, stride length cm, ground contact time ms, vertical oscillation cm, "
    "vertical ratio %), device temperature (Celsius), training effect (0-5) with Garmin's "
    "messages, Body Battery impact, intensity minutes, self-reported effort (RPE 1-10 and "
    "feel) and run/walk segments. Lap splits and per-second data are not available. "
    "null means no value from Garmin, not zero. Read-only."
)

GET_ACTIVITY_DETAILS_PROPERTIES = tool_properties(
    {
        "propertyName": "activity_id",
        "propertyType": "string",
        "description": 'Garmin activity id as returned by get_activities, e.g. "24865051562".',
        "isRequired": True,
    }
)

MAX_ACTIVITY_ID_DIGITS = 19  # fits in a signed 64-bit integer


def parse_activity_id(value: Any) -> int:
    """Accept a positive integer id, given as digits in a string or as a JSON integer."""
    if isinstance(value, bool):
        raise ToolInputError("'activity_id' must be a positive integer.")
    if isinstance(value, int):
        text = str(value)
    elif isinstance(value, str):
        text = value.strip()
    elif value is None:
        raise ToolInputError("'activity_id' is required.")
    else:
        raise ToolInputError("'activity_id' must be a positive integer.")
    if not text:
        raise ToolInputError("'activity_id' is required.")
    if not text.isascii() or not text.isdigit() or len(text) > MAX_ACTIVITY_ID_DIGITS:
        raise ToolInputError("'activity_id' must be a positive integer.")
    activity_id = int(text)
    if activity_id <= 0:
        raise ToolInputError("'activity_id' must be a positive integer.")
    return activity_id


def handle_get_activity_details(arguments: dict[str, Any], client: GarminClient) -> ActivityDetails:
    activity_id = parse_activity_id(arguments.get("activity_id"))
    not_found = f"Garmin has no activity with id {activity_id}."
    try:
        raw = client.get_activity(activity_id)
    except GarminNotFoundError:
        raise GarminNotFoundError(not_found) from None
    if raw is None:
        raise GarminNotFoundError(not_found)
    return ActivityDetails.from_garmin(GarminActivityDetails.model_validate(raw))


@bp.mcp_tool_trigger(
    arg_name="context",
    tool_name="get_activity_details",
    description=GET_ACTIVITY_DETAILS_DESCRIPTION,
    tool_properties=GET_ACTIVITY_DETAILS_PROPERTIES,
)
def get_activity_details(context: str) -> str:
    return run_tool("get_activity_details", context, handle_get_activity_details)
