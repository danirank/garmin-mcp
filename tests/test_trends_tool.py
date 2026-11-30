from __future__ import annotations

import json
from datetime import date, timedelta

import httpx
import pytest

from clients.errors import GarminResponseError
from clients.garmin_client import DAILY_SUMMARIES_PATH
from models.trends import build_health_trends
from tests.helpers import FakeGarmin, build_client
from tools.common import run_tool as _run_tool
from tools.trends import handle_get_health_trends

# Synthetic payloads using Garmin's field names. Never add real Garmin data.


def summary(day: str, *, steps: int = 8000, resting: int = 50, stress: int = 25) -> dict:
    return {
        "calendarDate": day,
        "userProfilePk": 456,
        "uuid": "00000000-0000-0000-0000-000000000000",
        "includesWellnessData": True,
        "movement": {
            "steps": {"value": steps, "goal": 7500, "distanceInMeters": steps * 0.8},
            "pushes": {},
            "floorsAscended": {"value": 10, "goal": 10, "distanceInMeters": 30.0},
        },
        "calories": {"burnedTotal": 2400, "burnedActive": 500, "burnedResting": 1900},
        "heartRate": {"restingValue": resting, "maxValue": 150, "minValue": 45},
        "intensityMinutes": {"moderate": 10, "vigorous": 20, "goal": 150},
        "stress": {"avgLevel": stress, "maxLevel": 90, "qualifier": "balanced"},
        "bodyBattery": {"maxValue": 80, "minValue": 20, "chargedValue": 60, "drainedValue": 55},
        "respiration": {"avgValue": 14},
    }


def hrv_night(day: str, avg: int = 50) -> dict:
    return {
        "calendarDate": day,
        "lastNightAvg": avg,
        "weeklyAvg": 52,
        "lastNight5MinHigh": 70,
        "status": "BALANCED",
        "feedbackPhrase": "HRV_BALANCED_1",
        "baseline": {"lowUpper": 44, "balancedLow": 48, "balancedUpper": 66},
    }


def call_tool(fake: FakeGarmin, arguments: dict) -> dict:
    context = json.dumps({"arguments": arguments})
    return json.loads(
        _run_tool(
            "get_health_trends", context, handle_get_health_trends, lambda: build_client(fake)
        )
    )


def test_short_range_returns_daily_rows() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(
            200,
            json={
                "data": [
                    summary("2026-11-28", steps=6000, resting=48),
                    summary("2026-11-30", steps=10000, resting=52),
                ]
            },
        ),
        httpx.Response(
            200,
            json={"userProfilePk": 456, "hrvSummaries": [hrv_night("2026-11-30", avg=60)]},
        ),
    ]

    data = call_tool(fake, {"start_date": "2026-11-28", "end_date": "2026-11-30"})["data"]

    summaries_request, hrv_request = fake.data_requests
    assert summaries_request.url.path == DAILY_SUMMARIES_PATH
    assert summaries_request.url.params["startDate"] == "2026-11-28"
    assert summaries_request.url.params["endDate"] == "2026-11-30"
    assert hrv_request.url.path == "/hrv-service/hrv/daily/2026-11-28/2026-11-30"

    assert data["granularity"] == "day"
    assert data["summary"]["days_with_data"] == 2
    assert data["summary"]["hrv_nights"] == 1
    assert data["summary"]["steps"] == 8000.0
    assert data["summary"]["distance_meters"] == 6400.0
    assert data["summary"]["resting_heart_rate_bpm"] == 50.0
    assert data["summary"]["hrv_last_night_avg_ms"] == 60.0

    rows = data["rows"]
    assert [row["period_start"] for row in rows] == ["2026-11-28", "2026-11-29", "2026-11-30"]
    first, missing, last = rows
    assert first["period_end"] == "2026-11-28"
    assert first["steps"] == 6000.0
    assert first["stress_qualifier"] == "BALANCED"
    assert first["hrv_status"] is None
    assert first["hrv_last_night_avg_ms"] is None
    assert missing["days_with_data"] == 0
    assert all(
        missing[key] is None
        for key in missing
        if key not in ("period_start", "period_end", "days_with_data", "hrv_nights")
    )
    assert last["hrv_status"] == "BALANCED"
    assert last["hrv_last_night_avg_ms"] == 60.0
    assert last["body_battery_charged"] == 60.0


