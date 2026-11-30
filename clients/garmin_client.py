"""HTTP client for the Garmin Connect Personal API.

Endpoints are taken from Garmin's Personal API OpenAPI specification:
https://developer.garmin.com/gc-developer-program/personal/swagger-docs/

Responsibilities: bearer authentication via TokenProvider, connection reuse,
timeouts, bounded retries for transient failures (timeouts, connection errors,
HTTP 5xx, HTTP 429), and mapping HTTP failures to GarminError subclasses.

Response bodies are never logged because they contain personal health data.
"""

from __future__ import annotations

import logging
import os
import random
import threading
import time
from collections.abc import Callable, Mapping
from datetime import date
from typing import Any

import httpx

from authentication.token_provider import TokenProvider
from clients.errors import (
    TRANSIENT_ERRORS,
    GarminConfigurationError,
    GarminError,
    GarminRateLimitedError,
    GarminResponseError,
    GarminUnavailableError,
    error_for_status,
)

logger = logging.getLogger(__name__)

DEFAULT_BASE_URL = "https://personal.connectapi.garmin.com"
DEFAULT_TIMEOUT_SECONDS = 20.0
CONNECT_TIMEOUT_SECONDS = 5.0
USER_AGENT = "garmin-mcp/0.1"

SLEEP_DAILY_PATH = "/sleep-service/sleep/dailySleep"
DAILY_SUMMARY_PATH = "/usersummary-service/usersummary/daily"
HRV_DAILY_PATH = "/hrv-service/hrv/{date}"
BODY_BATTERY_DAILY_PATH = "/wellness-service/wellness/bodyBattery/reports/daily"
ACTIVITIES_SEARCH_PATH = "/activitylist-service/activities/search/activities"
ACTIVITY_PATH = "/activity-service/activity/{activity_id}"
DAILY_SUMMARIES_PATH = "/usersummary-service/v2/dailysummaries"
HRV_RANGE_PATH = "/hrv-service/hrv/daily/{start}/{end}"


