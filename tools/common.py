"""Shared helpers for MCP tools: argument parsing, validation, and error responses.

Every tool returns a JSON string. Success:   {"data": {...}}
                                     Failure: {"error": {"code": "...", "message": "..."}}
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from pydantic import BaseModel, ValidationError

from clients.errors import GarminError
from clients.garmin_client import GarminClient, get_garmin_client

logger = logging.getLogger(__name__)

EARLIEST_DATE = date(2000, 1, 1)


class ToolInputError(Exception):
    """Invalid tool arguments supplied by the MCP client."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def tool_properties(*properties: dict[str, Any]) -> str:
    """Serialize tool property definitions for the mcp_tool_trigger decorator."""
    return json.dumps(list(properties))


def parse_arguments(context: str | bytes | dict[str, Any] | None) -> dict[str, Any]:
    """Extract the tool call arguments from the MCP trigger context."""
    if context is None:
        return {}
    if isinstance(context, bytes | str):
        try:
            context = json.loads(context)
        except ValueError:
            raise ToolInputError("The tool call context is not valid JSON.") from None
    if not isinstance(context, dict):
        raise ToolInputError("The tool call context has an unexpected format.")
    arguments = context.get("arguments") or {}
    if not isinstance(arguments, dict):
        raise ToolInputError("Tool arguments must be a JSON object.")
    return arguments


def parse_calendar_date(value: Any, name: str, *, today: date | None = None) -> date:
    """Validate a YYYY-MM-DD calendar date argument.

    Dates up to one day after today's UTC date are accepted, so that "today"
    works in every user timezone.
    """
    if value is None or (isinstance(value, str) and not value.strip()):
        raise ToolInputError(f"'{name}' is required (format YYYY-MM-DD).")
    if not isinstance(value, str):
        raise ToolInputError(f"'{name}' must be a string in YYYY-MM-DD format.")
    text = value.strip()
    try:
        if len(text) != 10:
            raise ValueError
        parsed = date.fromisoformat(text)
    except ValueError:
        raise ToolInputError(f"'{name}' must be a valid date in YYYY-MM-DD format.") from None
    latest = (today or datetime.now(UTC).date()) + timedelta(days=1)
    if parsed > latest:
        raise ToolInputError(f"'{name}' must not be in the future.")
    if parsed < EARLIEST_DATE:
        raise ToolInputError(f"'{name}' must be on or after {EARLIEST_DATE.isoformat()}.")
    return parsed


def success(data: BaseModel) -> str:
    return json.dumps({"data": data.model_dump(mode="json")}, separators=(",", ":"))


def error(code: str, message: str) -> str:
    return json.dumps({"error": {"code": code, "message": message}}, separators=(",", ":"))


def run_tool(
    tool_name: str,
    context: Any,
    handler: Callable[[dict[str, Any], GarminClient], BaseModel],
    client_factory: Callable[[], GarminClient] = get_garmin_client,
) -> str:
    """Run a tool handler and convert failures into structured error responses."""
    try:
        arguments = parse_arguments(context)
        return success(handler(arguments, client_factory()))
    except ToolInputError as exc:
        return error("invalid_argument", exc.message)
    except GarminError as exc:
        logger.warning("Tool %s failed: %s", tool_name, exc.code)
        return error(exc.code, exc.message)
    except ValidationError:
        # Do not log the validation details: they can echo Garmin health values.
        logger.warning(
            "Tool %s failed: Garmin response did not match the expected schema", tool_name
        )
        return error("invalid_response", "Garmin returned data in an unexpected format.")
    except Exception as exc:
        logger.error("Tool %s failed with unexpected %s", tool_name, type(exc).__name__)
        return error("internal_error", "An unexpected error occurred in the Garmin MCP server.")
