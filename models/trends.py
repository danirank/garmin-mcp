"""Health trend models.

Sources:
- GET /usersummary-service/v2/dailysummaries?startDate=&endDate= (one entry per day with
  data; days without data are absent);
- GET /hrv-service/hrv/daily/{start}/{end} (one entry per night with HRV data).

`HealthTrends` is the compact tool output: a summary over the whole range plus one row
per day (short ranges) or per Monday-to-Sunday week (long ranges). Weekly rows hold
per-day averages over the days that have data. Units are part of the field names, and
None (JSON null) always means "no value from Garmin", never zero.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date, timedelta
from statistics import fmean
from typing import Any, Literal

from pydantic import Field

from models.common import GarminModel, OutputModel, StressLevel, round_1

# ---------------------------------------------------------------------------
# Garmin responses
# ---------------------------------------------------------------------------


class GarminMovementValue(GarminModel):
    """v2 daily summaries nest movement values, e.g. {"value": 8000, "goal": 7500,
    "distanceInMeters": 6400.0}."""

    value: int | None = None
    goal: int | None = None
    distance_in_meters: float | None = Field(default=None, alias="distanceInMeters")


class GarminMovement(GarminModel):
    steps: GarminMovementValue | None = None


class GarminCalories(GarminModel):
    burned_total: int | None = Field(default=None, alias="burnedTotal")
    burned_active: int | None = Field(default=None, alias="burnedActive")


class GarminHeartRate(GarminModel):
    resting_value: int | None = Field(default=None, alias="restingValue")
    max_value: int | None = Field(default=None, alias="maxValue")


class GarminIntensityMinutes(GarminModel):
    moderate: int | None = None
    vigorous: int | None = None


class GarminStress(GarminModel):
    avg_level: StressLevel = Field(default=None, alias="avgLevel")
    qualifier: str | None = None


class GarminBodyBatterySummary(GarminModel):
    max_value: int | None = Field(default=None, alias="maxValue")
    min_value: int | None = Field(default=None, alias="minValue")
    charged_value: int | None = Field(default=None, alias="chargedValue")
    drained_value: int | None = Field(default=None, alias="drainedValue")


class GarminRespiration(GarminModel):
    avg_value: float | None = Field(default=None, alias="avgValue")


class GarminDailySummaryV2(GarminModel):
    calendar_date: date = Field(alias="calendarDate")
    includes_wellness_data: bool | None = Field(default=None, alias="includesWellnessData")
    movement: GarminMovement | None = None
    calories: GarminCalories | None = None
    heart_rate: GarminHeartRate | None = Field(default=None, alias="heartRate")
    intensity_minutes: GarminIntensityMinutes | None = Field(default=None, alias="intensityMinutes")
    stress: GarminStress | None = None
    body_battery: GarminBodyBatterySummary | None = Field(default=None, alias="bodyBattery")
    respiration: GarminRespiration | None = None


class GarminHrvNight(GarminModel):
    calendar_date: date = Field(alias="calendarDate")
    last_night_avg: int | None = Field(default=None, alias="lastNightAvg")
    weekly_avg: int | None = Field(default=None, alias="weeklyAvg")
    status: str | None = None


# ---------------------------------------------------------------------------
# Tool output
# ---------------------------------------------------------------------------


class TrendMetrics(OutputModel):
    steps: float | None
    distance_meters: float | None
    total_kcal: float | None
    active_kcal: float | None
    moderate_intensity_minutes: float | None
    vigorous_intensity_minutes: float | None
    resting_heart_rate_bpm: float | None
    max_heart_rate_bpm: float | None
    avg_stress_level: float | None = Field(description="Garmin stress level 0-100.")
    body_battery_max: float | None = Field(description="Body Battery level 0-100.")
    body_battery_min: float | None
    body_battery_charged: float | None
    body_battery_drained: float | None
    avg_respiration_brpm: float | None
    hrv_last_night_avg_ms: float | None


class TrendRow(TrendMetrics):
    period_start: date
    period_end: date
    days_with_data: int
    hrv_nights: int
    stress_qualifier: str | None = Field(description="Daily rows only.")
    hrv_status: str | None = Field(description="Daily rows only.")


class TrendSummary(TrendMetrics):
    days_with_data: int
    hrv_nights: int


class HealthTrends(OutputModel):
    start_date: date
    end_date: date
    granularity: Literal["day", "week"] = Field(
        description="day for ranges up to 31 days, otherwise Monday-to-Sunday weeks."
    )
    summary: TrendSummary = Field(
        description="Per-day averages over the days in the range that have data."
    )
    rows: list[TrendRow]


# ---------------------------------------------------------------------------
# Aggregation
# ---------------------------------------------------------------------------

DAILY_GRANULARITY_MAX_DAYS = 31


@dataclass(frozen=True)
class _Day:
    """One day's metric values, flattened from the Garmin models."""

    day: date
    values: dict[str, float | None]
    stress_qualifier: str | None
    hrv_status: str | None
    has_summary: bool
    has_hrv: bool


