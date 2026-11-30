from __future__ import annotations

import threading

import httpx
import pytest

from authentication.token_provider import TOKEN_PATH, TokenProvider, _jwt_expiration
from clients.errors import (
    GarminAuthError,
    GarminConfigurationError,
    GarminRateLimitedError,
    GarminUnavailableError,
)
from tests.helpers import API_KEY, NOW, FakeGarmin, make_jwt


def provider(fake: FakeGarmin, clock=lambda: NOW) -> TokenProvider:
    return TokenProvider(fake.http_client(), API_KEY, clock=clock)


def test_requests_token_with_api_key_header() -> None:
    fake = FakeGarmin()
    token = fake.issue_token()

    assert provider(fake).get_token() == token
    request = fake.requests[0]
    assert request.method == "POST"
    assert request.url.path == TOKEN_PATH
    assert request.headers["Authorization"] == f"ApiKey {API_KEY}"


def test_caches_token_until_refresh_window() -> None:
    fake = FakeGarmin()
    first = fake.issue_token(exp=NOW + 24 * 3600)
    second = fake.issue_token(exp=NOW + 48 * 3600)
    now = [NOW]
    tokens = provider(fake, clock=lambda: now[0])

    assert tokens.get_token() == first
    now[0] = NOW + 22 * 3600  # 2 hours left: still fresh
    assert tokens.get_token() == first
    assert fake.tokens_issued == 1

    now[0] = NOW + 23 * 3600 + 1  # inside the 1 hour refresh margin
    assert tokens.get_token() == second
    assert fake.tokens_issued == 2


def test_invalidate_forces_new_token() -> None:
    fake = FakeGarmin()
    first = fake.issue_token()
    second = fake.issue_token()
    tokens = provider(fake)

    assert tokens.get_token() == first
    tokens.invalidate("some-other-token")
    assert tokens.get_token() == first
    tokens.invalidate(first)
    assert tokens.get_token() == second


def test_concurrent_callers_share_one_token_request() -> None:
    fake = FakeGarmin()
    tokens = provider(fake)
    results: list[str] = []
    barrier = threading.Barrier(8)

    def worker() -> None:
        barrier.wait()
        results.append(tokens.get_token())

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    assert fake.tokens_issued == 1
    assert len(set(results)) == 1


@pytest.mark.parametrize("status", [400, 401, 403, 404])
def test_rejected_key_raises_auth_error(status: int) -> None:
    fake = FakeGarmin()
    fake.token_responses.append(httpx.Response(status, text="secret details"))

    with pytest.raises(GarminAuthError) as excinfo:
        provider(fake).get_token()
    assert "secret details" not in excinfo.value.message
    assert API_KEY not in excinfo.value.message


def test_server_error_is_transient() -> None:
    fake = FakeGarmin()
    fake.token_responses.append(httpx.Response(503))
    with pytest.raises(GarminUnavailableError):
        provider(fake).get_token()


def test_rate_limit_is_reported_with_retry_after() -> None:
    fake = FakeGarmin()
    fake.token_responses.append(httpx.Response(429, headers={"Retry-After": "3"}))
    with pytest.raises(GarminRateLimitedError) as excinfo:
        provider(fake).get_token()
    assert excinfo.value.retry_after == 3


def test_connection_error_is_transient() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("boom", request=request)

    http = httpx.Client(base_url="https://garmin.test", transport=httpx.MockTransport(handler))
    with pytest.raises(GarminUnavailableError):
        TokenProvider(http, API_KEY).get_token()


def test_token_without_exp_falls_back_to_documented_lifetime() -> None:
    fake = FakeGarmin()
    fake.token_responses.append(httpx.Response(200, text="opaque-token"))
    now = [NOW]
    tokens = provider(fake, clock=lambda: now[0])

    assert tokens.get_token() == "opaque-token"
    now[0] = NOW + 22 * 3600
    assert tokens.get_token() == "opaque-token"
    assert fake.tokens_issued == 1


def test_empty_token_raises_auth_error() -> None:
    fake = FakeGarmin()
    fake.token_responses.append(httpx.Response(200, text="  "))
    with pytest.raises(GarminAuthError):
        provider(fake).get_token()


@pytest.mark.parametrize("key", ["", "   "])
def test_missing_api_key_is_configuration_error(key: str) -> None:
    with pytest.raises(GarminConfigurationError):
        TokenProvider(httpx.Client(), key)


def test_repr_does_not_leak_secrets() -> None:
    fake = FakeGarmin()
    token = fake.issue_token()
    tokens = provider(fake)
    tokens.get_token()

    assert API_KEY not in repr(tokens)
    assert token not in repr(tokens._token)


@pytest.mark.parametrize(
    ("token", "expected"),
    [
        (make_jwt(1234.0), 1234.0),
        (make_jwt(None), None),
        (make_jwt("soon"), None),  # type: ignore[arg-type]
        ("not-a-jwt", None),
        ("a.!!!.c", None),
    ],
)
def test_jwt_expiration(token: str, expected: float | None) -> None:
    assert _jwt_expiration(token) == expected
