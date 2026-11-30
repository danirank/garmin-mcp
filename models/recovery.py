"""Recovery models: overnight HRV and the Body Battery daily report.

`GarminHrv` validates the subset of GET /hrv-service/hrv/{date} that this server
exposes. The ~100 individual 5-minute HRV readings are deliberately left out to
keep the tool output compact; the nightly summary and baseline are returned.

`GarminBodyBatteryReport` validates one day of
GET /wellness-service/wellness/bodyBattery/reports/daily.

`RecoverySummary` is the compact tool output. Units are part of the field names,
and None (JSON null) always means "no value from Garmin", never zero.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from pydantic import Field

from models.common import GarminModel, OutputModel, UtcTimestamp, parse_timestamp

# ---------------------------------------------------------------------------
# Garmin responses
# ---------------------------------------------------------------------------


class GarminHrvBaseline(GarminModel):
    low_upper: int | None = Field(default=None, alias="lowUpper")
    balanced_low: int | None = Field(default=None, alias="balancedLow")
    balanced_upper: int | None = Field(default=None, alias="balancedUpper")


class GarminHrvSummary(GarminModel):
    weekly_avg: int | None = Field(default=None, alias="weeklyAvg")
    last_night_avg: int | None = Field(default=None, alias="lastNightAvg")
    last_night_5_min_high: int | None = Field(default=None, alias="lastNight5MinHigh")
    baseline: GarminHrvBaseline | None = None
    status: str | None = None
    feedback_phrase: str | None = Field(default=None, alias="feedbackPhrase")


class GarminHrv(GarminModel):
    hrv_summary: GarminHrvSummary | None = Field(default=None, alias="hrvSummary")
    start_timestamp_gmt: UtcTimestamp = Field(default=None, alias="startTimestampGMT")
    end_timestamp_gmt: UtcTimestamp = Field(default=None, alias="endTimestampGMT")


class GarminBodyBatteryEvent(GarminModel):
    event_type: str | None = Field(default=None, alias="eventType")
    event_start_time_gmt: UtcTimestamp = Field(default=None, alias="eventStartTimeGmt")
    timezone_offset: int | None = Field(default=None, alias="timezoneOffset")
    duration_in_milliseconds: int | None = Field(default=None, alias="durationInMilliseconds")
    body_battery_impact: int | None = Field(default=None, alias="bodyBatteryImpact")
    feedback_type: str | None = Field(default=None, alias="feedbackType")
    short_feedback: str | None = Field(default=None, alias="shortFeedback")


class GarminValueDescriptor(GarminModel):
    index: int = Field(alias="bodyBatteryValueDescriptorIndex")
    key: str = Field(alias="bodyBatteryValueDescriptorKey")


class GarminBodyBatteryReport(GarminModel):
    charged: int | None = None
    drained: int | None = None
    start_timestamp_gmt: UtcTimestamp = Field(default=None, alias="startTimestampGMT")
    end_timestamp_gmt: UtcTimestamp = Field(default=None, alias="endTimestampGMT")
    values_array: list[list[Any]] | None = Field(default=None, alias="bodyBatteryValuesArray")
    value_descriptors: list[GarminValueDescriptor] | None = Field(
        default=None, alias="bodyBatteryValueDescriptorDTOList"
    )
    events: list[GarminBodyBatteryEvent] | None = Field(
        default=None, alias="bodyBatteryActivityEvent"
    )


# ---------------------------------------------------------------------------
# Tool output
# ---------------------------------------------------------------------------


class HrvBaseline(OutputModel):
    low_upper_ms: int | None = Field(description="Upper bound of the LOW range.")
    balanced_low_ms: int | None = Field(description="Lower bound of the BALANCED range.")
    balanced_upper_ms: int | None = Field(description="Upper bound of the BALANCED range.")


class Hrv(OutputModel):
    status: str | None = Field(description="Garmin HRV status, e.g. BALANCED, UNBALANCED, LOW.")
    feedback: str | None
    last_night_avg_ms: int | None
    last_night_5_min_high_ms: int | None
    weekly_avg_ms: int | None
    baseline: HrvBaseline | None
    measurement_start_utc: datetime | None
    measurement_end_utc: datetime | None


class BodyBatteryLevel(OutputModel):
    time_utc: datetime
    level: int = Field(description="Body Battery level 0-100.")


class BodyBatteryEvent(OutputModel):
    type: str | None = Field(description="Garmin event type, e.g. SLEEP, RECOVERY, ACTIVITY.")
    start_utc: datetime | None
    start_local: datetime | None
    duration_seconds: int | None
    impact: int | None = Field(description="Body Battery points gained (+) or lost (-).")
    feedback: str | None


class BodyBatteryReport(OutputModel):
    charged: int | None
    drained: int | None
    levels: list[BodyBatteryLevel]
    events: list[BodyBatteryEvent]


class RecoverySummary(OutputModel):
    calendar_date: date
    has_data: bool
    hrv: Hrv | None = None
    body_battery: BodyBatteryReport | None = None

    @classmethod
    def from_garmin(
        cls,
        requested_date: date,
        raw_hrv: dict[str, Any] | None,
        raw_body_battery: dict[str, Any] | None,
    ) -> RecoverySummary:
        hrv = _hrv_from_garmin(raw_hrv)
        body_battery = _body_battery_from_garmin(raw_body_battery)
        return cls(
            calendar_date=requested_date,
            has_data=hrv is not None or body_battery is not None,
            hrv=hrv,
            body_battery=body_battery,
        )


def _hrv_from_garmin(raw: dict[str, Any] | None) -> Hrv | None:
    if raw is None:
        return None
    hrv = GarminHrv.model_validate(raw)
    summary = hrv.hrv_summary
    if summary is None or (summary.last_night_avg is None and summary.weekly_avg is None):
        return None
    baseline = None
    if summary.baseline is not None:
        baseline = HrvBaseline(
            low_upper_ms=summary.baseline.low_upper,
            balanced_low_ms=summary.baseline.balanced_low,
            balanced_upper_ms=summary.baseline.balanced_upper,
        )
    return Hrv(
        status=summary.status,
        feedback=summary.feedback_phrase,
        last_night_avg_ms=summary.last_night_avg,
        last_night_5_min_high_ms=summary.last_night_5_min_high,
        weekly_avg_ms=summary.weekly_avg,
        baseline=baseline,
        measurement_start_utc=hrv.start_timestamp_gmt,
        measurement_end_utc=hrv.end_timestamp_gmt,
    )


def _body_battery_from_garmin(raw: dict[str, Any] | None) -> BodyBatteryReport | None:
    if raw is None:
        return None
    report = GarminBodyBatteryReport.model_validate(raw)
    levels = _levels(report)
    events = [_event(event) for event in report.events or []]
    if report.charged is None and report.drained is None and not levels and not events:
        return None
    return BodyBatteryReport(
        charged=report.charged,
        drained=report.drained,
        levels=levels,
        events=events,
    )


def _levels(report: GarminBodyBatteryReport) -> list[BodyBatteryLevel]:
    """Decode [timestamp_ms, level] samples using Garmin's value descriptors."""
    descriptors = {d.key: d.index for d in report.value_descriptors or []}
    time_index = descriptors.get("timestamp", 0)
    level_index = descriptors.get("bodyBatteryLevel", 1)
    levels = []
    for sample in report.values_array or []:
        if len(sample) <= max(time_index, level_index):
            continue
        time_utc = parse_timestamp(sample[time_index], utc=True)
        level = sample[level_index]
        if time_utc is None or level is None:
            continue
        levels.append(BodyBatteryLevel(time_utc=time_utc, level=level))
    return levels


def _event(event: GarminBodyBatteryEvent) -> BodyBatteryEvent:
    start_local = None
    if event.event_start_time_gmt is not None and event.timezone_offset is not None:
        start_local = (
            event.event_start_time_gmt + timedelta(milliseconds=event.timezone_offset)
        ).replace(tzinfo=None)
    duration = event.duration_in_milliseconds
    feedback = event.short_feedback if event.short_feedback not in (None, "NONE") else None
    return BodyBatteryEvent(
        type=event.event_type,
        start_utc=event.event_start_time_gmt,
        start_local=start_local,
        duration_seconds=None if duration is None else duration // 1000,
        impact=event.body_battery_impact,
        feedback=feedback,
    )
