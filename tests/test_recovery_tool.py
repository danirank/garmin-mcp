from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from clients.errors import GarminResponseError
from clients.garmin_client import BODY_BATTERY_DAILY_PATH
from models.recovery import RecoverySummary
from tests.helpers import FakeGarmin, build_client
from tools.common import run_tool as _run_tool
from tools.recovery import handle_get_recovery

# Synthetic payloads using Garmin's field names. Never add real Garmin data.
SYNTHETIC_HRV = {
    "userProfilePk": 456,
    "hrvSummary": {
        "calendarDate": "2026-11-29",
        "weeklyAvg": 55,
        "lastNightAvg": 58,
        "lastNight5MinHigh": 80,
        "baseline": {"lowUpper": 45, "balancedLow": 50, "balancedUpper": 65, "markerValue": 0.5},
        "status": "BALANCED",
        "feedbackPhrase": "HRV_BALANCED_1",
        "createTimeStamp": "2026-11-29T07:00:00.0",
    },
    "hrvReadings": [
        {
            "hrvValue": 60,
            "readingTimeGMT": "2026-11-28T23:00:00.0",
            "readingTimeLocal": "2026-11-29T00:00:00.0",
        }
    ],
    "startTimestampGMT": "2026-11-28T22:30:00.0",
    "endTimestampGMT": "2026-11-29T06:00:00.0",
    "startTimestampLocal": "2026-11-28T23:30:00.0",
    "endTimestampLocal": "2026-11-29T07:00:00.0",
}

SYNTHETIC_BODY_BATTERY = {
    "date": "2026-11-29",
    "charged": 60,
    "drained": 40,
    "startTimestampGMT": "2026-11-28T23:00:00.0",
    "endTimestampGMT": "2026-11-29T23:00:00.0",
    "bodyBatteryValueDescriptorDTOList": [
        {"bodyBatteryValueDescriptorIndex": 0, "bodyBatteryValueDescriptorKey": "timestamp"},
        {"bodyBatteryValueDescriptorIndex": 1, "bodyBatteryValueDescriptorKey": "bodyBatteryLevel"},
    ],
    "bodyBatteryValuesArray": [
        [1795906800000, 30],  # 2026-11-28T23:00:00Z
        [1795935600000, None],
        [1795935600000, 85],  # 2026-11-29T07:00:00Z
    ],
    "bodyBatteryActivityEvent": [
        {
            "eventType": "SLEEP",
            "eventStartTimeGmt": "2026-11-28T22:30:00.0",
            "timezoneOffset": 3600000,
            "durationInMilliseconds": 27000000,
            "bodyBatteryImpact": 55,
            "feedbackType": "NONE",
            "shortFeedback": "NONE",
            "deviceId": 999,
        }
    ],
    "bodyBatteryDynamicFeedbackEvent": {"bodyBatteryLevel": "HIGH"},
}


def call_tool(fake: FakeGarmin, arguments: dict) -> dict:
    context = json.dumps({"arguments": arguments})
    return json.loads(
        _run_tool("get_recovery", context, handle_get_recovery, lambda: build_client(fake))
    )


def test_get_recovery_returns_compact_summary() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(200, json=SYNTHETIC_HRV),
        httpx.Response(200, json=[SYNTHETIC_BODY_BATTERY]),
    ]

    data = call_tool(fake, {"date": "2026-11-29"})["data"]

    hrv_request, bb_request = fake.data_requests
    assert hrv_request.url.path == "/hrv-service/hrv/2026-11-29"
    assert bb_request.url.path == BODY_BATTERY_DAILY_PATH
    assert bb_request.url.params["startDate"] == "2026-11-29"
    assert bb_request.url.params["endDate"] == "2026-11-29"

    assert data["calendar_date"] == "2026-11-29"
    assert data["has_data"] is True
    assert data["hrv"] == {
        "status": "BALANCED",
        "feedback": "HRV_BALANCED_1",
        "last_night_avg_ms": 58,
        "last_night_5_min_high_ms": 80,
        "weekly_avg_ms": 55,
        "baseline": {"low_upper_ms": 45, "balanced_low_ms": 50, "balanced_upper_ms": 65},
        "measurement_start_utc": "2026-11-28T22:30:00Z",
        "measurement_end_utc": "2026-11-29T06:00:00Z",
    }
    assert data["body_battery"] == {
        "charged": 60,
        "drained": 40,
        "levels": [
            {"time_utc": "2026-11-28T23:00:00Z", "level": 30},
            {"time_utc": "2026-11-29T07:00:00Z", "level": 85},
        ],
        "events": [
            {
                "type": "SLEEP",
                "start_utc": "2026-11-28T22:30:00Z",
                "start_local": "2026-11-28T23:30:00",
                "duration_seconds": 27000,
                "impact": 55,
                "feedback": None,
            }
        ],
    }


