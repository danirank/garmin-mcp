"""Sleep models.

`GarminDailySleep` validates the subset of Garmin's DailySleepDTO that this
server exposes (GET /sleep-service/sleep/dailySleep). Unknown fields are ignored
and every field is optional, because Garmin omits values it has not measured.

`SleepSummary` is the compact tool output. Units are part of the field names,
and None (JSON null) always means "no value from Garmin", never zero.
"""

from __future__ import annotations

from datetime import UTC, date, datetime
from typing import Annotated, Any

from pydantic import BaseModel, BeforeValidator, ConfigDict, Field


def _parse_timestamp(value: Any, *, utc: bool) -> datetime | None:
    """Parse a Garmin timestamp.

    The OpenAPI spec declares these fields as date-time strings while describing
    them as milliseconds, so both epoch milliseconds and ISO 8601 are accepted.
    GMT values become timezone-aware UTC datetimes. Local values become naive
    datetimes holding the wall-clock time where the data was recorded.
    """
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ValueError("timestamp must not be a boolean")
    if isinstance(value, str) and value.strip().lstrip("-").isdigit():
        value = int(value.strip())
    if isinstance(value, int | float):
        parsed = datetime.fromtimestamp(value / 1000, UTC)
        return parsed if utc else parsed.replace(tzinfo=None)
    if isinstance(value, str):
        text = value.strip()
        if text.endswith("Z"):
            text = text[:-1] + "+00:00"
        parsed = datetime.fromisoformat(text)
        if utc:
            return parsed.replace(tzinfo=UTC) if parsed.tzinfo is None else parsed.astimezone(UTC)
        return parsed
    raise ValueError("unsupported timestamp format")


UtcTimestamp = Annotated[
    datetime | None, BeforeValidator(lambda value: _parse_timestamp(value, utc=True))
]
LocalTimestamp = Annotated[
    datetime | None, BeforeValidator(lambda value: _parse_timestamp(value, utc=False))
]


class _GarminModel(BaseModel):
    model_config = ConfigDict(extra="ignore", populate_by_name=True, frozen=True)


class GarminSleepScoreItem(_GarminModel):
    value: int | None = None
    qualifier_key: str | None = Field(default=None, alias="qualifierKey")


class GarminNap(_GarminModel):
    nap_time_sec: int | None = Field(default=None, alias="napTimeSec")
    nap_start_timestamp_gmt: UtcTimestamp = Field(default=None, alias="napStartTimestampGMT")
    nap_end_timestamp_gmt: UtcTimestamp = Field(default=None, alias="napEndTimestampGMT")


class GarminDailySleep(_GarminModel):
    calendar_date: date | None = Field(default=None, alias="calendarDate")
    sleep_time_seconds: int | None = Field(default=None, alias="sleepTimeSeconds")
    nap_time_seconds: int | None = Field(default=None, alias="napTimeSeconds")
    sleep_window_confirmed: bool | None = Field(default=None, alias="sleepWindowConfirmed")
    sleep_window_confirmation_type: str | None = Field(
        default=None, alias="sleepWindowConfirmationType"
    )
    sleep_start_timestamp_gmt: UtcTimestamp = Field(default=None, alias="sleepStartTimestampGMT")
    sleep_end_timestamp_gmt: UtcTimestamp = Field(default=None, alias="sleepEndTimestampGMT")
    sleep_start_timestamp_local: LocalTimestamp = Field(
        default=None, alias="sleepStartTimestampLocal"
    )
    sleep_end_timestamp_local: LocalTimestamp = Field(default=None, alias="sleepEndTimestampLocal")
    sleep_quality_type_pk: str | None = Field(default=None, alias="sleepQualityTypePK")
    sleep_result_type_pk: str | None = Field(default=None, alias="sleepResultTypePK")
    deep_sleep_seconds: int | None = Field(default=None, alias="deepSleepSeconds")
    light_sleep_seconds: int | None = Field(default=None, alias="lightSleepSeconds")
    rem_sleep_seconds: int | None = Field(default=None, alias="remSleepSeconds")
    awake_sleep_seconds: int | None = Field(default=None, alias="awakeSleepSeconds")
    unmeasurable_sleep_seconds: int | None = Field(default=None, alias="unmeasurableSleepSeconds")
    device_rem_capable: bool | None = Field(default=None, alias="deviceRemCapable")
    awake_count: int | None = Field(default=None, alias="awakeCount")
    avg_heart_rate: float | None = Field(default=None, alias="avgHeartRate")
    average_respiration_value: float | None = Field(default=None, alias="averageRespirationValue")
    lowest_respiration_value: float | None = Field(default=None, alias="lowestRespirationValue")
    highest_respiration_value: float | None = Field(default=None, alias="highestRespirationValue")
    average_spo2_value: float | None = Field(default=None, alias="averageSpO2Value")
    lowest_spo2_value: int | None = Field(default=None, alias="lowestSpO2Value")
    highest_spo2_value: int | None = Field(default=None, alias="highestSpO2Value")
    avg_sleep_stress: float | None = Field(default=None, alias="avgSleepStress")
    breathing_disruption_severity: str | None = Field(
        default=None, alias="breathingDisruptionSeverity"
    )
    sleep_score_feedback: str | None = Field(default=None, alias="sleepScoreFeedback")
    sleep_score_insight: str | None = Field(default=None, alias="sleepScoreInsight")
    sleep_scores: dict[str, GarminSleepScoreItem] | None = Field(default=None, alias="sleepScores")
    daily_nap_dtos: list[GarminNap] | None = Field(default=None, alias="dailyNapDTOS")


