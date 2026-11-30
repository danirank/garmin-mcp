"""Activity list models.

`GarminActivity` validates the subset of an activity from
GET /activitylist-service/activities/search/activities that this server exposes.
GPS coordinates, location names, owner identity and profile images are
deliberately not modelled, so they can never reach the tool output.

`ActivitySummary` / `ActivityList` are the compact tool output. Units are part of
the field names, and None (JSON null) always means "no value from Garmin", never zero.
"""

from __future__ import annotations

from datetime import date, datetime

from pydantic import Field

from models.common import GarminModel, LocalTimestamp, OutputModel, UtcTimestamp

# ---------------------------------------------------------------------------
# Garmin response
# ---------------------------------------------------------------------------


class GarminActivityType(GarminModel):
    type_key: str | None = Field(default=None, alias="typeKey")


class GarminActivity(GarminModel):
    activity_id: int = Field(alias="activityId")
    activity_name: str | None = Field(default=None, alias="activityName")
    activity_type: GarminActivityType | None = Field(default=None, alias="activityType")
    start_time_gmt: UtcTimestamp = Field(default=None, alias="startTimeGMT")
    start_time_local: LocalTimestamp = Field(default=None, alias="startTimeLocal")
    duration: float | None = None
    moving_duration: float | None = Field(default=None, alias="movingDuration")
    elapsed_duration: float | None = Field(default=None, alias="elapsedDuration")
    distance: float | None = None
    calories: float | None = None
    average_hr: float | None = Field(default=None, alias="averageHR")
    max_hr: float | None = Field(default=None, alias="maxHR")
    average_speed: float | None = Field(default=None, alias="averageSpeed")
    max_speed: float | None = Field(default=None, alias="maxSpeed")
    elevation_gain: float | None = Field(default=None, alias="elevationGain")
    elevation_loss: float | None = Field(default=None, alias="elevationLoss")
    avg_power: float | None = Field(default=None, alias="avgPower")
    norm_power: float | None = Field(default=None, alias="normPower")
    average_running_cadence: float | None = Field(
        default=None, alias="averageRunningCadenceInStepsPerMinute"
    )
    steps: int | None = None
    aerobic_training_effect: float | None = Field(default=None, alias="aerobicTrainingEffect")
    anaerobic_training_effect: float | None = Field(default=None, alias="anaerobicTrainingEffect")
    training_effect_label: str | None = Field(default=None, alias="trainingEffectLabel")
    activity_training_load: float | None = Field(default=None, alias="activityTrainingLoad")
    difference_body_battery: int | None = Field(default=None, alias="differenceBodyBattery")
    moderate_intensity_minutes: int | None = Field(default=None, alias="moderateIntensityMinutes")
    vigorous_intensity_minutes: int | None = Field(default=None, alias="vigorousIntensityMinutes")
    hr_time_in_zone_1: float | None = Field(default=None, alias="hrTimeInZone_1")
    hr_time_in_zone_2: float | None = Field(default=None, alias="hrTimeInZone_2")
    hr_time_in_zone_3: float | None = Field(default=None, alias="hrTimeInZone_3")
    hr_time_in_zone_4: float | None = Field(default=None, alias="hrTimeInZone_4")
    hr_time_in_zone_5: float | None = Field(default=None, alias="hrTimeInZone_5")
    is_manual_activity: bool | None = Field(default=None, alias="manualActivity")
    is_pr: bool | None = Field(default=None, alias="pr")


# ---------------------------------------------------------------------------
# Tool output
# ---------------------------------------------------------------------------


def _seconds(value: float | None) -> int | None:
    return None if value is None else round(value)