_METRICS: dict[str, Callable[[GarminDailySummaryV2], float | None]] = {
    "steps": lambda s: s.movement.steps.value if s.movement and s.movement.steps else None,
    "distance_meters": lambda s: (
        s.movement.steps.distance_in_meters if s.movement and s.movement.steps else None
    ),
    "total_kcal": lambda s: s.calories.burned_total if s.calories else None,
    "active_kcal": lambda s: s.calories.burned_active if s.calories else None,
    "moderate_intensity_minutes": lambda s: (
        s.intensity_minutes.moderate if s.intensity_minutes else None
    ),
    "vigorous_intensity_minutes": lambda s: (
        s.intensity_minutes.vigorous if s.intensity_minutes else None
    ),
    "resting_heart_rate_bpm": lambda s: s.heart_rate.resting_value if s.heart_rate else None,
    "max_heart_rate_bpm": lambda s: s.heart_rate.max_value if s.heart_rate else None,
    "avg_stress_level": lambda s: s.stress.avg_level if s.stress else None,
    "body_battery_max": lambda s: s.body_battery.max_value if s.body_battery else None,
    "body_battery_min": lambda s: s.body_battery.min_value if s.body_battery else None,
    "body_battery_charged": lambda s: s.body_battery.charged_value if s.body_battery else None,
    "body_battery_drained": lambda s: s.body_battery.drained_value if s.body_battery else None,
    "avg_respiration_brpm": lambda s: s.respiration.avg_value if s.respiration else None,
}
_METRIC_NAMES = [*_METRICS, "hrv_last_night_avg_ms"]


def _days(
    start_date: date,
    end_date: date,
    raw_summaries: Iterable[dict[str, Any]],
    raw_hrv: Iterable[dict[str, Any]],
) -> list[_Day]:
    summaries: dict[date, GarminDailySummaryV2] = {}
    for raw in raw_summaries:
        summary = GarminDailySummaryV2.model_validate(raw)
        if summary.includes_wellness_data is not False:
            summaries[summary.calendar_date] = summary
    hrv: dict[date, GarminHrvNight] = {}
    for raw in raw_hrv:
        night = GarminHrvNight.model_validate(raw)
        if night.last_night_avg is not None:
            hrv[night.calendar_date] = night

    days = []
    current = start_date
    while current <= end_date:
        summary = summaries.get(current)
        night = hrv.get(current)
        values: dict[str, float | None] = {
            name: (extract(summary) if summary else None) for name, extract in _METRICS.items()
        }
        values["hrv_last_night_avg_ms"] = night.last_night_avg if night else None
        days.append(
            _Day(
                day=current,
                values=values,
                stress_qualifier=_upper(summary.stress.qualifier)
                if summary and summary.stress
                else None,
                hrv_status=night.status if night else None,
                has_summary=summary is not None,
                has_hrv=night is not None,
            )
        )
        current += timedelta(days=1)
    return days


def _upper(value: str | None) -> str | None:
    """v2 summaries use lower-case qualifiers ("calm"); the other tools use "CALM"."""
    return value.upper() if value else None


def _averages(days: list[_Day]) -> dict[str, float | None]:
    result: dict[str, float | None] = {}
    for name in _METRIC_NAMES:
        values = [d.values[name] for d in days if d.values[name] is not None]
        result[name] = round_1(fmean(values)) if values else None
    return result


def _row(days: list[_Day], *, daily: bool) -> TrendRow:
    single = days[0] if daily else None
    return TrendRow(
        period_start=days[0].day,
        period_end=days[-1].day,
        days_with_data=sum(d.has_summary for d in days),
        hrv_nights=sum(d.has_hrv for d in days),
        stress_qualifier=single.stress_qualifier if single else None,
        hrv_status=single.hrv_status if single else None,
        **_averages(days),
    )


def build_health_trends(
    start_date: date,
    end_date: date,
    raw_summaries: Iterable[dict[str, Any]],
    raw_hrv: Iterable[dict[str, Any]],
) -> HealthTrends:
    days = _days(start_date, end_date, raw_summaries, raw_hrv)
    daily = len(days) <= DAILY_GRANULARITY_MAX_DAYS

    if daily:
        rows = [_row([d], daily=True) for d in days]
    else:
        rows = []
        week: list[_Day] = []
        for d in days:
            if week and d.day.weekday() == 0:  # a new week starts on Monday
                rows.append(_row(week, daily=False))
                week = []
            week.append(d)
        if week:
            rows.append(_row(week, daily=False))

    summary = TrendSummary(
        days_with_data=sum(d.has_summary for d in days),
        hrv_nights=sum(d.has_hrv for d in days),
        **_averages(days),
    )
    return HealthTrends(
        start_date=start_date,
        end_date=end_date,
        granularity="day" if daily else "week",
        summary=summary,
        rows=rows,
    )
