from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from clients.errors import GarminResponseError
from clients.garmin_client import DAILY_SUMMARY_PATH
from models.daily_health import DailyHealthSummary
from tests.helpers import FakeGarmin, build_client
from tools.common import run_tool as _run_tool
from tools.daily_health import handle_get_daily_health

# Synthetic daily user summary using Garmin's field names. Never add real Garmin data.
SYNTHETIC_SUMMARY = {
    "userProfileId": 456,
    "displayName": "synthetic-display-name",
    "uuid": "00000000-0000-0000-0000-000000000000",
    "userDailySummaryId": 789,
    "calendarDate": "2026-11-29",
    "includesWellnessData": True,
    "includesActivityData": False,
    "wellnessStartTimeGmt": "2026-11-28T23:00:00.0",
    "wellnessStartTimeLocal": "2026-11-29T00:00:00.0",
    "wellnessEndTimeGmt": "2026-11-29T23:00:00.0",
    "wellnessEndTimeLocal": "2026-11-30T00:00:00.0",
    "totalSteps": 8200,
    "dailyStepGoal": 7500,
    "totalDistanceMeters": 6400,
    "floorsAscended": 12.0,
    "floorsDescended": 11.0,
    "userFloorsAscendedGoal": 10,
    "totalKilocalories": 2400.0,
    "activeKilocalories": 520.0,
    "bmrKilocalories": 1880.0,
    "consumedKilocalories": None,
    "activeSeconds": 5400,
    "highlyActiveSeconds": 1200,
    "sedentarySeconds": 40000,
    "sleepingSeconds": 28000,
    "moderateIntensityMinutes": 20,
    "vigorousIntensityMinutes": 0,
    "intensityMinutesGoal": 150,
    "restingHeartRate": 50,
    "minHeartRate": 46,
    "maxHeartRate": 130,
    "lastSevenDaysAvgRestingHeartRate": 51,
    "averageStressLevel": 25,
    "maxStressLevel": 90,
    "stressQualifier": "BALANCED",
    "restStressDuration": 30000,
    "lowStressDuration": 15000,
    "mediumStressDuration": 4000,
    "highStressDuration": 600,
    "activityStressDuration": 3000,
    "uncategorizedStressDuration": 2000,
    "bodyBatteryHighestValue": 80,
    "bodyBatteryLowestValue": 20,
    "bodyBatteryMostRecentValue": 25,
    "bodyBatteryAtWakeTime": 78,
    "bodyBatteryChargedValue": 55,
    "bodyBatteryDrainedValue": 60,
    "avgWakingRespirationValue": 14.0,
    "lowestRespirationValue": 9.0,
    "highestRespirationValue": 20.0,
    "averageSpo2": None,
    "lowestSpo2": None,
    "latestSpo2": None,
}


def call_tool(fake: FakeGarmin, arguments: dict) -> dict:
    context = json.dumps({"arguments": arguments})
    return json.loads(
        _run_tool("get_daily_health", context, handle_get_daily_health, lambda: build_client(fake))
    )


def test_get_daily_health_returns_compact_summary() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=SYNTHETIC_SUMMARY))

    data = call_tool(fake, {"date": "2026-11-29"})["data"]

    request = fake.data_requests[0]
    assert request.url.path == DAILY_SUMMARY_PATH
    assert request.url.params["calendarDate"] == "2026-11-29"
    assert data["calendar_date"] == "2026-11-29"
    assert data["has_data"] is True
    assert data["day_start_utc"] == "2026-11-28T23:00:00Z"
    assert data["day_start_local"] == "2026-11-29T00:00:00"
    assert data["day_end_local"] == "2026-11-30T00:00:00"
    assert data["movement"] == {
        "steps": 8200,
        "step_goal": 7500,
        "distance_meters": 6400.0,
        "floors_ascended": 12.0,
        "floors_descended": 11.0,
        "floors_ascended_goal": 10,
    }
    assert data["calories"] == {"total_kcal": 2400.0, "active_kcal": 520.0, "bmr_kcal": 1880.0}
    assert data["heart_rate"] == {
        "resting_bpm": 50,
        "min_bpm": 46,
        "max_bpm": 130,
        "resting_7_day_avg_bpm": 51,
    }
    assert data["stress"]["average_level"] == 25
    assert data["stress"]["qualifier"] == "BALANCED"
    assert data["stress"]["high_seconds"] == 600
    assert data["body_battery"] == {
        "highest": 80,
        "lowest": 20,
        "most_recent": 25,
        "at_wake": 78,
        "charged": 55,
        "drained": 60,
    }
    assert data["activity_time"]["vigorous_intensity_minutes"] == 0
    assert data["respiration"]["avg_waking_brpm"] == 14.0
    assert data["spo2"] == {"average_percent": None, "lowest_percent": None, "latest_percent": None}


def test_identifying_fields_are_not_returned() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=SYNTHETIC_SUMMARY))
    raw = json.dumps(call_tool(fake, {"date": "2026-11-29"}))
    for secret in ("456", "789", "synthetic-display-name", "00000000-0000"):
        assert secret not in raw


@pytest.mark.parametrize("level", [-1, -2])
def test_negative_stress_levels_mean_no_value(level: int) -> None:
    raw = SYNTHETIC_SUMMARY | {"averageStressLevel": level, "maxStressLevel": level}
    summary = DailyHealthSummary.from_garmin(date(2026, 11, 29), raw)
    assert summary.stress is not None
    assert summary.stress.average_level is None
    assert summary.stress.max_level is None


@pytest.mark.parametrize(
    "response",
    [
        httpx.Response(204),
        # Shape Garmin returns for a date without any recorded data.
        httpx.Response(
            200,
            json={
                "userProfileId": 456,
                "calendarDate": "2026-11-29",
                "source": "GARMIN",
                "includesWellnessData": False,
                "totalSteps": None,
            },
        ),
    ],
)
def test_no_data_recorded(response: httpx.Response) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(response)
    data = call_tool(fake, {"date": "2026-11-29"})["data"]
    assert data.pop("calendar_date") == "2026-11-29"
    assert data.pop("has_data") is False
    assert set(data) == set(DailyHealthSummary.model_fields) - {"calendar_date", "has_data"}
    assert all(value is None for value in data.values())


def test_invalid_garmin_payload_returns_error() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json={"totalSteps": "many"}))
    assert call_tool(fake, {"date": "2026-11-29"})["error"]["code"] == "invalid_response"


def test_unexpected_payload_shape() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=[1, 2]))
    with pytest.raises(GarminResponseError):
        build_client(fake).get_daily_summary(date(2026, 11, 29))


def test_garmin_errors_are_returned_as_structured_errors() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(404))
    assert call_tool(fake, {"date": "2026-11-29"})["error"]["code"] == "not_found"


@pytest.mark.parametrize("arguments", [{}, {"date": "2026-02-30"}, {"date": "2999-01-01"}])
def test_invalid_dates_are_rejected_before_calling_garmin(arguments: dict) -> None:
    fake = FakeGarmin()
    assert call_tool(fake, arguments)["error"]["code"] == "invalid_argument"
    assert fake.requests == []


def test_floors_are_rounded_to_one_decimal() -> None:
    raw = SYNTHETIC_SUMMARY | {"floorsAscended": 1.66535, "floorsDescended": 0.80479}
    summary = DailyHealthSummary.from_garmin(date(2026, 11, 29), raw)
    assert summary.movement is not None
    assert summary.movement.floors_ascended == 1.7
    assert summary.movement.floors_descended == 0.8
