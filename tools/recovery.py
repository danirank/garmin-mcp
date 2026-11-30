"""MCP tool: get_recovery."""

from __future__ import annotations

from collections.abc import Callable
from datetime import date
from typing import Any

import azure.functions as func

from clients.errors import GarminNotFoundError
from clients.garmin_client import GarminClient
from models.recovery import RecoverySummary
from tools.common import parse_calendar_date, run_tool, tool_properties

bp = func.Blueprint()

GET_RECOVERY_DESCRIPTION = (
    "Get the owner's Garmin recovery data for one calendar date: overnight HRV (heart rate "
    "variability) and the Body Battery day report. HRV: Garmin status (e.g. BALANCED, "
    "UNBALANCED, LOW), last night's average and highest 5-minute value, 7-day average and "
    "the personal baseline ranges, all in milliseconds. Body Battery: points charged and "
    "drained, level samples (0-100) through the day and events such as sleep and recovery "
    "with their impact. hrv or body_battery is null when Garmin has no such data for the "
    "date. null means no value from Garmin, not zero. Read-only."
)

GET_RECOVERY_PROPERTIES = tool_properties(
    {
        "propertyName": "date",
        "propertyType": "string",
        "description": "Calendar date in YYYY-MM-DD format, e.g. 2026-11-29.",
        "isRequired": True,
    }
)


def _or_none_if_missing(
    fetch: Callable[[date], dict[str, Any] | None], calendar_date: date
) -> dict[str, Any] | None:
    """A 404 for one source means "no data", not a failure of the whole tool."""
    try:
        return fetch(calendar_date)
    except GarminNotFoundError:
        return None


def handle_get_recovery(arguments: dict[str, Any], client: GarminClient) -> RecoverySummary:
    calendar_date = parse_calendar_date(arguments.get("date"), "date")
    raw_hrv = _or_none_if_missing(client.get_hrv, calendar_date)
    raw_body_battery = _or_none_if_missing(client.get_body_battery_daily, calendar_date)
    return RecoverySummary.from_garmin(calendar_date, raw_hrv, raw_body_battery)


@bp.mcp_tool_trigger(
    arg_name="context",
    tool_name="get_recovery",
    description=GET_RECOVERY_DESCRIPTION,
    tool_properties=GET_RECOVERY_PROPERTIES,
)
def get_recovery(context: str) -> str:
    return run_tool("get_recovery", context, handle_get_recovery)
