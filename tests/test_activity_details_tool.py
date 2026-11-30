from __future__ import annotations

import json

import httpx
import pytest

from models.activity_details import ActivityDetails, GarminActivityDetails
from tests.helpers import FakeGarmin, build_client
from tools.activity_details import handle_get_activity_details, parse_activity_id
from tools.common import ToolInputError
from tools.common import run_tool as _run_tool

FULLWIDTH_12 = chr(0xFF11) + chr(0xFF12)  # "12" in fullwidth digits

# Synthetic activity details using Garmin's field names. Never add real Garmin data.
SYNTHETIC_DETAILS = {
    "activityId": 1001,
    "activityUUID": {"uuid": "00000000-0000-0000-0000-000000000000"},
    "activityName": "Synthetic Run",
    "userProfileId": 456,
    "isMultiSportParent": False,
    "activityTypeDTO": {"typeId": 1, "typeKey": "running", "parentTypeId": 17},
    "eventTypeDTO": {"typeId": 9, "typeKey": "uncategorized"},
    "accessControlRuleDTO": {"typeId": 2, "typeKey": "private"},
    "timeZoneUnitDTO": {"timeZone": "Europe/Stockholm"},
    "locationName": "Synthetic Town",
    "metadataDTO": {
        "lapCount": 4,
        "childIds": [],
        "manualActivity": False,
        "personalRecord": True,
        "manufacturer": "GARMIN",
        "userInfoDto": {
            "userProfilePk": 456,
            "displayname": "synthetic-owner",
            "fullname": "Synthetic Owner",
            "profileImageUrlSmall": "https://example.test/owner.png",
        },
    },
    "summaryDTO": {
        "startTimeLocal": "2026-11-20T18:00:00.0",
        "startTimeGMT": "2026-11-20T17:00:00.0",
        "startLatitude": 59.123456,
        "startLongitude": 18.654321,
        "endLatitude": 59.223456,
        "endLongitude": 18.754321,
        "distance": 5012.345,
        "duration": 1800.4,
        "movingDuration": 1790.0,
        "elapsedDuration": 1850.6,
        "calories": 400.0,
        "steps": 5000,
        "averageHR": 150.0,
        "maxHR": 175.0,
        "minHR": 95.0,
        "averageSpeed": 2.784,
        "averageMovingSpeed": 2.8,
        "maxSpeed": 3.512,
        "avgGradeAdjustedSpeed": 2.81,
        "elevationGain": 40.0,
        "elevationLoss": 38.0,
        "minElevation": 10.0,
        "maxElevation": 50.0,
        "averagePower": 300.0,
        "maxPower": 400.0,
        "minPower": 0.0,
        "normalizedPower": 310.0,
        "averageRunCadence": 165.234,
        "maxRunCadence": 180.0,
        "strideLength": 101.234,
        "groundContactTime": 250.56,
        "verticalOscillation": 8.24,
        "verticalRatio": 8.1,
        "averageTemperature": 12.3,
        "minTemperature": 10.0,
        "maxTemperature": 20.0,
        "trainingEffect": 3.1234,
        "anaerobicTrainingEffect": 0.5,
        "trainingEffectLabel": "TEMPO",
        "aerobicTrainingEffectMessage": "IMPROVING_AEROBIC_BASE_8",
        "anaerobicTrainingEffectMessage": "NO_ANAEROBIC_BENEFIT_0",
        "differenceBodyBattery": -12,
        "moderateIntensityMinutes": 5,
        "vigorousIntensityMinutes": 25,
        "directWorkoutRpe": 70,
        "directWorkoutFeel": 75,
        "totalWork": 90.0,
    },
    "splitSummaries": [
        {
            "splitType": "RWD_RUN",
            "noOfSplits": 1,
            "duration": 1780.2,
            "distance": 5000.0,
            "averageSpeed": 2.809,
            "averageHR": 151.0,
        }
    ],
}


def call_tool(fake: FakeGarmin, arguments: dict) -> dict:
    context = json.dumps({"arguments": arguments})
    return json.loads(
        _run_tool(
            "get_activity_details",
            context,
            handle_get_activity_details,
            lambda: build_client(fake),
        )
    )


