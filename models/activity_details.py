"""Activity detail models.

`GarminActivityDetails` validates the subset of GET /activity-service/activity/{id}
that this server exposes. GPS coordinates, location names, owner identity, the
activity UUID and the per-second time series (/details) are deliberately not
modelled, so they can never reach the tool output.

`ActivityDetails` is the compact tool output. Units are part of the field names,
and None (JSON null) always means "no value from Garmin", never zero.
"""

from __future__ import annotations

from datetime import datetime

from pydantic import Field

from models.common import (
    GarminModel,
    LocalTimestamp,
    OutputModel,
    UtcTimestamp,
    round_1,
    round_2,
    round_seconds,
)

# Garmin stores "How did you feel?" as 0, 25, 50, 75 or 100.
FEEL_LABELS = {0: "very_weak", 25: "weak", 50: "normal", 75: "strong", 100: "very_strong"}

# ---------------------------------------------------------------------------
# Garmin response
# ---------------------------------------------------------------------------


class GarminTypeDTO(GarminModel):
    type_key: str | None = Field(default=None, alias="typeKey")


class GarminTimeZoneUnit(GarminModel):
    time_zone: str | None = Field(default=None, alias="timeZone")


class GarminActivityMetadata(GarminModel):
    lap_count: int | None = Field(default=None, alias="lapCount")
    child_ids: list[int] | None = Field(default=None, alias="childIds")
    manual_activity: bool | None = Field(default=None, alias="manualActivity")
    personal_record: bool | None = Field(default=None, alias="personalRecord")
    manufacturer: str | None = None


class GarminActivitySummaryDTO(GarminModel):
    start_time_gmt: UtcTimestamp = Field(default=None, alias="startTimeGMT")
    start_time_local: LocalTimestamp = Field(default=None, alias="startTimeLocal")
    duration: float | None = None
    moving_duration: float | None = Field(default=None, alias="movingDuration")
    elapsed_duration: float | None = Field(default=None, alias="elapsedDuration")
    distance: float | None = None
    calories: float | None = None
    steps: int | None = None

    average_hr: float | None = Field(default=None, alias="averageHR")
    max_hr: float | None = Field(default=None, alias="maxHR")
    min_hr: float | None = Field(default=None, alias="minHR")

    average_speed: float | None = Field(default=None, alias="averageSpeed")
    average_moving_speed: float | None = Field(default=None, alias="averageMovingSpeed")
    max_speed: float | None = Field(default=None, alias="maxSpeed")
    avg_grade_adjusted_speed: float | None = Field(default=None, alias="avgGradeAdjustedSpeed")

    elevation_gain: float | None = Field(default=None, alias="elevationGain")
    elevation_loss: float | None = Field(default=None, alias="elevationLoss")
    min_elevation: float | None = Field(default=None, alias="minElevation")
    max_elevation: float | None = Field(default=None, alias="maxElevation")

    average_power: float | None = Field(default=None, alias="averagePower")
    max_power: float | None = Field(default=None, alias="maxPower")
    min_power: float | None = Field(default=None, alias="minPower")
    normalized_power: float | None = Field(default=None, alias="normalizedPower")

    average_run_cadence: float | None = Field(default=None, alias="averageRunCadence")
    max_run_cadence: float | None = Field(default=None, alias="maxRunCadence")
    stride_length: float | None = Field(default=None, alias="strideLength")
    ground_contact_time: float | None = Field(default=None, alias="groundContactTime")
    vertical_oscillation: float | None = Field(default=None, alias="verticalOscillation")
    vertical_ratio: float | None = Field(default=None, alias="verticalRatio")

    average_temperature: float | None = Field(default=None, alias="averageTemperature")
    min_temperature: float | None = Field(default=None, alias="minTemperature")
    max_temperature: float | None = Field(default=None, alias="maxTemperature")

    training_effect: float | None = Field(default=None, alias="trainingEffect")
    anaerobic_training_effect: float | None = Field(default=None, alias="anaerobicTrainingEffect")
    training_effect_label: str | None = Field(default=None, alias="trainingEffectLabel")
    aerobic_training_effect_message: str | None = Field(
        default=None, alias="aerobicTrainingEffectMessage"
    )
    anaerobic_training_effect_message: str | None = Field(
        default=None, alias="anaerobicTrainingEffectMessage"
    )
    difference_body_battery: int | None = Field(default=None, alias="differenceBodyBattery")
    moderate_intensity_minutes: int | None = Field(default=None, alias="moderateIntensityMinutes")
    vigorous_intensity_minutes: int | None = Field(default=None, alias="vigorousIntensityMinutes")

    direct_workout_rpe: int | None = Field(default=None, alias="directWorkoutRpe")
    direct_workout_feel: int | None = Field(default=None, alias="directWorkoutFeel")


