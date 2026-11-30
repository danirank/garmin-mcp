from __future__ import annotations

from datetime import date

import httpx
import pytest

import clients.garmin_client as garmin_client_module
from clients.errors import (
    GarminAuthError,
    GarminBadRequestError,
    GarminConfigurationError,
    GarminNotFoundError,
    GarminRateLimitedError,
    GarminResponseError,
    GarminUnavailableError,
    parse_retry_after,
)
from clients.garmin_client import SLEEP_DAILY_PATH
from tests.helpers import FakeGarmin, build_client


def test_sends_bearer_token_and_query() -> None:
    fake = FakeGarmin()
    token = fake.issue_token()
    fake.data_responses.append(httpx.Response(200, json={"calendarDate": "2026-11-29"}))

    result = build_client(fake).get_daily_sleep(date(2026, 11, 29))

    assert result == {"calendarDate": "2026-11-29"}
    request = fake.data_requests[0]
    assert request.url.path == SLEEP_DAILY_PATH
    assert request.url.params["date"] == "2026-11-29"
    assert request.headers["Authorization"] == f"Bearer {token}"


@pytest.mark.parametrize("response", [httpx.Response(204), httpx.Response(200, content=b"")])
def test_empty_response_means_no_data(response: httpx.Response) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(response)
    assert build_client(fake).get_daily_sleep(date(2026, 11, 29)) is None


def test_reuses_token_across_requests() -> None:
    fake = FakeGarmin()
    fake.data_responses += [httpx.Response(200, json={}), httpx.Response(200, json={})]
    client = build_client(fake)
    client.get_json("/a")
    client.get_json("/b")
    assert fake.tokens_issued == 1


def test_401_renews_token_once_and_retries() -> None:
    fake = FakeGarmin()
    first = fake.issue_token()
    second = fake.issue_token()
    fake.data_responses += [httpx.Response(401), httpx.Response(200, json={"ok": True})]

    assert build_client(fake).get_json("/x") == {"ok": True}
    auth_headers = [r.headers["Authorization"] for r in fake.data_requests]
    assert auth_headers == [f"Bearer {first}", f"Bearer {second}"]


def test_repeated_401_raises_auth_error() -> None:
    fake = FakeGarmin()
    fake.data_responses += [httpx.Response(401), httpx.Response(401)]
    with pytest.raises(GarminAuthError):
        build_client(fake).get_json("/x")
    assert fake.tokens_issued == 2


def test_server_errors_are_retried_with_backoff() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(502),
        httpx.Response(503),
        httpx.Response(200, json={"ok": True}),
    ]
    sleeps: list[float] = []

    assert build_client(fake, sleeps=sleeps).get_json("/x") == {"ok": True}
    assert len(sleeps) == 2
    assert 0.5 <= sleeps[0] <= 0.75
    assert 1.0 <= sleeps[1] <= 1.5


def test_retries_are_bounded() -> None:
    fake = FakeGarmin()
    fake.data_responses += [httpx.Response(500)] * 3
    sleeps: list[float] = []
    with pytest.raises(GarminUnavailableError):
        build_client(fake, sleeps=sleeps).get_json("/x")
    assert len(fake.data_requests) == 3
    assert len(sleeps) == 2


def test_timeouts_are_retried() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.ReadTimeout("slow"),
        httpx.Response(200, json={"ok": True}),
    ]
    assert build_client(fake).get_json("/x") == {"ok": True}


def test_rate_limit_honours_retry_after() -> None:
    fake = FakeGarmin()
    fake.data_responses += [
        httpx.Response(429, headers={"Retry-After": "2"}),
        httpx.Response(200, json={"ok": True}),
    ]
    sleeps: list[float] = []
    assert build_client(fake, sleeps=sleeps).get_json("/x") == {"ok": True}
    assert sleeps == [2.0]


def test_rate_limit_with_long_retry_after_fails_fast() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(429, headers={"Retry-After": "120"}))
    sleeps: list[float] = []
    with pytest.raises(GarminRateLimitedError) as excinfo:
        build_client(fake, sleeps=sleeps).get_json("/x")
    assert excinfo.value.retry_after == 120
    assert sleeps == []


@pytest.mark.parametrize(
    ("status", "error_type"),
    [(400, GarminBadRequestError), (403, GarminAuthError), (404, GarminNotFoundError)],
)
def test_client_errors_are_not_retried(status: int, error_type: type[Exception]) -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(status, text="health data must not leak"))
    with pytest.raises(error_type) as excinfo:
        build_client(fake).get_json("/x")
    assert len(fake.data_requests) == 1
    assert "health data" not in str(excinfo.value)


def test_invalid_json_raises_response_error() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, text="<html>"))
    with pytest.raises(GarminResponseError):
        build_client(fake).get_json("/x")


def test_unexpected_sleep_payload_shape() -> None:
    fake = FakeGarmin()
    fake.data_responses.append(httpx.Response(200, json=[1, 2]))
    with pytest.raises(GarminResponseError):
        build_client(fake).get_daily_sleep(date(2026, 11, 29))


def test_token_failure_is_retried_as_transient() -> None:
    fake = FakeGarmin()
    fake.token_responses.append(httpx.Response(503))
    fake.data_responses.append(httpx.Response(200, json={"ok": True}))
    assert build_client(fake).get_json("/x") == {"ok": True}
    assert fake.tokens_issued == 2


@pytest.mark.parametrize(
    ("header", "expected"),
    [(None, None), ("5", 5.0), ("-3", 0.0), ("soon", None), ("Wed, 21 Oct 2015 07:28:00 GMT", 0.0)],
)
def test_parse_retry_after(header: str | None, expected: float | None) -> None:
    assert parse_retry_after(header) == expected


def test_factory_requires_api_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(garmin_client_module, "_client", None)
    monkeypatch.delenv("GARMIN_PERSONAL_API_KEY", raising=False)
    with pytest.raises(GarminConfigurationError):
        garmin_client_module.get_garmin_client()


def test_factory_creates_singleton(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(garmin_client_module, "_client", None)
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "k")
    monkeypatch.setenv("GARMIN_API_BASE_URL", "https://example.test")
    first = garmin_client_module.get_garmin_client()
    assert garmin_client_module.get_garmin_client() is first
    assert str(first._http.base_url) == "https://example.test"
    monkeypatch.setattr(garmin_client_module, "_client", None)


def test_factory_rejects_invalid_timeout(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(garmin_client_module, "_client", None)
    monkeypatch.setenv("GARMIN_PERSONAL_API_KEY", "k")
    monkeypatch.setenv("GARMIN_HTTP_TIMEOUT_SECONDS", "fast")
    with pytest.raises(GarminConfigurationError):
        garmin_client_module.get_garmin_client()
