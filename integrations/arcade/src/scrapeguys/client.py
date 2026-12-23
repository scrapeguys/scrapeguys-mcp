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
# A request's normal timeouts. Inside a tool call each request gets at most the time left
# before the call's deadline, whichever is shorter.
REQUEST_TIMEOUT_SECONDS = 20.0
CONNECT_TIMEOUT_SECONDS = 10.0
REQUEST_TIMEOUT = httpx.Timeout(REQUEST_TIMEOUT_SECONDS, connect=CONNECT_TIMEOUT_SECONDS)
# A tool call ends by max(max_wait_seconds, MIN_CALL_SECONDS) after it starts: the submit, its
# retries, the sleeps and the polls all share that one deadline. The floor gives a call that
# asked for no wait (max_wait_seconds=0) time to submit.
MIN_CALL_SECONDS = 10.0
# No request (a submit retry or a poll) is started with less time than this left.
MIN_REQUEST_SECONDS = 1.0
# The hard cut-off of a request comes this long after its httpx timeouts, so that httpx's own
# timeout (which says whether the connection was ever made) fires first when it can. A call
# can end at most this long after its deadline.
CUTOFF_GRACE_SECONDS = 0.25
# A submit is retried with the same Idempotency-Key, so a retry never creates a second job:
# up to this many attempts after a network error or a 5xx, and for as long as the deadline
# allows after a 409 (the first copy of the request is still being created).
SUBMIT_ATTEMPTS = 3
# The longest a submit waits between two attempts after a 409, whatever Retry-After says.
MAX_CONFLICT_DELAY_SECONDS = 5.0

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


def _is_transient(status: int) -> bool:
    """A status worth asking again about: the rate limit, or a server-side failure."""
    return status == 429 or status >= 500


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


def raise_for_poll(response: httpx.Response, job_type: JobType, job_id: str) -> None:
    """Refusals of a status check that asking again will not fix. Each names the job, which
    was submitted (and may be billed) whatever the check says."""
    if response.is_success or _is_transient(response.status_code):
        return
    status = response.status_code
    detail = _detail(response)
    if status == 401:
        raise UpstreamError(
            f"ScrapeGuys did not accept the API key while checking job {job_id} "
            f"(job_type '{job_type.value}'). Check the {API_KEY_SECRET} secret, then collect "
            "the job with get_job_result; do not submit the search again.",
            status_code=401,
        )
    if status == 403:
        raise UpstreamError(
            f"ScrapeGuys refused access to job {job_id} (job_type '{job_type.value}'): {detail}",
            status_code=403,
        )
    if status == 404:
        raise UpstreamError(
            f"ScrapeGuys has no job {job_id} with job_type '{job_type.value}' on this account. "
            "Check that job_type matches the tool that started the job.",
            status_code=404,
        )
    raise UpstreamError(
        f"ScrapeGuys refused the status check of job {job_id} (job_type "
        f"'{job_type.value}'), HTTP {status}: {detail}",
        status_code=status,
    )


def _transport_error(exc: httpx.TransportError) -> NetworkTransportError:
    if isinstance(exc, httpx.TimeoutException):
        kind = ErrorKind.NETWORK_TRANSPORT_RUNTIME_TIMEOUT
    elif isinstance(exc, httpx.ConnectError):
        kind = ErrorKind.NETWORK_TRANSPORT_RUNTIME_UNREACHABLE
    else:
        kind = ErrorKind.NETWORK_TRANSPORT_RUNTIME_UNMAPPED
    return NetworkTransportError(f"Could not reach ScrapeGuys ({type(exc).__name__}).", kind=kind)


def _out_of_time() -> NetworkTransportError:
    return NetworkTransportError(
        "ScrapeGuys did not answer before the tool call's deadline.",
        kind=ErrorKind.NETWORK_TRANSPORT_RUNTIME_TIMEOUT,
    )


def _undecodable() -> UpstreamError:
    return UpstreamError("ScrapeGuys sent an answer that could not be decoded.", status_code=502)


def _may_have_been_sent(exc: Exception) -> bool:
    """Could the request behind this error have reached ScrapeGuys? Not when the connection
    was never made, the deadline passed before it started, or it was cut off before it
    started going out (``_request`` leaves no cause then); otherwise it could have."""
    cause = exc.__cause__
    if cause is None:
        return False
    return not isinstance(cause, httpx.ConnectError | httpx.ConnectTimeout | httpx.PoolTimeout)


# Neither error below is retryable: a tool retry would send a new Idempotency-Key, and the
# request that holds the old one may have created (and billed) a job, or may still create one.
def _still_being_created() -> ToolExecutionError:
    return ToolExecutionError(
        "ScrapeGuys is still creating a job for a request with these parameters (an earlier "
        "copy of this same request), so this one was not submitted again. Do not resubmit: "
        "wait a minute, then look for the job in the account's recent jobs on the dashboard "
        "or check its usage (check_usage) before searching again."
    )


def _maybe_accepted(what: str) -> ToolExecutionError:
    return ToolExecutionError(
        f"ScrapeGuys may have accepted this search: {what}. Do not resubmit yet: check the "
        "account's recent jobs on the dashboard, or its usage (check_usage), before searching "
        "again, or the search may be run and billed twice."
    )


