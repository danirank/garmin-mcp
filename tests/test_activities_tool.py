from __future__ import annotations

import json
from datetime import date

import httpx
import pytest

from clients.errors import GarminResponseError
from clients.garmin_client import ACTIVITIES_SEARCH_PATH
from tests.helpers import FakeGarmin, build_client
from tools.activities import MAX_ACTIVITIES, handle_get_activities
from tools.common import run_tool as _run_tool

# Synthetic activity using Garmin's field names. Never add real Garmin data.
SYNTHETIC_ACTIVITY = {
    "activityId": 1001,
    "activityName": "Synthetic Run",
    "activityType": {"typeId": 1, "typeKey": "running", "parentTypeId": 17},
    "startTimeLocal": "2026-11-20 18:00:00",
    "startTimeGMT": "2026-11-20 17:00:00",
    "beginTimestamp": 1795194000000,
    "duration": 1800.4,
    "movingDuration": 1790.0,
    "elapsedDuration": 1850.6,
    "distance": 5012.345,
    "calories": 400.0,
    "averageHR": 150.0,
    "maxHR": 175.0,
    "averageSpeed": 2.784,
    "maxSpeed": 3.512,
    "elevationGain": 40.0,
    "elevationLoss": 38.0,
    "averageRunningCadenceInStepsPerMinute": 165.234,
    "steps": 5000,
    "aerobicTrainingEffect": 3.1234,
    "anaerobicTrainingEffect": 0.5,
    "trainingEffectLabel": "TEMPO",
    "activityTrainingLoad": 95.67,
    "differenceBodyBattery": -12,
    "moderateIntensityMinutes": 5,
    "vigorousIntensityMinutes": 25,
    "hrTimeInZone_1": 60.2,
    "hrTimeInZone_2": 300.0,
    "hrTimeInZone_3": 900.0,
    "hrTimeInZone_4": 500.0,
    "hrTimeInZone_5": 40.0,
    "manualActivity": False,
    "pr": False,
    # Fields that must never be returned.
    "ownerId": 456,
    "ownerFullName": "Synthetic Owner",
    "ownerDisplayName": "synthetic-owner",
    "ownerProfileImageUrlSmall": "https://example.test/owner.png",
    "startLatitude": 59.123456,
    "startLongitude": 18.654321,
    "endLatitude": 59.223456,
    "endLongitude": 18.754321,
    "locationName": "Synthetic Town",
    "activityUUID": "00000000-0000-0000-0000-000000000000",
}


def call_tool(fake: FakeGarmin, arguments: dict) -> dict:
    context = json.dumps({"arguments": arguments})
    return json.loads(
        _run_tool("get_activities", context, handle_get_activities, lambda: build_client(fake))
    )


def test_get_activities_returns_compact_list() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=[SYNTHETIC_ACTIVITY]))

    data = call_tool(fake, {"start_date": "2026-11-01", "end_date": "2026-11-30"})["data"]

    request = fake.data_requests[0]
    assert request.url.path == ACTIVITIES_SEARCH_PATH
    assert request.url.params["startDate"] == "2026-11-01"
    assert request.url.params["endDate"] == "2026-11-30"
    assert request.url.params["start"] == "0"
    assert request.url.params["limit"] == str(MAX_ACTIVITIES + 1)

    assert data["start_date"] == "2026-11-01"
    assert data["end_date"] == "2026-11-30"
    assert data["count"] == 1
    assert data["truncated"] is False
    activity = data["activities"][0]
    assert activity == {
        "activity_id": 1001,
        "name": "Synthetic Run",
        "type": "running",
        "start_utc": "2026-11-20T17:00:00Z",
        "start_local": "2026-11-20T18:00:00",
        "duration_seconds": 1800,
        "moving_duration_seconds": 1790,
        "elapsed_duration_seconds": 1851,
        "distance_meters": 5012.3,
        "calories_kcal": 400.0,
        "avg_heart_rate_bpm": 150.0,
        "max_heart_rate_bpm": 175.0,
        "avg_speed_mps": 2.78,
        "max_speed_mps": 3.51,
        "elevation_gain_meters": 40.0,
        "elevation_loss_meters": 38.0,
        "avg_power_watts": None,
        "normalized_power_watts": None,
        "avg_running_cadence_spm": 165.2,
        "steps": 5000,
        "aerobic_training_effect": 3.1,
        "anaerobic_training_effect": 0.5,
        "training_effect_label": "TEMPO",
        "training_load": 95.7,
        "body_battery_impact": -12,
        "moderate_intensity_minutes": 5,
        "vigorous_intensity_minutes": 25,
        "heart_rate_zones": {
            "zone_1_seconds": 60,
            "zone_2_seconds": 300,
            "zone_3_seconds": 900,
            "zone_4_seconds": 500,
            "zone_5_seconds": 40,
        },
        "is_manual": False,
        "is_personal_record": False,
    }


