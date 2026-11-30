"""Shared model helpers: Garmin timestamp parsing, base classes and key normalisation."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict


def parse_timestamp(value: Any, *, utc: bool) -> datetime | None:
    """Parse a Garmin timestamp.

    Garmin sends both epoch milliseconds and ISO 8601 strings (often without an
    offset, e.g. "2026-11-29T05:50:00.0"). GMT values become timezone-aware UTC
    datetimes. Local values become naive datetimes holding the wall-clock time
    where the data was recorded.
    """
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("timestamp must not be a boolean")
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value.strip())
    if isinstance(value, int | float):
        parsed = datetime.fromtimestamp(value / 1000, UTC)
        return parsed if utc else parsed.replace(tzinfo=None)
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if utc:
            return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
        return parsed
    raise ValueError("unsupported timestamp format")


UtcTimestamp = Annotated[
    datetime | None, BeforeValidator(lambda value: parse_timestamp(value, utc=True))
]
LocalTimestamp = Annotated[
    datetime | None, BeforeValidator(lambda value: parse_timestamp(value, utc=False))
]

_CAMEL_BOUNDARY = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")


def snake_case(name: str) -> str:
    """Convert a Garmin camelCase key (e.g. remPercentage) to snake_case (rem_percentage)."""
    return _CAMEL_BOUNDARY.sub("_", name).lower()


def non_negative_or_none(value: Any) -> Any:
    """Garmin uses negative stress levels (-1, -2) for "not enough data" and "activity"."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value < 0:
        return None
    return value


StressLevel = Annotated[int | None, BeforeValidator(non_negative_or_none)]


def round_seconds(value: float | None) -> int | None:
    return None if value is None else round(value)


def round_1(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def round_2(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


class GarminModel(BaseModel):
    """Base for Garmin response models: unknown fields ignored, all fields optional."""

    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)


class OutputModel(BaseModel):
    """Base for compact tool output models."""

    model_config = ConfigDict(frozen=True)