def _failed_check(exc: Exception) -> str:
    """A short description of a status check that failed, for the still-running answer."""
    if isinstance(exc, UpstreamError):
        return f"HTTP {exc.status_code}"
    if isinstance(exc, NetworkTransportError):
        return exc.message.rstrip(".")
    return type(exc).__name__


def job_envelope(
    job_type: JobType,
    job_id: str,
    payload: dict[str, Any] | None,
    *,
    failed_check: str | None = None,
) -> dict[str, Any]:
    """What a tool returns: the finished job, or the job_id to collect it with later.
    ``payload`` is None when no status was read; ``failed_check`` says why the last check
    failed, if it did."""
    status = "unknown" if payload is None else payload.get("status") or "pending"
    if payload is not None and status in TERMINAL_STATUSES:
        return {
            "done": True,
            "job_id": job_id,
            "job_type": job_type.value,
            "status": status,
            "outcome": payload.get("outcome"),
            "failure_reason": payload.get("failure_reason"),
            "job": payload,
        }
    envelope: dict[str, Any] = {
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
    if failed_check:
        envelope["note"] = (
            f"The last status check failed ({failed_check}), so 'status' is the last one "
            "ScrapeGuys reported (or 'unknown' if none was read). The job was accepted and "
            "is not lost: collect it with get_job_result in a moment, and do not submit the "
            "search again."
        )
    return envelope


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

    async def _request(
        self, method: str, path: str, *, deadline: float | None = None, **kwargs: Any
    ) -> httpx.Response:
        """One HTTP request. With a ``deadline``, its timeout is the normal one or the time
        left before the deadline, whichever is shorter, and it is cut off at the deadline."""
        if deadline is None:
            try:
                return await self._http.request(method, path, **kwargs)
            except httpx.TransportError as exc:
                raise _transport_error(exc) from exc
            except httpx.DecodingError as exc:
                raise _undecodable() from exc
        remaining = deadline - _now()
        if remaining <= 0:
            raise _out_of_time()
        timeout = httpx.Timeout(
            min(REQUEST_TIMEOUT_SECONDS, remaining),
            connect=min(CONNECT_TIMEOUT_SECONDS, remaining),
        )
        # Whether the request started going out, from httpx's trace events: a cut-off before
        # that means ScrapeGuys never saw it.
        sending = False

        async def trace(event_name: str, info: dict[str, Any]) -> None:
            nonlocal sending
            if ".send_request" in event_name:
                sending = True

        extensions = {**kwargs.pop("extensions", {}), "trace": trace}
        try:
            # httpx's timeouts apply per phase (connect, write, read); wait_for caps the total.
            return await asyncio.wait_for(
                self._http.request(method, path, timeout=timeout, extensions=extensions, **kwargs),
                timeout=remaining + CUTOFF_GRACE_SECONDS,
            )
        except httpx.TransportError as exc:
            raise _transport_error(exc) from exc
        except httpx.DecodingError as exc:
            raise _undecodable() from exc
        except asyncio.TimeoutError as exc:
            if sending:
                raise _out_of_time() from exc  # it may have reached ScrapeGuys
            raise _out_of_time() from None  # it never went out

    async def submit(
        self, job_type: JobType, body: dict[str, Any], *, deadline: float | None = None
    ) -> dict[str, Any]:
        """Submit one job, by ``deadline`` (default: MIN_CALL_SECONDS from now).

        Every attempt sends the same Idempotency-Key, so the job is created (and billed) at
        most once. A network error or a 5xx gets up to SUBMIT_ATTEMPTS attempts; a 409 (the
        first copy of this request is still being created) is retried until the deadline.
        Nothing is retried once less than MIN_REQUEST_SECONDS would be left for the attempt.
        Once a 409 was seen, or an attempt may have reached ScrapeGuys without an answer, the
        submit ends in a non-retryable error that says not to resubmit: a job may exist."""
        if deadline is None:
            deadline = _now() + MIN_CALL_SECONDS
        headers = {"Idempotency-Key": str(uuid.uuid4())}
        path = SUBMIT_PATHS[job_type]
        failures = 0
        last_error: Exception | None = None
        # Both stay set once seen: after a 409, or an attempt that may have reached the server,
        # a job may exist under this key, so the submit must not end in a retryable error.
        conflict = False
        maybe_sent = False
        delay = 0.0
        while True:
            if last_error is not None:
                if deadline - _now() - delay < MIN_REQUEST_SECONDS:
                    break
                await _sleep(delay)
            try:
                response = await self._request(
                    "POST", path, deadline=deadline, json=body, headers=headers
                )
            except (NetworkTransportError, UpstreamError) as exc:
                # No answer, or one that could not be decoded.
                last_error = exc
                maybe_sent = (
                    maybe_sent or isinstance(exc, UpstreamError) or _may_have_been_sent(exc)
                )
                failures += 1
                if failures >= SUBMIT_ATTEMPTS:
                    break
                delay = float(failures)
                continue
            if response.status_code == 409:
                last_error, conflict = UpstreamError(_detail(response), status_code=409), True
                delay = min(_retry_after_ms(response, 1) / 1000, MAX_CONFLICT_DELAY_SECONDS)
                continue
            if response.status_code >= 500:
                last_error = UpstreamError(
                    f"ScrapeGuys answered HTTP {response.status_code}: {_detail(response)}",
                    status_code=response.status_code,
                )
                failures += 1
                if failures >= SUBMIT_ATTEMPTS:
                    break
                delay = float(failures)
                continue
            if not response.is_success and (conflict or maybe_sent):
                # An earlier attempt may have created the job; this refusal does not say
                # it did not.
                break
            raise_for_response(response)
            try:
                data = response.json()
            except ValueError:
                data = None
            if not isinstance(data, dict) or not data.get("job_id"):
                error = UpstreamError(
                    "ScrapeGuys accepted the request but its answer had no readable job_id, "
                    "so the search may have been accepted. Do not resubmit yet: check the "
                    "account's recent jobs on the dashboard, or its usage (check_usage), before "
                    "searching again.",
                    status_code=502,
                )
                error.can_retry = False  # a retry would send a new key, and may bill twice
                raise error
            return data
        if conflict:
            raise _still_being_created() from last_error
        if maybe_sent:
            raise _maybe_accepted(
                "an attempt to submit it got no answer (or one that could not be read), and "
                "it may have reached ScrapeGuys before the connection failed"
            ) from last_error
        if last_error is None:  # the deadline had already passed
            raise _out_of_time()
        raise last_error

    async def poll(
        self, job_type: JobType, job_id: str, *, deadline: float | None = None
    ) -> dict[str, Any]:
        """One status check. A 429, a 5xx or an unreadable answer raises an error that
        asking again may fix; any other refusal raises one that names the job."""
        response = await self._request("GET", poll_path(job_type, job_id), deadline=deadline)
        raise_for_poll(response, job_type, job_id)
        raise_for_response(response)
        try:
            data = response.json()
        except ValueError:
            data = None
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
        started: float | None = None,
        deadline: float | None = None,
    ) -> dict[str, Any]:
        """Poll until the job is finished or the wait budget is spent.

        Polls start until ``max_wait_seconds`` after ``started`` (default: now); every request
        ends by ``deadline`` (default: max(max_wait_seconds, MIN_CALL_SECONDS) after
        ``started``). A check that fails with a network error, a timeout, a 429 or a 5xx is
        retried within that time; if the last one failed, the job is returned as still
        running, with its job_id and a note, so it can be collected later. Any other refusal
        raises an error that names the job."""
        start = _now() if started is None else started
        polls_until = start + max_wait_seconds
        if deadline is None:
            deadline = start + max(max_wait_seconds, MIN_CALL_SECONDS)
        payload = last
        failed_check: str | None = None
        delay = POLL_INTERVAL_SECONDS
        first = poll_first
        while True:
            if not first:
                if payload is not None and payload.get("status") in TERMINAL_STATUSES:
                    break
                remaining = polls_until - _now()
                if remaining <= 0 or (delay > POLL_INTERVAL_SECONDS and delay >= remaining):
                    break  # out of time, or rate-limited past the end of the wait
                await _sleep(min(delay, remaining))
                if deadline - _now() < MIN_REQUEST_SECONDS:
                    break
            first = False
            try:
                payload = await self.poll(job_type, job_id, deadline=deadline)
            except (NetworkTransportError, UpstreamError) as exc:
                if isinstance(exc, UpstreamError) and not _is_transient(exc.status_code or 0):
                    raise
                failed_check = _failed_check(exc)
                delay = POLL_INTERVAL_SECONDS
                if isinstance(exc, UpstreamRateLimitError) and exc.retry_after_ms:
                    delay = max(delay, exc.retry_after_ms / 1000)
                continue
            failed_check = None
            delay = POLL_INTERVAL_SECONDS
        return job_envelope(job_type, job_id, payload, failed_check=failed_check)

    async def run_job(
        self, job_type: JobType, body: dict[str, Any], max_wait_seconds: float
    ) -> dict[str, Any]:
        # One deadline covers the submit, its retries, the sleeps and the polls, so a slow or
        # retried submit does not stretch the tool call past max(max_wait_seconds,
        # MIN_CALL_SECONDS); the time the submit takes comes out of the polling time.
        started = _now()
        deadline = started + max(max_wait_seconds, MIN_CALL_SECONDS)
        submitted = await self.submit(job_type, body, deadline=deadline)
        job_id = str(submitted["job_id"])
        return await self.wait(
            job_type, job_id, max_wait_seconds, last=submitted, started=started, deadline=deadline
        )

    async def usage(self, days: int) -> dict[str, Any]:
        response = await self._request("GET", USAGE_PATH, params={"days": days})
        raise_for_response(response)
        try:
            data = response.json()
        except ValueError:
            data = None
        if not isinstance(data, dict):
            raise UpstreamError("ScrapeGuys returned an unexpected usage answer.", status_code=502)
        return data
