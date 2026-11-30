"""Error types for the Garmin integration.

Messages are safe to return to MCP clients and to log: they never contain
credentials, tokens, or Garmin response bodies (which may hold health data).
"""

from __future__ import annotations

from datetime import UTC, datetime
from email.utils import parsedate_to_datetime

import httpx


class GarminError(Exception):
    """Base class for Garmin integration errors."""

    code = "garmin_error"

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class GarminConfigurationError(GarminError):
    """Required configuration is missing or invalid."""

    code = "configuration_error"


class GarminAuthError(GarminError):
    """The API key or access token was rejected."""

    code = "authentication_failed"


class GarminBadRequestError(GarminError):
    """Garmin rejected the request parameters."""

    code = "bad_request"


class GarminNotFoundError(GarminError):
    """The requested resource does not exist."""

    code = "not_found"


class GarminRateLimitedError(GarminError):
    """Garmin returned HTTP 429."""

    code = "rate_limited"

    def __init__(self, message: str, retry_after: float | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class GarminUnavailableError(GarminError):
    """Transient failure: timeout, connection error, or HTTP 5xx."""

    code = "upstream_unavailable"


class GarminResponseError(GarminError):
    """Garmin returned a response that could not be understood."""

    code = "invalid_response"


TRANSIENT_ERRORS: tuple[type[GarminError], ...] = (GarminRateLimitedError, GarminUnavailableError)


def parse_retry_after(value: str | None) -> float | None:
    """Parse a Retry-After header (delta-seconds or HTTP date) into seconds."""
    if not value:
        return None
    value = value.strip()
    try:
        return max(0.0, float(value))
    except ValueError:
        pass
    try:
        retry_at = parsedate_to_datetime(value)
    except (TypeError, ValueError):
        return None
    if retry_at.tzinfo is None:
        retry_at = retry_at.replace(tzinfo=UTC)
    return max(0.0, (retry_at - datetime.now(UTC)).total_seconds())


def error_for_status(response: httpx.Response) -> GarminError:
    """Map an unsuccessful Garmin HTTP response to a GarminError."""
    status = response.status_code
    if status == 400:
        return GarminBadRequestError("Garmin rejected the request parameters (HTTP 400).")
    if status in (401, 403):
        return GarminAuthError(f"Garmin rejected the credentials (HTTP {status}).")
    if status == 404:
        return GarminNotFoundError("Garmin has no data for the requested resource (HTTP 404).")
    if status == 429:
        return GarminRateLimitedError(
            "Garmin rate limit reached (HTTP 429). Try again later.",
            retry_after=parse_retry_after(response.headers.get("Retry-After")),
        )
    if status >= 500:
        return GarminUnavailableError(f"Garmin is temporarily unavailable (HTTP {status}).")
    return GarminResponseError(f"Unexpected response from Garmin (HTTP {status}).")