def test_location_and_owner_fields_are_not_returned() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=[SYNTHETIC_ACTIVITY]))
    raw = json.dumps(call_tool(fake, {"start_date": "2026-11-01", "end_date": "2026-11-30"}))
    for absent in (
        "59.1",
        "18.6",
        "Synthetic Town",
        "Synthetic Owner",
        "synthetic-owner",
        "owner.png",
        "456",
        "00000000-0000",
    ):
        assert absent not in raw


def test_list_is_truncated_at_maximum() -> None:
    fake = FakeGarmin()
    many = [SYNTHETIC_ACTIVITY | {"activityId": i} for i in range(MAX_ACTIVITIES + 1)]
    fake.data_responses.append(httpx.Response(200, json=many))
    data = call_tool(fake, {"start_date": "2026-01-01", "end_date": "2026-11-30"})["data"]
    assert data["count"] == MAX_ACTIVITIES
    assert data["truncated"] is True
    assert [a["activity_id"] for a in data["activities"]] == list(range(MAX_ACTIVITIES))


@pytest.mark.parametrize("response", [httpx.Response(200, json=[]), httpx.Response(204)])
def test_no_activities(response: httpx.Response) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(response)
    data = call_tool(fake, {"start_date": "2026-11-01", "end_date": "2026-11-30"})["data"]
    assert data["count"] == 0
    assert data["truncated"] is False
    assert data["activities"] == []


def test_sparse_activity_has_nulls_not_zeros() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=[{"activityId": 7}]))
    activity = call_tool(fake, {"start_date": "2026-11-01", "end_date": "2026-11-01"})["data"][
        "activities"
    ][0]
    assert activity.pop("activity_id") == 7
    assert all(value is None for value in activity.values())


def test_single_day_range_is_allowed() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=[]))
    result = call_tool(fake, {"start_date": "2026-11-29", "end_date": "2026-11-29"})
    assert result["data"]["count"] == 0


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"start_date": "2026-11-01"},
        {"end_date": "2026-11-30"},
        {"start_date": "2026-11-30", "end_date": "2026-11-01"},
        {"start_date": "2025-01-01", "end_date": "2026-11-30"},
        {"start_date": "2026-11-01", "end_date": "2999-01-01"},
        {"start_date": "2026-11-01", "end_date": "30/11/2026"},
    ],
)
def test_invalid_ranges_are_rejected_before_calling_garmin(arguments: dict) -> None:
    fake = FakeGarmin()
    assert call_tool(fake, arguments)["error"]["code"] == "invalid_argument"
    assert fake.requests == []


def test_activity_without_id_is_invalid_response() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=[{"activityName": "x"}]))
    result = call_tool(fake, {"start_date": "2026-11-01", "end_date": "2026-11-30"})
    assert result["error"]["code"] == "invalid_response"


@pytest.mark.parametrize("payload", [{"activities": []}, [1, 2]])
def test_unexpected_payload_shape(payload: object) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=payload))
    with pytest.raises(GarminResponseError):
        build_client(fake).get_activities(date(2026, 11, 1), date(2026, 11, 30), limit=10)