def _one_decimal(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


def _two_decimals(value: float | None) -> float | None:
    return None if value is None else round(value, 2)


class HeartRateZones(OutputModel):
    zone_1_seconds: int | None
    zone_2_seconds: int | None
    zone_3_seconds: int | None
    zone_4_seconds: int | None
    zone_5_seconds: int | None


class ActivitySummary(OutputModel):
    activity_id: int = Field(description="Use with get_activity_details.")
    name: str | None
    type: str | None = Field(description="Garmin activity type key, e.g. running, cycling.")
    start_utc: datetime | None
    start_local: datetime | None
    duration_seconds: int | None
    moving_duration_seconds: int | None
    elapsed_duration_seconds: int | None
    distance_meters: float | None
    calories_kcal: float | None
    avg_heart_rate_bpm: float | None
    max_heart_rate_bpm: float | None
    avg_speed_mps: float | None
    max_speed_mps: float | None
    elevation_gain_meters: float | None
    elevation_loss_meters: float | None
    avg_power_watts: float | None
    normalized_power_watts: float | None
    avg_running_cadence_spm: float | None
    steps: int | None
    aerobic_training_effect: float | None = Field(description="Garmin scale 0.0-5.0.")
    anaerobic_training_effect: float | None = Field(description="Garmin scale 0.0-5.0.")
    training_effect_label: str | None
    training_load: float | None
    body_battery_impact: int | None = Field(description="Body Battery points gained or lost.")
    moderate_intensity_minutes: int | None
    vigorous_intensity_minutes: int | None
    heart_rate_zones: HeartRateZones | None
    is_manual: bool | None
    is_personal_record: bool | None

    @classmethod
    def from_garmin(cls, activity: GarminActivity) -> ActivitySummary:
        a = activity
        zones = (
            a.hr_time_in_zone_1,
            a.hr_time_in_zone_2,
            a.hr_time_in_zone_3,
            a.hr_time_in_zone_4,
            a.hr_time_in_zone_5,
        )
        heart_rate_zones = None
        if any(zone is not None for zone in zones):
            heart_rate_zones = HeartRateZones(
                zone_1_seconds=_seconds(zones[0]),
                zone_2_seconds=_seconds(zones[1]),
                zone_3_seconds=_seconds(zones[2]),
                zone_4_seconds=_seconds(zones[3]),
                zone_5_seconds=_seconds(zones[4]),
            )
        return cls(
            activity_id=a.activity_id,
            name=a.activity_name,
            type=a.activity_type.type_key if a.activity_type else None,
            start_utc=a.start_time_gmt,
            start_local=a.start_time_local,
            duration_seconds=_seconds(a.duration),
            moving_duration_seconds=_seconds(a.moving_duration),
            elapsed_duration_seconds=_seconds(a.elapsed_duration),
            distance_meters=_one_decimal(a.distance),
            calories_kcal=_one_decimal(a.calories),
            avg_heart_rate_bpm=_one_decimal(a.average_hr),
            max_heart_rate_bpm=_one_decimal(a.max_hr),
            avg_speed_mps=_two_decimals(a.average_speed),
            max_speed_mps=_two_decimals(a.max_speed),
            elevation_gain_meters=_one_decimal(a.elevation_gain),
            elevation_loss_meters=_one_decimal(a.elevation_loss),
            avg_power_watts=_one_decimal(a.avg_power),
            normalized_power_watts=_one_decimal(a.norm_power),
            avg_running_cadence_spm=_one_decimal(a.average_running_cadence),
            steps=a.steps,
            aerobic_training_effect=_one_decimal(a.aerobic_training_effect),
            anaerobic_training_effect=_one_decimal(a.anaerobic_training_effect),
            training_effect_label=a.training_effect_label,
            training_load=_one_decimal(a.activity_training_load),
            body_battery_impact=a.difference_body_battery,
            moderate_intensity_minutes=a.moderate_intensity_minutes,
            vigorous_intensity_minutes=a.vigorous_intensity_minutes,
            heart_rate_zones=heart_rate_zones,
            is_manual=a.is_manual_activity,
            is_personal_record=a.is_pr,
        )


class ActivityList(OutputModel):
    start_date: date
    end_date: date
    count: int
    truncated: bool = Field(
        description="True when more activities exist in the range than were returned."
    )
    activities: list[ActivitySummary] = Field(description="Newest first.")
