from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from clients.errors import GarminConfigurationError
from models.sleep import SleepSummary
from tests.helpers import FakeGarmin, build_client
from tools.common import ToolInputError, parse_arguments, parse_calendar_date
from tools.common import run_tool as _run_tool
from tools.sleep import handle_get_sleep

# Synthetic DailySleepDTO using field names from Garmin's Personal API OpenAPI spec.
SYNTHETIC_SLEEP = {
    "id": 123,
    "userProfilePK": 456,
    "calendarDate": "2026-11-29",
    "sleepTimeSeconds": 27000,
    "napTimeSeconds": 0,
    "sleepWindowConfirmed": True,
    "sleepWindowConfirmationType": "auto_confirmed_final",
    "sleepStartTimestampGMT": 1795904400000,  # 2026-11-28T22:20:00Z
    "sleepEndTimestampGMT": "2026-11-29T05:50:00.0",
    "sleepStartTimestampLocal": 1795908000000,  # 2026-11-28T23:20:00 local
    "sleepEndTimestampLocal": "2026-11-29T06:50:00.0",
    "deepSleepSeconds": 5400,
    "lightSleepSeconds": 14400,
    "remSleepSeconds": 7200,
    "awakeSleepSeconds": 0,
    "unmeasurableSleepSeconds": None,
    "deviceRemCapable": True,
    "awakeCount": 1,
    "avgHeartRate": 51.0,
    "averageRespirationValue": 14.5,
    "lowestRespirationValue": 11.0,
    "highestRespirationValue": 19.0,
    "averageSpO2Value": 95.0,
    "lowestSpO2Value": 89,
    "highestSpO2Value": 99,
    "avgSleepStress": 14.0,
    "breathingDisruptionSeverity": "NONE",
    "sleepScoreFeedback": "POSITIVE_DEEP",
    "sleepScores": {
        "overall": {"value": 84, "qualifierKey": "GOOD"},
        "remPercentage": {"value": 27, "qualifierKey": "EXCELLENT", "optimalStart": 21.0},
    },
    "userNote": "private note must not be returned",
    "dailyNapDTOS": [],
}

TODAY = date(2026, 11, 30)


def call_tool(fake: FakeGarmin, arguments: dict) -> dict:
    context = json.dumps({"arguments": arguments})
    return json.loads(_run_tool("get_sleep", context, handle_get_sleep, lambda: build_client(fake)))


def test_get_sleep_returns_compact_summary() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=SYNTHETIC_SLEEP))

    data = call_tool(fake, {"date": "2026-11-29"})["data"]

    assert fake.data_requests[0].url.params["date"] == "2026-11-29"
    assert data["calendar_date"] == "2026-11-29"
    assert data["has_data"] is True
    assert data["sleep_start_utc"] == "2026-11-28T22:20:00Z"
    assert data["sleep_end_utc"] == "2026-11-29T05:50:00Z"
    assert data["sleep_start_local"] == "2026-11-28T23:20:00"
    assert data["sleep_end_local"] == "2026-11-29T06:50:00"
    assert data["durations"] == {
        "total_sleep_seconds": 27000,
        "deep_seconds": 5400,
        "light_seconds": 14400,
        "rem_seconds": 7200,
        "awake_seconds": 0,
        "unmeasurable_seconds": None,
        "naps_seconds": 0,
    }
    assert data["sleep_scores"] == {
        "overall": {"value": 84, "qualifier": "GOOD"},
        "rem_percentage": {"value": 27, "qualifier": "EXCELLENT"},
    }
    assert data["avg_heart_rate_bpm"] == 51.0
    assert data["lowest_spo2_percent"] == 89
    assert data["naps"] == []


def test_zero_and_missing_values_are_distinct() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=SYNTHETIC_SLEEP))
    data = call_tool(fake, {"date": "2026-11-29"})["data"]

    assert data["durations"]["awake_seconds"] == 0
    assert data["durations"]["unmeasurable_seconds"] is None
    assert data["sleep_quality"] is None  # absent in Garmin response


def test_private_and_identifying_fields_are_not_returned() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=SYNTHETIC_SLEEP))
    raw = json.dumps(call_tool(fake, {"date": "2026-11-29"}))
    assert "private note" not in raw
    assert "userProfilePK" not in raw
    assert "456" not in raw


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(204),
        httpx.Response(200, json={"calendarDate": "2026-11-29", "sleepTimeSeconds": None}),
    ],
)
def test_no_sleep_recorded(response: httpx.Response) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(response)
    data = call_tool(fake, {"date": "2026-11-29"})["data"]
    assert data.pop("calendar_date") == "2026-11-29"
    assert data.pop("has_data") is False
    assert set(data) == set(SleepSummary.model_fields) - {"calendar_date", "has_data"}
    assert all(value is None for value in data.values())