def test_identifiers_are_not_returned() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(200, json={"data": [summary("2026-11-30")]}),
        httpx.Response(200, json={"userProfilePk": 456, "hrvSummaries": []}),
    ]
    raw = json.dumps(call_tool(fake, {"start_date": "2026-11-30", "end_date": "2026-11-30"}))
    assert "456" not in raw
    assert "00000000-0000" not in raw


def test_long_range_returns_weekly_rows_starting_on_monday() -> None:
    start = date(2026, 10, 1)  # a Thursday
    end = date(2026, 11, 30)  # a Monday
    days = [start + timedelta(days=i) for i in range((end - start).days + 1)]
    summaries = [summary(d.isoformat(), steps=1000 * (i % 7)) for i, d in enumerate(days)]

    trends = build_health_trends(start, end, summaries, [])

    assert trends.granularity == "week"
    assert trends.rows[0].period_start == start
    assert trends.rows[0].period_end == date(2026, 10, 4)  # the first Sunday
    assert all(row.period_start.weekday() == 0 for row in trends.rows[1:])
    assert all(row.period_end.weekday() == 6 for row in trends.rows[:-1])
    assert trends.rows[-1].period_start == trends.rows[-1].period_end == end
    assert sum(row.days_with_data for row in trends.rows) == len(days)
    assert trends.rows[0].days_with_data == 4
    assert trends.rows[0].steps == 1500.0  # mean of 0, 1000, 2000, 3000
    assert trends.rows[0].stress_qualifier is None  # daily rows only
    assert trends.summary.days_with_data == len(days)


def test_granularity_switches_after_31_days() -> None:
    start = date(2026, 10, 1)
    assert build_health_trends(start, start + timedelta(days=30), [], []).granularity == "day"
    assert build_health_trends(start, start + timedelta(days=31), [], []).granularity == "week"


@pytest.mark.parametrize("level", [-1, -2])
def test_negative_stress_levels_are_excluded_from_averages(level: int) -> None:
    trends = build_health_trends(
        date(2026, 11, 29),
        date(2026, 11, 30),
        [summary("2026-11-29", stress=level), summary("2026-11-30", stress=30)],
        [],
    )
    assert trends.rows[0].avg_stress_level is None
    assert trends.summary.avg_stress_level == 30.0


def test_days_without_wellness_data_are_ignored() -> None:
    raw = summary("2026-11-30") | {"includesWellnessData": False}
    trends = build_health_trends(date(2026, 11, 30), date(2026, 11, 30), [raw], [])
    assert trends.summary.days_with_data == 0
    assert trends.summary.steps is None


def test_hrv_404_keeps_daily_summaries() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(200, json={"data": [summary("2026-11-30")]}),
        httpx.Response(404),
    ]
    data = call_tool(fake, {"start_date": "2026-11-30", "end_date": "2026-11-30"})["data"]
    assert data["summary"]["days_with_data"] == 1
    assert data["summary"]["hrv_nights"] == 0
    assert data["summary"]["hrv_last_night_avg_ms"] is None


def test_no_data_in_range() -> None:
    fake = FakeGarmin()
    fake.data_responses += [httpx.Response(200, json={"data": []}), httpx.Response(204)]
    data = call_tool(fake, {"start_date": "2026-11-29", "end_date": "2026-11-30"})["data"]
    assert data["summary"]["days_with_data"] == 0
    assert data["summary"]["steps"] is None
    assert len(data["rows"]) == 2


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"start_date": "2026-11-01"},
        {"start_date": "2026-11-30", "end_date": "2026-11-01"},
        {"start_date": "2025-01-01", "end_date": "2026-11-30"},
        {"start_date": "2026-11-01", "end_date": "2999-01-01"},
    ],
)
def test_invalid_ranges_are_rejected_before_calling_garmin(arguments: dict) -> None:
    fake = FakeGarmin()
    assert call_tool(fake, arguments)["error"]["code"] == "invalid_argument"
    assert fake.requests == []


def test_invalid_garmin_payload_returns_error() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(
            200, json={"data": [{"calendarDate": "2026-11-30", "movement": {"steps": 8000}}]}
        ),
        httpx.Response(200, json={"hrvSummaries": []}),
    ]
    result = call_tool(fake, {"start_date": "2026-11-30", "end_date": "2026-11-30"})
    assert result["error"]["code"] == "invalid_response"


@pytest.mark.parametrize("payload", [[1, 2], {"data": {"x": 1}}, {"data": [1]}])
def test_unexpected_daily_summaries_shape(payload: object) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=payload))
    with pytest.raises(GarminResponseError):
        build_client(fake).get_daily_summaries(date(2026, 11, 1), date(2026, 11, 30))
