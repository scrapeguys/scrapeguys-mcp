"""A small async client for the ScrapeGuys REST API.

Every scrape is an asynchronous job: a submit answers 202 with a ``job_id``, then the job is
polled on its own endpoint until ``status`` is ``completed`` or ``failed``. Polling is free;
only the submit is billed. This module submits, polls with a bounded wait and turns HTTP
errors into Arcade tool errors that tell the model what to do next.
"""

from __future__ import annotations

import asyncio
import time
import uuid
from collections.abc import Awaitable, Callable
from enum import Enum
from typing import Any

import httpx
from arcade_mcp_server.exceptions import (
    ErrorKind,
    NetworkTransportError,
    RetryableToolError,
    ToolExecutionError,
    UpstreamError,
    UpstreamRateLimitError,
)

API_BASE_URL = "https://api.scrapeguys.com/api/v1"
API_KEY_SECRET = "SCRAPEGUYS_API_KEY"  # noqa: S105 - the secret's name, not a value
USER_AGENT = "scrapeguys-arcade/0.1.0"

# The API asks clients to poll about every 2 seconds.
POLL_INTERVAL_SECONDS = 2.0
# Arcade Cloud ends a tool call after roughly 30 to 60 seconds, so a tool waits at most this
# long and then hands back the job_id for get_job_result.
MAX_WAIT_SECONDS = 25
DEFAULT_WAIT_SECONDS = 25
REQUEST_TIMEOUT = httpx.Timeout(20.0, connect=10.0)
# A submit is retried with the same Idempotency-Key, so a retry never creates a second job.
SUBMIT_ATTEMPTS = 3

TERMINAL_STATUSES = frozenset({"completed", "failed"})

# Tests replace these; production code leaves them alone.
_TRANSPORT: httpx.AsyncBaseTransport | None = None
_sleep: Callable[[float], Awaitable[None]] = asyncio.sleep
_now: Callable[[], float] = time.monotonic


class JobType(str, Enum):
    """Which kind of job a job_id belongs to. Each kind is polled on its own endpoint."""

    FLIGHT_SEARCH = "flight_search"
    HOTEL_RATES = "hotel_rates"
    CHEAPEST_ROOM = "cheapest_room"
    GOOGLE_HOTEL_PRICES = "google_hotel_prices"


SUBMIT_PATHS: dict[JobType, str] = {
    JobType.FLIGHT_SEARCH: "/flight-scraper/scrape/",
    JobType.HOTEL_RATES: "/scraper/ota-price/",
    JobType.CHEAPEST_ROOM: "/scraper/cheapest-room/",
    JobType.GOOGLE_HOTEL_PRICES: "/scraper/scrape/",
}
USAGE_PATH = "/scraper/usage/"


def poll_path(job_type: JobType, job_id: str) -> str:
    return f"{SUBMIT_PATHS[job_type]}{job_id}/"


def clamp_wait(max_wait_seconds: float | int | None) -> float:
    """The wait budget, kept within 0..MAX_WAIT_SECONDS."""
    if max_wait_seconds is None:
        return float(DEFAULT_WAIT_SECONDS)
    return float(min(max(max_wait_seconds, 0), MAX_WAIT_SECONDS))


def normalize_job_id(job_id: str) -> str:
    """A job id is a UUID; anything else is refused before it reaches a URL."""
    try:
        return str(uuid.UUID(str(job_id).strip()))
    except ValueError:
        raise RetryableToolError(
            f"'{job_id}' is not a ScrapeGuys job id.",
            additional_prompt_content=(
                "A job_id is a UUID such as 3f6c1a2b-0d4e-4c8a-9b1f-2a3b4c5d6e7f, exactly as a "
                "search tool returned it."
            ),
        ) from None


def drop_none(body: dict[str, Any]) -> dict[str, Any]:
    """Leave out the arguments the caller did not set, so the API applies its defaults."""
    return {k: v for k, v in body.items() if v is not None}


def _detail(response: httpx.Response) -> str:
    """The API's own explanation of a refused request, as one line."""
    try:
        body = response.json()
    except ValueError:
        return (response.text or response.reason_phrase or "").strip()[:500]
    if isinstance(body, dict):
        for key in ("detail", "error", "message"):
            if isinstance(body.get(key), str):
                return body[key]
        parts = []
        for field, value in body.items():
            if isinstance(value, list):
                value = " ".join(str(v) for v in value)
            parts.append(f"{field}: {value}")
        return "; ".join(parts)[:1000]
    return str(body)[:1000]


def _retry_after_ms(response: httpx.Response, default_seconds: int = 30) -> int:
    try:
        return int(float(response.headers.get("Retry-After", default_seconds)) * 1000)
    except ValueError:
        return default_seconds * 1000


def raise_for_response(response: httpx.Response) -> None:
    """Turn a non-2xx answer into the Arcade error that says what to do about it."""
    if response.is_success:
        return
    status = response.status_code
    detail = _detail(response)
    if status == 400:
        raise RetryableToolError(
            f"ScrapeGuys refused the request: {detail}",
            additional_prompt_content=(
                f"Correct the arguments and call the tool again. The API said: {detail}"
            ),
        )
    if status == 401:
        raise UpstreamError(
            "ScrapeGuys did not accept the API key (missing, invalid or deactivated). "
            f"Check the {API_KEY_SECRET} secret.",
            status_code=401,
        )
    if status == 402:
        raise ToolExecutionError(
            f"The ScrapeGuys account is out of credits: {detail} Nothing was submitted and "
            "nothing was charged. Add credits or wait for the next credit period."
        )
    if status == 403:
        raise UpstreamError(f"ScrapeGuys refused access: {detail}", status_code=403)
    if status == 404:
        raise UpstreamError(
            "ScrapeGuys has no job with this id for this job_type on this account. Check that "
            "job_type matches the tool that started the job.",
            status_code=404,
        )
    if status == 409:
        raise RetryableToolError(
            f"ScrapeGuys is still processing the first copy of this request: {detail}",
            retry_after_ms=_retry_after_ms(response, 5),
        )
    if status == 429:
        raise UpstreamRateLimitError(
            f"ScrapeGuys rate limit or quota reached: {detail}",
            retry_after_ms=_retry_after_ms(response, 60),
        )
    raise UpstreamError(f"ScrapeGuys answered HTTP {status}: {detail}", status_code=status)