def test_naps_are_mapped() -> None:
    fake = FakeGarmin()
    payload = SYNTHETIC_SLEEP | {
        "napTimeSeconds": 1200,
        "dailyNapDTOS": [
            {
                "napTimeSec": 1200,
                "napStartTimestampGMT": "2026-11-29T12:00:00.0",
                "napEndTimestampGMT": "2026-11-29T12:20:00.0",
            }
        ],
    }
    fake.data_responses.append(httpx.Response(200, json=payload))
    data = call_tool(fake, {"date": "2026-11-29"})["data"]
    assert data["naps"] == [
        {
            "start_utc": "2026-11-29T12:00:00Z",
            "end_utc": "2026-11-29T12:20:00Z",
            "duration_seconds": 1200,
        }
    ]


def test_invalid_garmin_payload_returns_error() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json={"sleepTimeSeconds": "a lot"}))
    assert call_tool(fake, {"date": "2026-11-29"})["error"]["code"] == "invalid_response"


def test_garmin_errors_are_returned_as_structured_errors() -> None:
    fake = FakeGarmin()
    fake.data_responses += [httpx.Response(403)]
    result = call_tool(fake, {"date": "2026-11-29"})
    assert result["error"]["code"] == "authentication_failed"


def test_missing_configuration_returns_error() -> None:
    def failing_factory():
        raise GarminConfigurationError("GARMIN_PERSONAL_API_KEY is not configured.")

    result = json.loads(
        _run_tool(
            "get_sleep", '{"arguments": {"date": "2026-11-29"}}', handle_get_sleep, failing_factory
        )
    )
    assert result["error"]["code"] == "configuration_error"


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"date": ""},
        {"date": 20261129},
        {"date": "29/11/2026"},
        {"date": "2026-02-30"},
        {"date": "2026-1-5"},
        {"date": "2999-01-01"},
        {"date": "1999-12-31"},
    ],
)
def test_invalid_dates_are_rejected_before_calling_garmin(arguments: dict) -> None:
    fake = FakeGarmin()
    result = call_tool(fake, arguments)
    assert result["error"]["code"] == "invalid_argument"
    assert fake.requests == []


def test_unexpected_exception_is_not_leaked() -> None:
    def handler(arguments, client):
        raise RuntimeError("sensitive internals")

    result = json.loads(_run_tool("get_sleep", "{}", handler, lambda: None))
    assert result == {
        "error": {
            "code": "internal_error",
            "message": "An unexpected error occurred in the Garmin MCP server.",
        }
    }


def test_parse_calendar_date_allows_tomorrow_utc() -> None:
    assert parse_calendar_date("2026-12-01", "date", today=TODAY) == date(2026, 12, 1)
    with pytest.raises(ToolInputError):
        parse_calendar_date("2026-12-02", "date", today=TODAY)


@pytest.mark.parametrize(
    ("context", "expected"),
    [
        ('{"arguments": {"date": "2026-11-29"}}', {"date": "2026-11-29"}),
        (b'{"arguments": {"date": "2026-11-29"}}', {"date": "2026-11-29"}),
        ({"arguments": {"date": "2026-11-29"}}, {"date": "2026-11-29"}),
        ('{"name": "get_sleep"}', {}),
        (None, {}),
    ],
)
def test_parse_arguments(context, expected) -> None:
    assert parse_arguments(context) == expected


@pytest.mark.parametrize("context", ["not json", "[1]", '{"arguments": [1]}'])
def test_parse_arguments_rejects_malformed_context(context: str) -> None:
    with pytest.raises(ToolInputError):
        parse_arguments(context)


@pytest.mark.parametrize(
    ("garmin_key", "expected"),
    [
        ("overall", "overall"),
        ("totalDuration", "total_duration"),
        ("remPercentage", "rem_percentage"),
        ("awakeCount", "awake_count"),
    ],
)
def test_sleep_score_keys_are_snake_case(garmin_key: str, expected: str) -> None:
    raw = {**SYNTHETIC_SLEEP, "sleepScores": {garmin_key: {"value": 1, "qualifierKey": "GOOD"}}}
    summary = SleepSummary.from_garmin(date(2026, 11, 29), raw)
    assert summary.sleep_scores is not None
    assert list(summary.sleep_scores) == [expected]
