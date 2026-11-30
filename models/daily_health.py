"""Daily health models.

`GarminDailySummary` validates the subset of Garmin's daily user summary that this
server exposes (GET /usersummary-service/usersummary/daily). Unknown fields are
ignored and every field is optional, because Garmin omits values it has not measured.
Identifying fields (user profile id, display name, uuid) are deliberately not modelled.

`DailyHealthSummary` is the compact tool output. Units are part of the field names,
and None (JSON null) always means "no value from Garmin", never zero.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Annotated, Any

from pydantic import BeforeValidator, Field

from models.common import GarminModel, LocalTimestamp, OutputModel, UtcTimestamp


def _non_negative_or_none(value: Any) -> Any:
    """Garmin uses negative stress levels (-1, -2) for "not enough data" and "activity"."""
    if isinstance(value, int | float) and not isinstance(value, bool) and value < 0:
        return None
    return value


StressLevel = Annotated[int | None, BeforeValidator(_non_negative_or_none)]


def _round_1(value: float | None) -> float | None:
    """Garmin reports floors with five decimals; one is plenty."""
    return None if value is None else round(value, 1)


class GarminDailySummary(GarminModel):
    calendar_date: date | None = Field(default=None, alias="calendarDate")
    includes_wellness_data: bool | None = Field(default=None, alias="includesWellnessData")
    wellness_start_time_gmt: UtcTimestamp = Field(default=None, alias="wellnessStartTimeGmt")
    wellness_end_time_gmt: UtcTimestamp = Field(default=None, alias="wellnessEndTimeGmt")
    wellness_start_time_local: LocalTimestamp = Field(default=None, alias="wellnessStartTimeLocal")
    wellness_end_time_local: LocalTimestamp = Field(default=None, alias="wellnessEndTimeLocal")

    total_steps: int | None = Field(default=None, alias="totalSteps")
    daily_step_goal: int | None = Field(default=None, alias="dailyStepGoal")
    total_distance_meters: float | None = Field(default=None, alias="totalDistanceMeters")
    floors_ascended: float | None = Field(default=None, alias="floorsAscended")
    floors_descended: float | None = Field(default=None, alias="floorsDescended")
    user_floors_ascended_goal: int | None = Field(default=None, alias="userFloorsAscendedGoal")

    total_kilocalories: float | None = Field(default=None, alias="totalKilocalories")
    active_kilocalories: float | None = Field(default=None, alias="activeKilocalories")
    bmr_kilocalories: float | None = Field(default=None, alias="bmrKilocalories")

    active_seconds: int | None = Field(default=None, alias="activeSeconds")
    highly_active_seconds: int | None = Field(default=None, alias="highlyActiveSeconds")
    sedentary_seconds: int | None = Field(default=None, alias="sedentarySeconds")
    sleeping_seconds: int | None = Field(default=None, alias="sleepingSeconds")
    moderate_intensity_minutes: int | None = Field(default=None, alias="moderateIntensityMinutes")
    vigorous_intensity_minutes: int | None = Field(default=None, alias="vigorousIntensityMinutes")
    intensity_minutes_goal: int | None = Field(default=None, alias="intensityMinutesGoal")

    resting_heart_rate: int | None = Field(default=None, alias="restingHeartRate")
    min_heart_rate: int | None = Field(default=None, alias="minHeartRate")
    max_heart_rate: int | None = Field(default=None, alias="maxHeartRate")
    last_seven_days_avg_resting_heart_rate: int | None = Field(
        default=None, alias="lastSevenDaysAvgRestingHeartRate"
    )

    average_stress_level: StressLevel = Field(default=None, alias="averageStressLevel")
    max_stress_level: StressLevel = Field(default=None, alias="maxStressLevel")
    stress_qualifier: str | None = Field(default=None, alias="stressQualifier")
    rest_stress_duration: int | None = Field(default=None, alias="restStressDuration")
    low_stress_duration: int | None = Field(default=None, alias="lowStressDuration")
    medium_stress_duration: int | None = Field(default=None, alias="mediumStressDuration")
    high_stress_duration: int | None = Field(default=None, alias="highStressDuration")
    activity_stress_duration: int | None = Field(default=None, alias="activityStressDuration")
    uncategorized_stress_duration: int | None = Field(
        default=None, alias="uncategorizedStressDuration"
    )

    body_battery_highest_value: int | None = Field(default=None, alias="bodyBatteryHighestValue")
    body_battery_lowest_value: int | None = Field(default=None, alias="bodyBatteryLowestValue")
    body_battery_most_recent_value: int | None = Field(
        default=None, alias="bodyBatteryMostRecentValue"
    )
    body_battery_at_wake_time: int | None = Field(default=None, alias="bodyBatteryAtWakeTime")
    body_battery_charged_value: int | None = Field(default=None, alias="bodyBatteryChargedValue")
    body_battery_drained_value: int | None = Field(default=None, alias="bodyBatteryDrainedValue")

    avg_waking_respiration_value: float | None = Field(
        default=None, alias="avgWakingRespirationValue"
    )
    lowest_respiration_value: float | None = Field(default=None, alias="lowestRespirationValue")
    highest_respiration_value: float | None = Field(default=None, alias="highestRespirationValue")

    average_spo2: float | None = Field(default=None, alias="averageSpo2")
    lowest_spo2: int | None = Field(default=None, alias="lowestSpo2")
    latest_spo2: int | None = Field(default=None, alias="latestSpo2")


# ---------------------------------------------------------------------------
# Tool output
# ---------------------------------------------------------------------------


class Movement(OutputModel):
    steps: int | None
    step_goal: int | None
    distance_meters: float | None
    floors_ascended: float | None
    floors_descended: float | None
    floors_ascended_goal: int | None


class Calories(OutputModel):
    total_kcal: float | None
    active_kcal: float | None
    bmr_kcal: float | None = Field(description="Resting (basal metabolic) calories.")


class ActivityTime(OutputModel):
    active_seconds: int | None
    highly_active_seconds: int | None
    sedentary_seconds: int | None
    sleeping_seconds: int | None
    moderate_intensity_minutes: int | None
    vigorous_intensity_minutes: int | None
    intensity_minutes_goal: int | None = Field(
        description="Weekly goal; Garmin counts vigorous minutes double towards it."
    )


class HeartRate(OutputModel):
    resting_bpm: int | None
    min_bpm: int | None
    max_bpm: int | None
    resting_7_day_avg_bpm: int | None


class Stress(OutputModel):
    average_level: int | None = Field(description="Garmin stress level 0-100.")
    max_level: int | None
    qualifier: str | None = Field(description="Garmin label, e.g. CALM, BALANCED, STRESSFUL.")
    rest_seconds: int | None
    low_seconds: int | None
    medium_seconds: int | None
    high_seconds: int | None
    activity_seconds: int | None
    uncategorized_seconds: int | None


class BodyBattery(OutputModel):
    highest: int | None = Field(description="Body Battery level 0-100.")
    lowest: int | None
    most_recent: int | None
    at_wake: int | None
    charged: int | None = Field(description="Total points charged during the day.")
    drained: int | None = Field(description="Total points drained during the day.")


class Respiration(OutputModel):
    avg_waking_brpm: float | None
    lowest_brpm: float | None
    highest_brpm: float | None


class SpO2(OutputModel):
    average_percent: float | None
    lowest_percent: int | None
    latest_percent: int | None


class DailyHealthSummary(OutputModel):
    calendar_date: date
    has_data: bool
    day_start_utc: datetime | None = None
    day_end_utc: datetime | None = None
    day_start_local: datetime | None = None
    day_end_local: datetime | None = None
    movement: Movement | None = None
    calories: Calories | None = None
    activity_time: ActivityTime | None = None
    heart_rate: HeartRate | None = None
    stress: Stress | None = None
    body_battery: BodyBattery | None = None
    respiration: Respiration | None = None
    spo2: SpO2 | None = None

    @classmethod
    def from_garmin(cls, requested_date: date, raw: dict[str, Any] | None) -> DailyHealthSummary:
        """Build the tool output from a raw daily summary (or None when Garmin has no data)."""
        if raw is None:
            return cls(calendar_date=requested_date, has_data=False)

        s = GarminDailySummary.model_validate(raw)
        calendar_date = s.calendar_date or requested_date
        has_data = s.includes_wellness_data is True or any(
            value is not None
            for value in (s.total_steps, s.resting_heart_rate, s.total_kilocalories)
        )
        if not has_data:
            return cls(calendar_date=calendar_date, has_data=False)

        return cls(
            calendar_date=calendar_date,
            has_data=True,
            day_start_utc=s.wellness_start_time_gmt,
            day_end_utc=s.wellness_end_time_gmt,
            day_start_local=s.wellness_start_time_local,
            day_end_local=s.wellness_end_time_local,
            movement=Movement(
                steps=s.total_steps,
                step_goal=s.daily_step_goal,
                distance_meters=s.total_distance_meters,
                floors_ascended=_round_1(s.floors_ascended),
                floors_descended=_round_1(s.floors_descended),
                floors_ascended_goal=s.user_floors_ascended_goal,
            ),
            calories=Calories(
                total_kcal=s.total_kilocalories,
                active_kcal=s.active_kilocalories,
                bmr_kcal=s.bmr_kilocalories,
            ),
            activity_time=ActivityTime(
                active_seconds=s.active_seconds,
                highly_active_seconds=s.highly_active_seconds,
                sedentary_seconds=s.sedentary_seconds,
                sleeping_seconds=s.sleeping_seconds,
                moderate_intensity_minutes=s.moderate_intensity_minutes,
                vigorous_intensity_minutes=s.vigorous_intensity_minutes,
                intensity_minutes_goal=s.intensity_minutes_goal,
            ),
            heart_rate=HeartRate(
                resting_bpm=s.resting_heart_rate,
                min_bpm=s.min_heart_rate,
                max_bpm=s.max_heart_rate,
                resting_7_day_avg_bpm=s.last_seven_days_avg_resting_heart_rate,
            ),
            stress=Stress(
                average_level=s.average_stress_level,
                max_level=s.max_stress_level,
                qualifier=s.stress_qualifier,
                rest_seconds=s.rest_stress_duration,
                low_seconds=s.low_stress_duration,
                medium_seconds=s.medium_stress_duration,
                high_seconds=s.high_stress_duration,
                activity_seconds=s.activity_stress_duration,
                uncategorized_seconds=s.uncategorized_stress_duration,
            ),
            body_battery=BodyBattery(
                highest=s.body_battery_highest_value,
                lowest=s.body_battery_lowest_value,
                most_recent=s.body_battery_most_recent_value,
                at_wake=s.body_battery_at_wake_time,
                charged=s.body_battery_charged_value,
                drained=s.body_battery_drained_value,
            ),
            respiration=Respiration(
                avg_waking_brpm=s.avg_waking_respiration_value,
                lowest_brpm=s.lowest_respiration_value,
                highest_brpm=s.highest_respiration_value,
            ),
            spo2=SpO2(
                average_percent=s.average_spo2,
                lowest_percent=s.lowest_spo2,
                latest_percent=s.latest_spo2,
            ),
        )