class GarminSplitSummary(GarminModel):
    split_type: str | None = Field(default=None, alias="splitType")
    no_of_splits: int | None = Field(default=None, alias="noOfSplits")
    duration: float | None = None
    distance: float | None = None
    average_speed: float | None = Field(default=None, alias="averageSpeed")
    average_hr: float | None = Field(default=None, alias="averageHR")


class GarminActivityDetails(GarminModel):
    activity_id: int = Field(alias="activityId")
    activity_name: str | None = Field(default=None, alias="activityName")
    activity_type: GarminTypeDTO | None = Field(default=None, alias="activityTypeDTO")
    is_multi_sport_parent: bool | None = Field(default=None, alias="isMultiSportParent")
    time_zone_unit: GarminTimeZoneUnit | None = Field(default=None, alias="timeZoneUnitDTO")
    metadata: GarminActivityMetadata | None = Field(default=None, alias="metadataDTO")
    summary: GarminActivitySummaryDTO | None = Field(default=None, alias="summaryDTO")
    split_summaries: list[GarminSplitSummary] | None = Field(default=None, alias="splitSummaries")


# ---------------------------------------------------------------------------
# Tool output
# ---------------------------------------------------------------------------


class HeartRateStats(OutputModel):
    avg_bpm: float | None
    max_bpm: float | None
    min_bpm: float | None


class SpeedStats(OutputModel):
    avg_mps: float | None
    avg_moving_mps: float | None
    max_mps: float | None
    avg_grade_adjusted_mps: float | None


class ElevationStats(OutputModel):
    gain_meters: float | None
    loss_meters: float | None
    min_meters: float | None
    max_meters: float | None


class PowerStats(OutputModel):
    avg_watts: float | None
    max_watts: float | None
    min_watts: float | None
    normalized_watts: float | None


class RunningDynamics(OutputModel):
    avg_cadence_spm: float | None
    max_cadence_spm: float | None
    stride_length_cm: float | None
    ground_contact_time_ms: float | None
    vertical_oscillation_cm: float | None
    vertical_ratio_percent: float | None


class TemperatureStats(OutputModel):
    avg_celsius: float | None = Field(description="Device sensor temperature.")
    min_celsius: float | None
    max_celsius: float | None


class TrainingEffect(OutputModel):
    aerobic: float | None = Field(description="Garmin scale 0.0-5.0.")
    anaerobic: float | None = Field(description="Garmin scale 0.0-5.0.")
    label: str | None
    aerobic_message: str | None
    anaerobic_message: str | None


class PerceivedEffort(OutputModel):
    rpe: float | None = Field(description="Self-reported rate of perceived exertion, 1-10.")
    feel: str | None = Field(
        description="Self-reported feel: very_weak, weak, normal, strong or very_strong."
    )


class Segment(OutputModel):
    type: str | None = Field(description="Garmin split type, e.g. RWD_RUN, RWD_WALK.")
    count: int | None
    duration_seconds: int | None
    distance_meters: float | None
    avg_speed_mps: float | None
    avg_heart_rate_bpm: float | None