class GarminClient:
    """Read-only Garmin Personal API client."""

    def __init__(
        self,
        http: httpx.Client,
        token_provider: TokenProvider,
        *,
        max_retries: int = 2,
        backoff_base_seconds: float = 0.5,
        max_retry_after_seconds: float = 10.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> None:
        self._http = http
        self._tokens = token_provider
        self._max_retries = max_retries
        self._backoff_base = backoff_base_seconds
        self._max_retry_after = max_retry_after_seconds
        self._sleep = sleep

    def get_daily_sleep(self, calendar_date: date) -> dict[str, Any] | None:
        """Return the DailySleepDTO for a calendar date, or None if Garmin has no data."""
        data = self.get_json(SLEEP_DAILY_PATH, params={"date": calendar_date.isoformat()})
        return _object_or_none(data, "sleep")

    def get_daily_summary(self, calendar_date: date) -> dict[str, Any] | None:
        """Return the daily user summary for a calendar date, or None if Garmin has no data."""
        data = self.get_json(DAILY_SUMMARY_PATH, params={"calendarDate": calendar_date.isoformat()})
        return _object_or_none(data, "daily summary")

    def get_hrv(self, calendar_date: date) -> dict[str, Any] | None:
        """Return the overnight HRV report for a calendar date, or None if Garmin has no data."""
        data = self.get_json(HRV_DAILY_PATH.format(date=calendar_date.isoformat()))
        return _object_or_none(data, "HRV")

    def get_body_battery_daily(self, calendar_date: date) -> dict[str, Any] | None:
        """Return the Body Battery daily report for a calendar date, or None if absent."""
        day = calendar_date.isoformat()
        data = self.get_json(BODY_BATTERY_DAILY_PATH, params={"startDate": day, "endDate": day})
        if data is None:
            return None
        if not isinstance(data, list):
            raise GarminResponseError("Garmin returned an unexpected Body Battery payload shape.")
        for report in data:
            if not isinstance(report, dict):
                raise GarminResponseError(
                    "Garmin returned an unexpected Body Battery payload shape."
                )
            if report.get("date") in (None, day):
                return report
        return None

    def get_activities(self, start_date: date, end_date: date, limit: int) -> list[dict[str, Any]]:
        """Return up to `limit` activities that started between the dates (inclusive), newest
        first."""
        data = self.get_json(
            ACTIVITIES_SEARCH_PATH,
            params={
                "startDate": start_date.isoformat(),
                "endDate": end_date.isoformat(),
                "start": 0,
                "limit": limit,
            },
        )
        if data is None:
            return []
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise GarminResponseError("Garmin returned an unexpected activity list payload shape.")
        return data

    def get_activity(self, activity_id: int) -> dict[str, Any] | None:
        """Return one activity's summary, or None if Garmin returns no content."""
        data = self.get_json(ACTIVITY_PATH.format(activity_id=activity_id))
        return _object_or_none(data, "activity")

    def get_daily_summaries(self, start_date: date, end_date: date) -> list[dict[str, Any]]:
        """Return the daily summaries in a date range (days without data are absent)."""
        data = self.get_json(
            DAILY_SUMMARIES_PATH,
            params={"startDate": start_date.isoformat(), "endDate": end_date.isoformat()},
        )
        if data is None:
            return []
        if not isinstance(data, dict):
            raise GarminResponseError("Garmin returned an unexpected daily summaries shape.")
        return _list_of_objects(data.get("data"), "daily summaries")

    def get_hrv_range(self, start_date: date, end_date: date) -> list[dict[str, Any]]:
        """Return the nightly HRV summaries in a date range (nights without data are absent)."""
        data = self.get_json(
            HRV_RANGE_PATH.format(start=start_date.isoformat(), end=end_date.isoformat())
        )
        if data is None:
            return []
        if not isinstance(data, dict):
            raise GarminResponseError("Garmin returned an unexpected HRV range shape.")
        return _list_of_objects(data.get("hrvSummaries"), "HRV range")

    def get_json(self, path: str, params: Mapping[str, Any] | None = None) -> Any:
        """GET a Personal API path and return decoded JSON, or None for an empty response."""
        attempt = 0
        while True:
            try:
                return self._get_json_once(path, params)
            except TRANSIENT_ERRORS as error:
                delay = self._retry_delay(error, attempt)
                if delay is None:
                    raise
                attempt += 1
                logger.warning(
                    "Garmin request %s failed (%s); retry %d/%d in %.1fs",
                    path,
                    error.code,
                    attempt,
                    self._max_retries,
                    delay,
                )
                self._sleep(delay)

    def _get_json_once(self, path: str, params: Mapping[str, Any] | None) -> Any:
        token, response = self._send_authenticated(path, params)
        if response.status_code == 401:
            # The token may have been revoked before its expiry: renew once.
            self._tokens.invalidate(token)
            _, response = self._send_authenticated(path, params)
        if not response.is_success:
            raise error_for_status(response)
        if response.status_code == 204 or not response.content:
            return None
        try:
            return response.json()
        except ValueError:
            raise GarminResponseError(
                "Garmin returned a response that is not valid JSON."
            ) from None

    def _send_authenticated(
        self, path: str, params: Mapping[str, Any] | None
    ) -> tuple[str, httpx.Response]:
        token = self._tokens.get_token()
        started = time.monotonic()
        try:
            response = self._http.get(
                path,
                params=params,
                headers={"Authorization": f"Bearer {token}", "Accept": "application/json"},
            )
        except httpx.TimeoutException:
            raise GarminUnavailableError("Timed out waiting for Garmin.") from None
        except httpx.TransportError:
            raise GarminUnavailableError("Could not connect to Garmin.") from None
        logger.info(
            "Garmin GET %s -> %d in %dms",
            path,
            response.status_code,
            (time.monotonic() - started) * 1000,
        )
        return token, response

    def _retry_delay(self, error: GarminError, attempt: int) -> float | None:
        """Seconds to wait before retrying, or None if the error should be raised."""
        if attempt >= self._max_retries:
            return None
        if isinstance(error, GarminRateLimitedError) and error.retry_after is not None:
            if error.retry_after > self._max_retry_after:
                return None
            return error.retry_after
        backoff = self._backoff_base * (2**attempt)
        return backoff + random.uniform(0, backoff / 2)  # noqa: S311 - jitter, not crypto


def _object_or_none(data: Any, what: str) -> dict[str, Any] | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise GarminResponseError(f"Garmin returned an unexpected {what} payload shape.")
    return data


def _list_of_objects(data: Any, what: str) -> list[dict[str, Any]]:
    if data is None:
        return []
    if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
        raise GarminResponseError(f"Garmin returned an unexpected {what} payload shape.")
    return data


_client: GarminClient | None = None
_client_lock = threading.Lock()


def get_garmin_client() -> GarminClient:
    """Return the process-wide client, creating it from environment variables on first use.

    Environment variables:
        GARMIN_PERSONAL_API_KEY: required personal API key.
        GARMIN_API_BASE_URL: optional, defaults to the global (.com) Personal API host.
        GARMIN_HTTP_TIMEOUT_SECONDS: optional read/write timeout, defaults to 20.
    """
    global _client
    if _client is not None:
        return _client
    with _client_lock:
        if _client is None:
            _client = _create_client_from_environment()
        return _client


def _create_client_from_environment() -> GarminClient:
    base_url = os.environ.get("GARMIN_API_BASE_URL", "").strip() or DEFAULT_BASE_URL
    timeout_setting = os.environ.get("GARMIN_HTTP_TIMEOUT_SECONDS", "").strip()
    try:
        timeout = float(timeout_setting) if timeout_setting else DEFAULT_TIMEOUT_SECONDS
    except ValueError:
        raise GarminConfigurationError("GARMIN_HTTP_TIMEOUT_SECONDS must be a number.") from None

    http = httpx.Client(
        base_url=base_url,
        timeout=httpx.Timeout(timeout, connect=CONNECT_TIMEOUT_SECONDS),
        headers={"User-Agent": USER_AGENT},
    )
    try:
        tokens = TokenProvider(http, os.environ.get("GARMIN_PERSONAL_API_KEY", ""))
    except GarminError:
        http.close()
        raise
    return GarminClient(http, tokens)