def _transport_error(exc: httpx.TransportError) -> NetworkTransportError:
    if isinstance(exc, httpx.TimeoutException):
        kind = ErrorKind.NETWORK_TRANSPORT_RUNTIME_TIMEOUT
    elif isinstance(exc, httpx.ConnectError):
        kind = ErrorKind.NETWORK_TRANSPORT_RUNTIME_UNREACHABLE
    else:
        kind = ErrorKind.NETWORK_TRANSPORT_RUNTIME_UNMAPPED
    return NetworkTransportError(f"Could not reach ScrapeGuys ({type(exc).__name__}).", kind=kind)


def job_envelope(job_type: JobType, job_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    """What a tool returns: the finished job, or the job_id to collect it with later."""
    status = payload.get("status") or "pending"
    if status in TERMINAL_STATUSES:
        return {
            "done": True,
            "job_id": job_id,
            "job_type": job_type.value,
            "status": status,
            "outcome": payload.get("outcome"),
            "failure_reason": payload.get("failure_reason"),
            "job": payload,
        }
    return {
        "done": False,
        "job_id": job_id,
        "job_type": job_type.value,
        "status": status,
        "next_step": (
            "The job is still running. Call get_job_result with this job_id and "
            f"job_type='{job_type.value}' to collect it. Polling is free; do not submit the "
            "search again, which would be billed again."
        ),
    }


class ScrapeGuysClient:
    """One API key's view of the ScrapeGuys REST API."""

    def __init__(
        self,
        api_key: str,
        *,
        base_url: str = API_BASE_URL,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        if not api_key or not api_key.strip():
            raise ToolExecutionError(f"The {API_KEY_SECRET} secret is empty.")
        self._http = httpx.AsyncClient(
            base_url=base_url,
            headers={
                "X-API-Key": api_key.strip(),
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
            timeout=REQUEST_TIMEOUT,
            transport=transport if transport is not None else _TRANSPORT,
        )

    async def __aenter__(self) -> ScrapeGuysClient:
        return self

    async def __aexit__(self, *exc_info: object) -> None:
        await self._http.aclose()

    async def _request(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            return await self._http.request(method, path, **kwargs)
        except httpx.TransportError as exc:
            raise _transport_error(exc) from exc

    async def submit(self, job_type: JobType, body: dict[str, Any]) -> dict[str, Any]:
        """Submit one job. Retries on network errors, 409 and 5xx with the same
        Idempotency-Key, so the job is created (and billed) at most once."""
        headers = {"Idempotency-Key": str(uuid.uuid4())}
        last_error: Exception = UpstreamError("ScrapeGuys did not answer.", status_code=503)
        for attempt in range(SUBMIT_ATTEMPTS):
            if attempt:
                await _sleep(float(attempt))
            try:
                response = await self._request(
                    "POST", SUBMIT_PATHS[job_type], json=body, headers=headers
                )
            except NetworkTransportError as exc:
                last_error = exc
                continue
            if response.status_code == 409 or response.status_code >= 500:
                try:
                    raise_for_response(response)
                except (RetryableToolError, UpstreamError) as exc:
                    last_error = exc
                    continue
            raise_for_response(response)
            data = response.json()
            if not isinstance(data, dict) or not data.get("job_id"):
                raise UpstreamError(
                    "ScrapeGuys accepted the request but returned no job_id.", status_code=502
                )
            return data
        raise last_error

    async def poll(self, job_type: JobType, job_id: str) -> dict[str, Any]:
        response = await self._request("GET", poll_path(job_type, job_id))
        raise_for_response(response)
        data = response.json()
        if not isinstance(data, dict):
            raise UpstreamError("ScrapeGuys returned an unexpected poll answer.", status_code=502)
        return data

    async def wait(
        self,
        job_type: JobType,
        job_id: str,
        max_wait_seconds: float,
        *,
        last: dict[str, Any] | None = None,
        poll_first: bool = False,
    ) -> dict[str, Any]:
        """Poll until the job is finished or the wait budget is spent."""
        payload = last or {"status": "pending"}
        deadline = _now() + max_wait_seconds
        if poll_first:
            payload = await self.poll(job_type, job_id)
        while payload.get("status") not in TERMINAL_STATUSES:
            remaining = deadline - _now()
            if remaining <= 0:
                break
            await _sleep(min(POLL_INTERVAL_SECONDS, remaining))
            payload = await self.poll(job_type, job_id)
        return job_envelope(job_type, job_id, payload)

    async def run_job(
        self, job_type: JobType, body: dict[str, Any], max_wait_seconds: float
    ) -> dict[str, Any]:
        # The budget covers the submit too, so a slow submit does not stretch the tool call.
        started = _now()
        submitted = await self.submit(job_type, body)
        job_id = str(submitted["job_id"])
        remaining = max(0.0, max_wait_seconds - (_now() - started))
        return await self.wait(job_type, job_id, remaining, last=submitted)

    async def usage(self, days: int) -> dict[str, Any]:
        response = await self._request("GET", USAGE_PATH, params={"days": days})
        raise_for_response(response)
        data: dict[str, Any] = response.json()
        return data