class ActivityDetails(OutputModel):
    activity_id: int
    name: str | None
    type: str | None
    is_multisport_parent: bool | None
    child_activity_ids: list[int] | None
    start_utc: datetime | None
    start_local: datetime | None
    time_zone: str | None
    lap_count: int | None
    duration_seconds: int | None
    moving_duration_seconds: int | None
    elapsed_duration_seconds: int | None
    distance_meters: float | None
    calories_kcal: float | None
    steps: int | None
    heart_rate: HeartRateStats | None
    speed: SpeedStats | None
    elevation: ElevationStats | None
    power: PowerStats | None
    running_dynamics: RunningDynamics | None
    temperature: TemperatureStats | None
    training_effect: TrainingEffect | None
    body_battery_impact: int | None
    moderate_intensity_minutes: int | None
    vigorous_intensity_minutes: int | None
    perceived_effort: PerceivedEffort | None
    segments: list[Segment] | None
    is_manual: bool | None
    is_personal_record: bool | None
    device_manufacturer: str | None

    @classmethod
    def from_garmin(cls, activity: GarminActivityDetails) -> ActivityDetails:
        s = activity.summary or GarminActivitySummaryDTO()
        meta = activity.metadata or GarminActivityMetadata()
        return cls(
            activity_id=activity.activity_id,
            name=activity.activity_name,
            type=activity.activity_type.type_key if activity.activity_type else None,
            is_multisport_parent=activity.is_multi_sport_parent,
            child_activity_ids=meta.child_ids or None,
            start_utc=s.start_time_gmt,
            start_local=s.start_time_local,
            time_zone=activity.time_zone_unit.time_zone if activity.time_zone_unit else None,
            lap_count=meta.lap_count,
            duration_seconds=round_seconds(s.duration),
            moving_duration_seconds=round_seconds(s.moving_duration),
            elapsed_duration_seconds=round_seconds(s.elapsed_duration),
            distance_meters=round_1(s.distance),
            calories_kcal=round_1(s.calories),
            steps=s.steps,
            heart_rate=_group(
                HeartRateStats,
                avg_bpm=round_1(s.average_hr),
                max_bpm=round_1(s.max_hr),
                min_bpm=round_1(s.min_hr),
            ),
            speed=_group(
                SpeedStats,
                avg_mps=round_2(s.average_speed),
                avg_moving_mps=round_2(s.average_moving_speed),
                max_mps=round_2(s.max_speed),
                avg_grade_adjusted_mps=round_2(s.avg_grade_adjusted_speed),
            ),
            elevation=_group(
                ElevationStats,
                gain_meters=round_1(s.elevation_gain),
                loss_meters=round_1(s.elevation_loss),
                min_meters=round_1(s.min_elevation),
                max_meters=round_1(s.max_elevation),
            ),
            power=_group(
                PowerStats,
                avg_watts=round_1(s.average_power),
                max_watts=round_1(s.max_power),
                min_watts=round_1(s.min_power),
                normalized_watts=round_1(s.normalized_power),
            ),
            running_dynamics=_group(
                RunningDynamics,
                avg_cadence_spm=round_1(s.average_run_cadence),
                max_cadence_spm=round_1(s.max_run_cadence),
                stride_length_cm=round_1(s.stride_length),
                ground_contact_time_ms=round_1(s.ground_contact_time),
                vertical_oscillation_cm=round_1(s.vertical_oscillation),
                vertical_ratio_percent=round_1(s.vertical_ratio),
            ),
            temperature=_group(
                TemperatureStats,
                avg_celsius=round_1(s.average_temperature),
                min_celsius=round_1(s.min_temperature),
                max_celsius=round_1(s.max_temperature),
            ),
            training_effect=_group(
                TrainingEffect,
                aerobic=round_1(s.training_effect),
                anaerobic=round_1(s.anaerobic_training_effect),
                label=s.training_effect_label,
                aerobic_message=s.aerobic_training_effect_message,
                anaerobic_message=s.anaerobic_training_effect_message,
            ),
            body_battery_impact=s.difference_body_battery,
            moderate_intensity_minutes=s.moderate_intensity_minutes,
            vigorous_intensity_minutes=s.vigorous_intensity_minutes,
            perceived_effort=_group(
                PerceivedEffort,
                rpe=None if s.direct_workout_rpe is None else s.direct_workout_rpe / 10,
                feel=FEEL_LABELS.get(s.direct_workout_feel)
                if s.direct_workout_feel is not None
                else None,
            ),
            segments=[
                Segment(
                    type=split.split_type,
                    count=split.no_of_splits,
                    duration_seconds=round_seconds(split.duration),
                    distance_meters=round_1(split.distance),
                    avg_speed_mps=round_2(split.average_speed),
                    avg_heart_rate_bpm=round_1(split.average_hr),
                )
                for split in activity.split_summaries
            ]
            if activity.split_summaries
            else None,
            is_manual=meta.manual_activity,
            is_personal_record=meta.personal_record,
            device_manufacturer=meta.manufacturer,
        )


def _group[M: OutputModel](model: type[M], **values: object) -> M | None:
    """Build a nested group, or None when Garmin sent none of its values."""
    if all(value is None for value in values.values()):
        return None
    return model(**values)
