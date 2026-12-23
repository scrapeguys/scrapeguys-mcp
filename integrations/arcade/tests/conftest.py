"""Fixtures: a fake Arcade context and a mocked ScrapeGuys API. No test reaches the network."""

import json
from collections.abc import Callable
from typing import Any
from unittest.mock import MagicMock

import httpx
import pytest

from scrapeguys import client as client_module

TEST_KEY = "gsk_test_key_not_real"
JOB_ID = "3f6c1a2b-0d4e-4c8a-9b1f-2a3b4c5d6e7f"


@pytest.fixture(autouse=True)
def no_network(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every test runs with the network blocked; the api fixture installs the fake API."""

    def refuse(request: httpx.Request) -> httpx.Response:
        raise AssertionError(f"network blocked in tests: {request.method} {request.url}")

    monkeypatch.setattr(client_module, "_TRANSPORT", httpx.MockTransport(refuse))


@pytest.fixture
def context() -> MagicMock:
    ctx = MagicMock()
    ctx.get_secret = MagicMock(return_value=TEST_KEY)
    return ctx


class FakeApi:
    """Answers requests from a queue of (method, path) -> response rules, and records them.
    ``now`` is the fake clock the client reads; a rule may advance it to model a slow answer."""

    def __init__(self) -> None:
        self.now = 0.0
        self.requests: list[httpx.Request] = []
        # The fake clock when each request started.
        self.started_at: list[float] = []
        self._routes: dict[tuple[str, str], list[Callable[[httpx.Request], httpx.Response]]] = {}

    def add(
        self,
        method: str,
        path: str,
        status: int = 200,
        body: Any = None,
        headers: dict[str, str] | None = None,
    ) -> None:
        def respond(_request: httpx.Request) -> httpx.Response:
            return httpx.Response(status, json=body, headers=headers)

        self._routes.setdefault((method, path), []).append(respond)

    def add_error(self, method: str, path: str, exc: Exception) -> None:
        def respond(request: httpx.Request) -> httpx.Response:
            raise exc

        self._routes.setdefault((method, path), []).append(respond)

    def add_rule(
        self, method: str, path: str, rule: Callable[[httpx.Request], httpx.Response]
    ) -> None:
        self._routes.setdefault((method, path), []).append(rule)

    def read_timeout(self, index: int) -> float:
        """The read timeout the client gave request ``index``."""
        return float(self.requests[index].extensions["timeout"]["read"])

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        self.started_at.append(self.now)
        key = (request.method, request.url.path)
        queue = self._routes.get(key)
        if not queue:
            raise AssertionError(f"unexpected request {key}")
        # The last rule for a route keeps answering once the queue is down to it.
        rule = queue.pop(0) if len(queue) > 1 else queue[0]
        return rule(request)

    def json_of(self, index: int) -> Any:
        return json.loads(self.requests[index].content)


@pytest.fixture
def api(monkeypatch: pytest.MonkeyPatch, no_network: None) -> FakeApi:
    fake = FakeApi()
    monkeypatch.setattr(client_module, "_TRANSPORT", httpx.MockTransport(fake.handler))

    async def fake_sleep(seconds: float) -> None:
        fake.now += seconds

    monkeypatch.setattr(client_module, "_sleep", fake_sleep)
    monkeypatch.setattr(client_module, "_now", lambda: fake.now)
    return fake