def test_individual_readings_and_identifiers_are_not_returned() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(200, json=SYNTHETIC_HRV),
        httpx.Response(200, json=[SYNTHETIC_BODY_BATTERY]),
    ]
    raw = json.dumps(call_tool(fake, {"date": "2026-11-29"}))
    for absent in ("hrvValue", "456", "999", "markerValue"):
        assert absent not in raw


def test_level_samples_follow_value_descriptors() -> None:
    payload = SYNTHETIC_BODY_BATTERY | {
        "bodyBatteryValueDescriptorDTOList": [
            {
                "bodyBatteryValueDescriptorIndex": 0,
                "bodyBatteryValueDescriptorKey": "bodyBatteryLevel",
            },
            {"bodyBatteryValueDescriptorIndex": 1, "bodyBatteryValueDescriptorKey": "timestamp"},
        ],
        "bodyBatteryValuesArray": [[42, 1795906800000], [7]],
    }
    summary = RecoverySummary.from_garmin(date(2026, 11, 29), None, payload)
    assert summary.body_battery is not None
    assert [level.level for level in summary.body_battery.levels] == [42]


def test_missing_hrv_keeps_body_battery() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(204),
        httpx.Response(200, json=[SYNTHETIC_BODY_BATTERY]),
    ]
    data = call_tool(fake, {"date": "2026-11-29"})["data"]
    assert data["has_data"] is True
    assert data["hrv"] is None
    assert data["body_battery"]["charged"] == 60


def test_hrv_404_is_treated_as_no_data() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(404),
        httpx.Response(200, json=[SYNTHETIC_BODY_BATTERY]),
    ]
    data = call_tool(fake, {"date": "2026-11-29"})["data"]
    assert data["hrv"] is None
    assert data["body_battery"] is not None


def test_no_data_recorded() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(200, content=b""),
        # Shape Garmin returns for a date without any recorded data.
        httpx.Response(200, json=[{"date": "2026-11-29", "bodyBatteryValuesArray": []}]),
    ]
    data = call_tool(fake, {"date": "2026-11-29"})["data"]
    assert data == {
        "calendar_date": "2026-11-29",
        "has_data": False,
        "hrv": None,
        "body_battery": None,
    }


def test_hrv_without_summary_values_is_no_data() -> None:
    payload = SYNTHETIC_HRV | {"hrvSummary": {"status": None, "lastNightAvg": None}}
    summary = RecoverySummary.from_garmin(date(2026, 11, 29), payload, None)
    assert summary.hrv is None
    assert summary.has_data is False


def test_body_battery_report_for_another_date_is_ignored() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(
        httpx.Response(200, json=[SYNTHETIC_BODY_BATTERY | {"date": "2026-11-28"}])
    )
    assert build_client(fake).get_body_battery_daily(date(2026, 11, 29)) is None


@pytest.mark.parametrize("payload", [{"date": "2026-11-29"}, [1, 2]])
def test_unexpected_body_battery_shape(payload: object) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=payload))
    with pytest.raises(GarminResponseError):
        build_client(fake).get_body_battery_daily(date(2026, 11, 29))


def test_other_garmin_errors_fail_the_tool() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(403))
    assert call_tool(fake, {"date": "2026-11-29"})["error"]["code"] == "authentication_failed"


def test_invalid_garmin_payload_returns_error() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(200, json={"hrvSummary": {"lastNightAvg": "high"}}),
        httpx.Response(200, json=[SYNTHETIC_BODY_BATTERY]),
    ]
    assert call_tool(fake, {"date": "2026-11-29"})["error"]["code"] == "invalid_response"


@pytest.mark.parametrize("arguments", [{}, {"date": "2026-02-30"}, {"date": "2999-01-01"}])
def test_invalid_dates_are_rejected_before_calling_garmin(arguments: dict) -> None:
    fake = FakeGarmin()
    assert call_tool(fake, arguments)["error"]["code"] == "invalid_argument"
    assert fake.requests == []
