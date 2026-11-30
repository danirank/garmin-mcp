"""Garmin Personal API access token provider.

The Garmin Connect Personal API does not accept the personal API key directly.
The key is exchanged for a bearer access token (a JWT returned as plain text):

    POST {base_url}/personalapitoken-service/personal-api/personal-api-key/token
    Authorization: ApiKey <personal-api-key>

Tokens are valid for 24 hours (or until the key expires) and there are no
refresh tokens; a new token is obtained from the same endpoint. See
https://developer.garmin.com/gc-developer-program/personal/personal-faq/

Tokens are cached in memory only. Each Function App instance obtains its own
token on first use, so no shared state or persistent storage is needed.
"""

from __future__ import annotations

import base64
import binascii
import json
import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

import httpx

from clients.errors import (
    GarminAuthError,
    GarminConfigurationError,
    GarminUnavailableError,
    error_for_status,
)

logger = logging.getLogger(__name__)

TOKEN_PATH = "/personalapitoken-service/personal-api/personal-api-key/token"  # noqa: S105

# Renew tokens that expire within this window. Matches Garmin's reference client.
DEFAULT_REFRESH_MARGIN_SECONDS = 3600.0

# Documented token lifetime, used only if the JWT has no readable "exp" claim.
FALLBACK_TOKEN_LIFETIME_SECONDS = 24 * 3600.0


@dataclass(frozen=True)
class AccessToken:
    """A bearer token and its expiry as a Unix timestamp."""

    value: str = field(repr=False)
    expires_at: float


class TokenProvider:
    """Exchanges the personal API key for access tokens and caches them in memory.

    Thread-safe: concurrent callers that find the cached token stale trigger a
    single token request.
    """

    def __init__(
        self,
        http: httpx.Client,
        api_key: str,
        *,
        refresh_margin_seconds: float = DEFAULT_REFRESH_MARGIN_SECONDS,
        clock: Callable[[], float] = time.time,
    ) -> None:
        if not api_key or not api_key.strip():
            raise GarminConfigurationError(
                "GARMIN_PERSONAL_API_KEY is not configured for the Function App."
            )
        self._http = http
        self._api_key = api_key.strip()
        self._refresh_margin = refresh_margin_seconds
        self._clock = clock
        self._lock = threading.Lock()
        self._token: AccessToken | None = None

    def __repr__(self) -> str:
        return f"{type(self).__name__}(cached={self._token is not None})"

    def get_token(self) -> str:
        """Return a valid access token, requesting a new one when needed."""
        token = self._token
        if token is not None and self._is_fresh(token):
            return token.value
        with self._lock:
            token = self._token
            if token is None or not self._is_fresh(token):
                token = self._request_token()
                self._token = token
            return token.value

    def invalidate(self, token_value: str) -> None:
        """Drop the cached token if it is the given one (e.g. after HTTP 401)."""
        with self._lock:
            if self._token is not None and self._token.value == token_value:
                self._token = None

    def _is_fresh(self, token: AccessToken) -> bool:
        return token.expires_at - self._clock() > self._refresh_margin

    def _request_token(self) -> AccessToken:
        try:
            response = self._http.post(
                TOKEN_PATH,
                headers={"Authorization": f"ApiKey {self._api_key}", "Accept": "*/*"},
            )
        except httpx.TimeoutException:
            raise GarminUnavailableError("Timed out requesting a Garmin access token.") from None
        except httpx.TransportError:
            raise GarminUnavailableError("Could not connect to Garmin to obtain a token.") from None

        status = response.status_code
        if 400 <= status < 500 and status != 429:
            raise GarminAuthError(
                f"Garmin rejected the personal API key (HTTP {status}). Check that the key is "
                "valid and has not expired or been deleted."
            )
        if not response.is_success:
            raise error_for_status(response)

        value = response.text.strip()
        if not value:
            raise GarminAuthError("Garmin returned an empty access token.")

        expires_at = _jwt_expiration(value)
        if expires_at is None:
            logger.warning("Garmin access token has no readable expiry; assuming 24 hours.")
            expires_at = self._clock() + FALLBACK_TOKEN_LIFETIME_SECONDS

        logger.info(
            "Obtained Garmin access token; expires at %s",
            datetime.fromtimestamp(expires_at, UTC).isoformat(timespec="seconds"),
        )
        return AccessToken(value=value, expires_at=expires_at)


def _jwt_expiration(token: str) -> float | None:
    """Read the "exp" claim from a JWT without verifying its signature."""
    parts = token.split(".")
    if len(parts) != 3:
        return None
    payload = parts[1] + "=" * (-len(parts[1]) % 4)
    try:
        claims = json.loads(base64.urlsafe_b64decode(payload))
    except (binascii.Error, ValueError):
        return None
    exp = claims.get("exp") if isinstance(claims, dict) else None
    if isinstance(exp, bool) or not isinstance(exp, int | float):
        return None
    return float(exp)
