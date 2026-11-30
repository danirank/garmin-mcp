"""Test helpers. All data here is synthetic; never add real Garmin data."""

from __future__ import annotations

import base64
import json
from collections.abc import Callable

import httpx

from authentication.token_provider import TOKEN_PATH, TokenProvider
from clients.garmin_client import GarminClient

BASE_URL = "https://garmin.test"
API_KEY = "test-api-key"
NOW = 1_800_000_000.0


def make_jwt(exp: float | None, extra: dict | None = None) -> str:
    def encode(part: dict) -> str:
        return base64.urlsafe_b64encode(json.dumps(part).encode()).rstrip(b"=").decode()

    claims = dict(extra or {})
    if exp is not None:
        claims["exp"] = exp
    return f"{encode({'alg': 'none'})}.{encode(claims)}.signature"


class FakeGarmin:
    """Scriptable fake of the Garmin Personal API used through httpx.MockTransport."""

    def __init__(self) -> None:
        self.token_responses: list[httpx.Response] = []
        self.data_responses: list[httpx.Response | Exception] = []
        self.requests: list[httpx.Request] = []
        self.tokens_issued = 0

    def issue_token(self, exp: float = NOW + 24 * 3600) -> str:
        token = make_jwt(exp, {"n": self.tokens_issued + len(self.token_responses)})
        self.token_responses.append(httpx.Response(200, text=token))
        return token

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        if request.url.path == TOKEN_PATH:
            self.tokens_issued += 1
            if self.token_responses:
                return self.token_responses.pop(0)
            return httpx.Response(200, text=make_jwt(NOW + 24 * 3600, {"n": self.tokens_issued}))
        if not self.data_responses:
            raise AssertionError(f"Unexpected request: {request.method} {request.url}")
        response = self.data_responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    @property
    def data_requests(self) -> list[httpx.Request]:
        return [r for r in self.requests if r.url.path != TOKEN_PATH]

    def http_client(self) -> httpx.Client:
        return httpx.Client(base_url=BASE_URL, transport=httpx.MockTransport(self.handler))


def build_client(
    fake: FakeGarmin,
    *,
    clock: Callable[[], float] = lambda: NOW,
    sleeps: list[float] | None = None,
    max_retries: int = 2,
) -> GarminClient:
    http = fake.http_client()
    tokens = TokenProvider(http, API_KEY, clock=clock)
    recorded = sleeps if sleeps is not None else []
    return GarminClient(http, tokens, max_retries=max_retries, sleep=recorded.append)