# ---------------------------------------------------------------------------
# Tool output
# ---------------------------------------------------------------------------


class _OutputModel(BaseModel):
    model_config = ConfigDict(frozen=True)


class SleepScore(_OutputModel):
    value: int | None = Field(description="Score from 0 to 100.")
    qualifier: str | None = Field(description="Garmin label, e.g. EXCELLENT, GOOD, FAIR, POOR.")


class SleepStageDurations(_OutputModel):
    total_sleep_seconds: int | None
    deep_seconds: int | None
    light_seconds: int | None
    rem_seconds: int | None
    awake_seconds: int | None
    unmeasurable_seconds: int | None
    naps_seconds: int | None


class Nap(_OutputModel):
    start_utc: datetime | None
    end_utc: datetime | None
    duration_seconds: int | None


class SleepSummary(_OutputModel):
    calendar_date: date
    has_data: bool
    sleep_window_confirmed: bool | None = None
    sleep_window_confirmation_type: str | None = None
    sleep_start_utc: datetime | None = None
    sleep_end_utc: datetime | None = None
    sleep_start_local: datetime | None = None
    sleep_end_local: datetime | None = None
    durations: SleepStageDurations | None = None
    device_rem_capable: bool | None = None
    awake_count: int | None = None
    sleep_quality: str | None = None
    sleep_result: str | None = None
    sleep_scores: dict[str, SleepScore] | None = None
    sleep_score_feedback: str | None = None
    sleep_score_insight: str | None = None
    avg_heart_rate_bpm: float | None = None
    avg_respiration_brpm: float | None = None
    lowest_respiration_brpm: float | None = None
    highest_respiration_brpm: float | None = None
    avg_spo2_percent: float | None = None
    lowest_spo2_percent: int | None = None
    highest_spo2_percent: int | None = None
    avg_sleep_stress: float | None = Field(default=None, description="Garmin stress level 0-100.")
    breathing_disruption_severity: str | None = None
    naps: list[Nap] | None = None

    @classmethod
    def from_garmin(cls, requested_date: date, raw: dict[str, Any] | None) -> SleepSummary:
        """Build the tool output from a raw DailySleepDTO (or None when Garmin has no data)."""
        if raw is None:
            return cls(calendar_date=requested_date, has_data=False)

        sleep = GarminDailySleep.model_validate(raw)
        has_data = any(
            value is not None
            for value in (
                sleep.sleep_time_seconds,
                sleep.sleep_start_timestamp_gmt,
                sleep.sleep_end_timestamp_gmt,
                sleep.nap_time_seconds,
            )
        )
        if not has_data:
            return cls(calendar_date=sleep.calendar_date or requested_date, has_data=False)

        scores = None
        if sleep.sleep_scores is not None:
            scores = {
                name: SleepScore(value=item.value, qualifier=item.qualifier_key)
                for name, item in sleep.sleep_scores.items()
            }
        naps = None
        if sleep.daily_nap_dtos is not None:
            naps = [
                Nap(
                    start_utc=nap.nap_start_timestamp_gmt,
                    end_utc=nap.nap_end_timestamp_gmt,
                    duration_seconds=nap.nap_time_sec,
                )
                for nap in sleep.daily_nap_dtos
            ]

        return cls(
            calendar_date=sleep.calendar_date or requested_date,
            has_data=True,
            sleep_window_confirmed=sleep.sleep_window_confirmed,
            sleep_window_confirmation_type=sleep.sleep_window_confirmation_type,
            sleep_start_utc=sleep.sleep_start_timestamp_gmt,
            sleep_end_utc=sleep.sleep_end_timestamp_gmt,
            sleep_start_local=sleep.sleep_start_timestamp_local,
            sleep_end_local=sleep.sleep_end_timestamp_local,
            durations=SleepStageDurations(
                total_sleep_seconds=sleep.sleep_time_seconds,
                deep_seconds=sleep.deep_sleep_seconds,
                light_seconds=sleep.light_sleep_seconds,
                rem_seconds=sleep.rem_sleep_seconds,
                awake_seconds=sleep.awake_sleep_seconds,
                unmeasurable_seconds=sleep.unmeasurable_sleep_seconds,
                naps_seconds=sleep.nap_time_seconds,
            ),
            device_rem_capable=sleep.device_rem_capable,
            awake_count=sleep.awake_count,
            sleep_quality=sleep.sleep_quality_type_pk,
            sleep_result=sleep.sleep_result_type_pk,
            sleep_scores=scores,
            sleep_score_feedback=sleep.sleep_score_feedback,
            sleep_score_insight=sleep.sleep_score_insight,
            avg_heart_rate_bpm=sleep.avg_heart_rate,
            avg_respiration_brpm=sleep.average_respiration_value,
            lowest_respiration_brpm=sleep.lowest_respiration_value,
            highest_respiration_brpm=sleep.highest_respiration_value,
            avg_spo2_percent=sleep.average_spo2_value,
            lowest_spo2_percent=sleep.lowest_spo2_value,
            highest_spo2_percent=sleep.highest_spo2_value,
            avg_sleep_stress=sleep.avg_sleep_stress,
            breathing_disruption_severity=sleep.breathing_disruption_severity,
            naps=naps,
        )