def test_get_activity_details_returns_compact_details() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=SYNTHETIC_DETAILS))

    data = call_tool(fake, {"activity_id": "1001"})["data"]

    assert fake.data_requests[0].url.path == "/activity-service/activity/1001"
    assert data == {
        "activity_id": 1001,
        "name": "Synthetic Run",
        "type": "running",
        "is_multisport_parent": False,
        "child_activity_ids": None,
        "start_utc": "2026-11-20T17:00:00Z",
        "start_local": "2026-11-20T18:00:00",
        "time_zone": "Europe/Stockholm",
        "lap_count": 4,
        "duration_seconds": 1800,
        "moving_duration_seconds": 1790,
        "elapsed_duration_seconds": 1851,
        "distance_meters": 5012.3,
        "calories_kcal": 400.0,
        "steps": 5000,
        "heart_rate": {"avg_bpm": 150.0, "max_bpm": 175.0, "min_bpm": 95.0},
        "speed": {
            "avg_mps": 2.78,
            "avg_moving_mps": 2.8,
            "max_mps": 3.51,
            "avg_grade_adjusted_mps": 2.81,
        },
        "elevation": {
            "gain_meters": 40.0,
            "loss_meters": 38.0,
            "min_meters": 10.0,
            "max_meters": 50.0,
        },
        "power": {
            "avg_watts": 300.0,
            "max_watts": 400.0,
            "min_watts": 0.0,
            "normalized_watts": 310.0,
        },
        "running_dynamics": {
            "avg_cadence_spm": 165.2,
            "max_cadence_spm": 180.0,
            "stride_length_cm": 101.2,
            "ground_contact_time_ms": 250.6,
            "vertical_oscillation_cm": 8.2,
            "vertical_ratio_percent": 8.1,
        },
        "temperature": {"avg_celsius": 12.3, "min_celsius": 10.0, "max_celsius": 20.0},
        "training_effect": {
            "aerobic": 3.1,
            "anaerobic": 0.5,
            "label": "TEMPO",
            "aerobic_message": "IMPROVING_AEROBIC_BASE_8",
            "anaerobic_message": "NO_ANAEROBIC_BENEFIT_0",
        },
        "body_battery_impact": -12,
        "moderate_intensity_minutes": 5,
        "vigorous_intensity_minutes": 25,
        "perceived_effort": {"rpe": 7.0, "feel": "strong"},
        "segments": [
            {
                "type": "RWD_RUN",
                "count": 1,
                "duration_seconds": 1780,
                "distance_meters": 5000.0,
                "avg_speed_mps": 2.81,
                "avg_heart_rate_bpm": 151.0,
            }
        ],
        "is_manual": False,
        "is_personal_record": True,
        "device_manufacturer": "GARMIN",
    }


def test_location_and_owner_fields_are_not_returned() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=SYNTHETIC_DETAILS))
    raw = json.dumps(call_tool(fake, {"activity_id": "1001"}))
    for absent in (
        "59.1",
        "18.6",
        "Synthetic Town",
        "Synthetic Owner",
        "synthetic-owner",
        "owner.png",
        "456",
        "00000000-0000",
        "private",
    ):
        assert absent not in raw


def test_sparse_activity_groups_are_null() -> None:
    details = ActivityDetails.from_garmin(GarminActivityDetails.model_validate({"activityId": 7}))
    data = details.model_dump()
    assert data.pop("activity_id") == 7
    assert all(value is None for value in data.values())


def test_multisport_children_are_listed() -> None:
    payload = SYNTHETIC_DETAILS | {
        "isMultiSportParent": True,
        "metadataDTO": {"childIds": [2001, 2002]},
    }
    details = ActivityDetails.from_garmin(GarminActivityDetails.model_validate(payload))
    assert details.is_multisport_parent is True
    assert details.child_activity_ids == [2001, 2002]


@pytest.mark.parametrize(
    ("feel", "label"),
    [
        (0, "very_weak"),
        (25, "weak"),
        (50, "normal"),
        (75, "strong"),
        (100, "very_strong"),
        (33, None),
    ],
)
def test_feel_labels(feel: int, label: str | None) -> None:
    payload = SYNTHETIC_DETAILS | {
        "summaryDTO": {"directWorkoutFeel": feel, "directWorkoutRpe": None}
    }
    details = ActivityDetails.from_garmin(GarminActivityDetails.model_validate(payload))
    if label is None:
        assert details.perceived_effort is None
    else:
        assert details.perceived_effort is not None
        assert details.perceived_effort.feel == label


@pytest.mark.parametrize("response", [httpx.Response(404), httpx.Response(204)])
def test_unknown_activity_is_not_found(response: httpx.Response) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(response)
    error = call_tool(fake, {"activity_id": "999"})["error"]
    assert error == {"code": "not_found", "message": "Garmin has no activity with id 999."}


def test_activity_without_id_is_invalid_response() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json={"activityName": "x"}))
    assert call_tool(fake, {"activity_id": "1001"})["error"]["code"] == "invalid_response"


@pytest.mark.parametrize(
    ("value", "expected"),
    [("24865051562", 24865051562), (" 42 ", 42), (42, 42)],
)
def test_parse_activity_id(value: object, expected: int) -> None:
    assert parse_activity_id(value) == expected


@pytest.mark.parametrize(
    "value",
    # Fullwidth digits: str.isdigit() accepts them, the parser must not.
    [None, "", "0", "-5", "12a", "1.5", 1.5, True, FULLWIDTH_12, "9" * 20, "../activity/1", [1]],
)
def test_invalid_activity_ids_are_rejected_before_calling_garmin(value: object) -> None:
    with pytest.raises(ToolInputError):
        parse_activity_id(value)
    fake = FakeGarmin()
    arguments = {} if value is None else {"activity_id": value}
    assert call_tool(fake, arguments)["error"]["code"] == "invalid_argument"
    assert fake.requests == []
