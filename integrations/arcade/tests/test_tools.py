"""Unit tests for the ScrapeGuys Arcade tools, against a mocked HTTP API."""

import asyncio
import time
from unittest.mock import MagicMock

import httpx
import pytest
from arcade_core import ToolCatalog
from arcade_mcp_server.exceptions import (
    NetworkTransportError,
    RetryableToolError,
    ToolExecutionError,
    UpstreamError,
    UpstreamRateLimitError,
)

import scrapeguys
from scrapeguys import (
    check_usage,
    compare_google_hotel_prices,
    get_cheapest_room,
    get_hotel_rates,
    get_job_result,
    search_flights,
)
from scrapeguys.client import (
    MAX_WAIT_SECONDS,
    MIN_CALL_SECONDS,
    JobType,
    ScrapeGuysClient,
)
from tests.conftest import JOB_ID, TEST_KEY, FakeApi

FLIGHT_SUBMIT = "/api/v1/flight-scraper/scrape/"
FLIGHT_POLL = f"/api/v1/flight-scraper/scrape/{JOB_ID}/"
OTA_SUBMIT = "/api/v1/scraper/ota-price/"
OTA_POLL = f"/api/v1/scraper/ota-price/{JOB_ID}/"
CHEAPEST_SUBMIT = "/api/v1/scraper/cheapest-room/"
CHEAPEST_POLL = f"/api/v1/scraper/cheapest-room/{JOB_ID}/"
GOOGLE_SUBMIT = "/api/v1/scraper/scrape/"
GOOGLE_POLL = f"/api/v1/scraper/scrape/{JOB_ID}/"
USAGE = "/api/v1/scraper/usage/"

ACCEPTED = {"job_id": JOB_ID, "status": "pending", "poll_url": "..."}
COMPLETED_FLIGHT = {
    "id": JOB_ID,
    "status": "completed",
    "outcome": "data",
    "failure_reason": None,
    "result": {"flights": [{"airline": "IndiGo", "price": 5321, "currency": "INR"}]},
}


# --- search_flights -----------------------------------------------------------------------


async def test_search_flights_submits_then_polls_to_completion(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 200, {"id": JOB_ID, "status": "pending"})
    api.add("GET", FLIGHT_POLL, 200, {"id": JOB_ID, "status": "processing"})
    api.add("GET", FLIGHT_POLL, 200, COMPLETED_FLIGHT)

    out = await search_flights(
        context, origin="del", destination="bom", departure_date="2027-03-15", max_stops=0
    )

    assert out["done"] is True
    assert out["job_id"] == JOB_ID
    assert out["job_type"] == "flight_search"
    assert out["status"] == "completed"
    assert out["outcome"] == "data"
    assert out["job"] == COMPLETED_FLIGHT

    submit = api.requests[0]
    assert submit.method == "POST"
    assert str(submit.url).startswith("https://api.scrapeguys.com/api/v1/")
    assert submit.headers["X-API-Key"] == TEST_KEY
    assert submit.headers["Idempotency-Key"]
    assert api.json_of(0) == {
        "origin": "DEL",
        "destination": "BOM",
        "departure_date": "2027-03-15",
        "adults": 1,
        "cabin_class": "economy",
        "max_stops": 0,
        "source": "google_flights",
    }
    assert [r.method for r in api.requests] == ["POST", "GET", "GET", "GET"]
    context.get_secret.assert_called_with("SCRAPEGUYS_API_KEY")


async def test_search_flights_sends_optional_fields(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 200, COMPLETED_FLIGHT)

    await search_flights(
        context,
        origin="BLR",
        destination="GOI",
        departure_date="2027-01-10",
        return_date="2027-01-14",
        adults=2,
        children=1,
        cabin_class="business",
        source="makemytrip",
        currency="inr",
    )

    assert api.json_of(0) == {
        "origin": "BLR",
        "destination": "GOI",
        "departure_date": "2027-01-10",
        "return_date": "2027-01-14",
        "adults": 2,
        "children": 1,
        "cabin_class": "business",
        "source": "makemytrip",
        "currency": "INR",
    }


async def test_search_still_running_returns_job_id_within_the_wait_budget(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 200, {"id": JOB_ID, "status": "processing"})

    out = await search_flights(
        context,
        origin="DEL",
        destination="BOM",
        departure_date="2027-03-15",
        max_wait_seconds=600,  # clamped to the 25-second budget
    )

    assert out["done"] is False
    assert out["job_id"] == JOB_ID
    assert out["job_type"] == "flight_search"
    assert out["status"] == "processing"
    assert "get_job_result" in out["next_step"]
    polls = [r for r in api.requests if r.method == "GET"]
    # One poll every 2 seconds for at most 25 seconds.
    assert 1 <= len(polls) <= MAX_WAIT_SECONDS // 2 + 1


async def test_zero_wait_submits_only(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)

    out = await search_flights(
        context,
        origin="DEL",
        destination="BOM",
        departure_date="2027-03-15",
        max_wait_seconds=0,
    )

    assert out == {
        "done": False,
        "job_id": JOB_ID,
        "job_type": "flight_search",
        "status": "pending",
        "next_step": out["next_step"],
    }
    assert len(api.requests) == 1


async def test_failed_job_is_returned_with_its_failure_reason(context, api: FakeApi):
    failed = {"id": JOB_ID, "status": "failed", "outcome": None, "failure_reason": "timeout"}
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 200, failed)

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is True
    assert out["status"] == "failed"
    assert out["failure_reason"] == "timeout"


# --- submit retries and errors ------------------------------------------------------------


async def test_submit_retries_a_5xx_with_the_same_idempotency_key(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 503, {"detail": "busy"})
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 200, COMPLETED_FLIGHT)

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is True
    posts = [r for r in api.requests if r.method == "POST"]
    assert len(posts) == 2
    assert posts[0].headers["Idempotency-Key"] == posts[1].headers["Idempotency-Key"]


async def test_submit_network_failure_is_retried_then_reported(context, api: FakeApi):
    api.add_error("POST", FLIGHT_SUBMIT, httpx.ConnectTimeout("timed out"))

    with pytest.raises(NetworkTransportError):
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    posts = [r for r in api.requests if r.method == "POST"]
    assert len(posts) == 3
    assert len({p.headers["Idempotency-Key"] for p in posts}) == 1


async def test_validation_error_is_retryable_with_the_api_message(context, api: FakeApi):
    api.add(
        "POST", FLIGHT_SUBMIT, 400, {"departure_date": ["departure_date cannot be in the past."]}
    )

    with pytest.raises(RetryableToolError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2020-01-01")

    assert "departure_date cannot be in the past." in str(err.value)
    assert "departure_date cannot be in the past." in err.value.additional_prompt_content
    assert len(api.requests) == 1


async def test_bad_key_is_an_auth_error_that_never_echoes_the_key(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 401, {"detail": "Invalid API key."})

    with pytest.raises(UpstreamError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    assert err.value.status_code == 401
    assert "SCRAPEGUYS_API_KEY" in str(err.value)
    assert TEST_KEY not in str(err.value)


async def test_out_of_credits_is_not_retried(context, api: FakeApi):
    api.add(
        "POST",
        OTA_SUBMIT,
        402,
        {
            "detail": "This request needs 4 credits but only 1 are available.",
            "code": "insufficient_credits",
        },
    )

    with pytest.raises(ToolExecutionError) as err:
        await get_hotel_rates(
            context,
            ota="agoda",
            hotel_name="The Taj Mahal Palace",
            city="Mumbai",
            check_in="2027-03-15",
            check_out="2027-03-16",
        )

    assert "out of credits" in str(err.value)
    assert not isinstance(err.value, RetryableToolError)
    assert len(api.requests) == 1


async def test_rate_limit_carries_retry_after(context, api: FakeApi):
    api.add(
        "POST",
        OTA_SUBMIT,
        429,
        {"detail": "Rate limit exceeded (10/min)."},
        headers={"Retry-After": "12"},
    )

    with pytest.raises(UpstreamRateLimitError) as err:
        await get_hotel_rates(
            context,
            ota="booking",
            place_id="ChIJabc",
            check_in="2027-03-15",
            check_out="2027-03-16",
        )

    assert err.value.retry_after_ms == 12_000


async def test_missing_secret_explains_how_to_get_a_key(api: FakeApi):
    ctx = MagicMock()
    ctx.get_secret = MagicMock(side_effect=ValueError("Secret SCRAPEGUYS_API_KEY not found"))

    with pytest.raises(ToolExecutionError) as err:
        await check_usage(ctx)

    assert "SCRAPEGUYS_API_KEY" in str(err.value)
    assert api.requests == []


# --- one deadline for the whole call -------------------------------------------------------


def _slow_timeout(api: FakeApi):
    """A request that uses its whole read timeout on the fake clock, then times out."""

    def rule(request: httpx.Request) -> httpx.Response:
        api.now += float(request.extensions["timeout"]["read"])
        raise httpx.ReadTimeout("timed out", request=request)

    return rule


@pytest.mark.parametrize("max_wait", [25, 5, 0])
async def test_submit_retries_stay_within_one_deadline(context, api: FakeApi, max_wait):
    api.add_rule("POST", FLIGHT_SUBMIT, _slow_timeout(api))

    with pytest.raises(ToolExecutionError) as err:
        await search_flights(
            context,
            origin="DEL",
            destination="BOM",
            departure_date="2027-03-15",
            max_wait_seconds=max_wait,
        )

    # A read timeout may come after the request reached the server: say so, and do not ask
    # for a retry, which would send a new key.
    assert err.value.can_retry is False
    assert "may have accepted" in str(err.value)

    budget = max(max_wait, MIN_CALL_SECONDS)
    # Three 20-second attempts and their sleeps would take 63 seconds; the call ends on time.
    assert api.now <= budget
    for index, started in enumerate(api.started_at):
        assert api.read_timeout(index) <= budget - started
    posts = [r for r in api.requests if r.method == "POST"]
    assert len({p.headers["Idempotency-Key"] for p in posts}) == 1


async def test_a_slow_submit_leaves_less_time_for_polling(context, api: FakeApi):
    def slow_accept(_request: httpx.Request) -> httpx.Response:
        api.now += 15
        return httpx.Response(202, json=ACCEPTED)

    api.add_rule("POST", FLIGHT_SUBMIT, slow_accept)
    api.add("GET", FLIGHT_POLL, 200, {"id": JOB_ID, "status": "processing"})

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is False
    assert api.now <= MAX_WAIT_SECONDS
    for index, started in enumerate(api.started_at):
        assert api.read_timeout(index) <= MAX_WAIT_SECONDS - started


# Real-time tests of the hard cut-off: the transports below sleep on the real clock, and
# never reach the network.


class _UnreachableHost(httpx.AsyncBaseTransport):
    """SYNs dropped: nothing is sent, and the connect timeout fires (a little late, as it
    can for real)."""

    def __init__(self) -> None:
        self.attempts = 0

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        self.attempts += 1
        await asyncio.sleep(float(request.extensions["timeout"]["connect"]) + 0.1)
        raise httpx.ConnectTimeout("connect timed out", request=request)


class _SentThenSilent(httpx.AsyncBaseTransport):
    """The request goes out, then no answer ever comes."""

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        trace = request.extensions["trace"]
        await trace("http11.send_request_headers.started", {"request": request})
        await asyncio.sleep(3600)
        raise AssertionError("cut off before this")


async def test_unreachable_host_is_a_retryable_network_error():
    transport = _UnreachableHost()
    started = time.monotonic()
    async with ScrapeGuysClient(TEST_KEY, transport=transport) as client:
        with pytest.raises(NetworkTransportError) as err:
            await client.submit(JobType.FLIGHT_SEARCH, {}, deadline=time.monotonic() + 3)

    # Nothing was sent, so this is not "may have accepted": a retry is safe.
    assert err.value.can_retry is True
    assert "may have accepted" not in str(err.value)
    assert transport.attempts == 1
    assert time.monotonic() - started < 3 + 0.5


async def test_a_request_cut_off_after_it_was_sent_may_have_been_accepted():
    started = time.monotonic()
    async with ScrapeGuysClient(TEST_KEY, transport=_SentThenSilent()) as client:
        with pytest.raises(ToolExecutionError) as err:
            await client.submit(JobType.FLIGHT_SEARCH, {}, deadline=time.monotonic() + 1)

    assert err.value.can_retry is False
    assert "may have accepted" in str(err.value)
    assert time.monotonic() - started < 1 + 0.5


# --- 409: the first copy of the request is still being created ----------------------------


async def test_submit_conflict_is_retried_with_the_same_key(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 409, {"detail": "in progress"}, headers={"Retry-After": "1"})
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 200, COMPLETED_FLIGHT)

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is True
    posts = [r for r in api.requests if r.method == "POST"]
    assert len(posts) == 2
    assert posts[0].headers["Idempotency-Key"] == posts[1].headers["Idempotency-Key"]


async def test_lasting_conflict_is_not_retryable_and_says_not_to_resubmit(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 409, {"detail": "in progress"}, headers={"Retry-After": "1"})

    with pytest.raises(ToolExecutionError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    assert not isinstance(err.value, RetryableToolError)
    assert err.value.can_retry is False
    message = str(err.value)
    assert "Do not resubmit" in message
    assert "recent jobs" in message
    assert "check_usage" in message
    posts = [r for r in api.requests if r.method == "POST"]
    # Retried past the three attempts a 5xx gets, always with the same key, within the budget.
    assert len(posts) > 3
    assert len({p.headers["Idempotency-Key"] for p in posts}) == 1
    assert api.now <= MAX_WAIT_SECONDS


@pytest.mark.parametrize("then", ["timeout", "503"])
async def test_conflict_stays_non_retryable_after_a_later_error(context, api: FakeApi, then):
    api.add("POST", FLIGHT_SUBMIT, 409, {"detail": "in progress"}, headers={"Retry-After": "1"})
    if then == "timeout":
        api.add_rule("POST", FLIGHT_SUBMIT, _slow_timeout(api))
    else:
        api.add("POST", FLIGHT_SUBMIT, 503, {"detail": "busy"})

    with pytest.raises(ToolExecutionError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    assert err.value.can_retry is False
    assert "Do not resubmit" in str(err.value)
    posts = [r for r in api.requests if r.method == "POST"]
    assert len(posts) >= 2
    assert len({p.headers["Idempotency-Key"] for p in posts}) == 1


async def test_a_read_timeout_then_a_503_still_says_it_may_have_been_accepted(
    context, api: FakeApi
):
    api.add_error("POST", FLIGHT_SUBMIT, httpx.ReadTimeout("timed out"))
    api.add("POST", FLIGHT_SUBMIT, 503, {"detail": "busy"})

    with pytest.raises(ToolExecutionError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    assert err.value.can_retry is False
    assert "may have accepted" in str(err.value)
    assert "check_usage" in str(err.value)
    assert len(api.requests) == 3


async def test_accepted_submit_with_an_unreadable_body(context, api: FakeApi):
    def html(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(202, text="<html>accepted</html>")

    api.add_rule("POST", FLIGHT_SUBMIT, html)

    with pytest.raises(UpstreamError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    assert err.value.can_retry is False
    assert "may have been accepted" in str(err.value)
    assert len(api.requests) == 1


# --- a failed status check after an accepted submit keeps the job_id -----------------------


async def test_poll_5xx_is_retried(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 502, {"detail": "Bad gateway"})
    api.add("GET", FLIGHT_POLL, 200, COMPLETED_FLIGHT)

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is True
    assert out["job"] == COMPLETED_FLIGHT
    assert [r.method for r in api.requests] == ["POST", "GET", "GET"]


@pytest.mark.parametrize("status", [502, 503, 429])
async def test_lasting_poll_error_returns_the_job_id(context, api: FakeApi, status):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, status, {"detail": "unavailable"})

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is False
    assert out["job_id"] == JOB_ID
    assert out["job_type"] == "flight_search"
    assert out["status"] == "pending"  # the submit's answer, the last status read
    assert "get_job_result" in out["next_step"]
    assert f"HTTP {status}" in out["note"]
    assert api.now <= MAX_WAIT_SECONDS
    assert len([r for r in api.requests if r.method == "POST"]) == 1


async def test_poll_timeout_returns_the_job_id(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add_rule("GET", FLIGHT_POLL, _slow_timeout(api))

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is False
    assert out["job_id"] == JOB_ID
    assert "ReadTimeout" in out["note"]
    assert api.now <= MAX_WAIT_SECONDS
    for index, started in enumerate(api.started_at):
        assert api.read_timeout(index) <= MAX_WAIT_SECONDS - started


async def test_undecodable_poll_answer_keeps_the_job_id(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add_error("GET", FLIGHT_POLL, httpx.DecodingError("bad gzip"))

    out = await search_flights(
        context, origin="DEL", destination="BOM", departure_date="2027-03-15"
    )

    assert out["done"] is False
    assert out["job_id"] == JOB_ID
    assert "HTTP 502" in out["note"]


async def test_poll_404_names_the_job_id(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 404, {"detail": "Job not found."})

    with pytest.raises(UpstreamError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    assert err.value.status_code == 404
    assert JOB_ID in str(err.value)
    assert "flight_search" in str(err.value)
    assert len([r for r in api.requests if r.method == "GET"]) == 1


async def test_poll_401_names_the_job_id(context, api: FakeApi):
    api.add("POST", FLIGHT_SUBMIT, 202, ACCEPTED)
    api.add("GET", FLIGHT_POLL, 401, {"detail": "Invalid API key."})

    with pytest.raises(UpstreamError) as err:
        await search_flights(context, origin="DEL", destination="BOM", departure_date="2027-03-15")

    assert err.value.status_code == 401
    assert JOB_ID in str(err.value)
    assert TEST_KEY not in str(err.value)


async def test_get_job_result_check_failure_is_reported_not_raised(context, api: FakeApi):
    api.add("GET", OTA_POLL, 503, {"detail": "unavailable"})

    out = await get_job_result(context, job_id=JOB_ID, job_type="hotel_rates", max_wait_seconds=0)

    assert out["done"] is False
    assert out["status"] == "unknown"
    assert "HTTP 503" in out["note"]
    assert len(api.requests) == 1


# --- hotels --------------------------------------------------------------------------------


async def test_get_hotel_rates_body_and_endpoint(context, api: FakeApi):
    done = {"id": JOB_ID, "status": "completed", "outcome": "data", "result": {"room_types": []}}
    api.add("POST", OTA_SUBMIT, 202, ACCEPTED)
    api.add("GET", OTA_POLL, 200, done)

    out = await get_hotel_rates(
        context,
        ota="booking",
        hotel_name="The Taj Mahal Palace",
        city="Mumbai",
        check_in="2027-03-15",
        check_out="2027-03-17",
        adults=3,
        rooms=2,
        children_ages=[6],
        currency="usd",
    )

    assert out["done"] is True
    assert out["job_type"] == "hotel_rates"
    assert api.json_of(0) == {
        "ota": "booking",
        "hotel_name": "The Taj Mahal Palace",
        "city": "Mumbai",
        "check_in": "2027-03-15",
        "check_out": "2027-03-17",
        "adults": 3,
        "rooms": 2,
        "children_ages": [6],
        "currency": "USD",
    }


async def test_hotel_tools_need_a_way_to_name_the_hotel(context, api: FakeApi):
    with pytest.raises(RetryableToolError):
        await get_hotel_rates(
            context,
            ota="agoda",
            hotel_name="Rambagh Palace",
            check_in="2027-03-15",
            check_out="2027-03-16",
        )
    with pytest.raises(RetryableToolError):
        await get_cheapest_room(context, check_in="2027-03-15", check_out="2027-03-16")
    with pytest.raises(RetryableToolError):
        await compare_google_hotel_prices(
            context, hotel_name="Rambagh Palace", check_in="2027-03-15", check_out="2027-03-16"
        )
    assert api.requests == []


async def test_get_cheapest_room_defaults_to_agoda(context, api: FakeApi):
    done = {
        "id": JOB_ID,
        "status": "completed",
        "outcome": "data",
        "cheapest_room": {"room_name": "Luxury Room", "price": 24190.0, "currency": "INR"},
    }
    api.add("POST", CHEAPEST_SUBMIT, 202, ACCEPTED)
    api.add("GET", CHEAPEST_POLL, 200, done)

    out = await get_cheapest_room(
        context,
        hotel_name="The Taj Mahal Palace",
        city="Mumbai",
        check_in="2027-03-15",
        check_out="2027-03-16",
    )

    assert out["job"]["cheapest_room"]["room_name"] == "Luxury Room"
    assert out["job_type"] == "cheapest_room"
    assert api.json_of(0)["ota"] == "agoda"
    assert api.json_of(0)["adults"] == 2


async def test_compare_google_hotel_prices_by_place_id(context, api: FakeApi):
    done = {
        "id": JOB_ID,
        "status": "completed",
        "outcome": "data",
        "result": {"pricing": [{"source": "Booking.com", "price": 30100}]},
    }
    api.add("POST", GOOGLE_SUBMIT, 202, ACCEPTED)
    api.add("GET", GOOGLE_POLL, 200, done)

    out = await compare_google_hotel_prices(
        context,
        place_id="ChIJxQqXeB-0bTkRHId_W2Lvng4",
        check_in="2027-03-15",
        check_out="2027-03-16",
        children_ages=[5, 9],
    )

    assert out["job_type"] == "google_hotel_prices"
    assert out["job"]["result"]["pricing"][0]["source"] == "Booking.com"
    assert api.json_of(0) == {
        "place_id": "ChIJxQqXeB-0bTkRHId_W2Lvng4",
        "check_in": "2027-03-15",
        "check_out": "2027-03-16",
        "adults": 2,
        "children_ages": [5, 9],
    }


# --- get_job_result and check_usage -------------------------------------------------------


async def test_get_job_result_polls_the_endpoint_of_its_job_type(context, api: FakeApi):
    done = {
        "id": JOB_ID,
        "status": "completed",
        "outcome": "no_data",
        "cheapest_room": None,
        "reason": "sold_out",
    }
    api.add("GET", CHEAPEST_POLL, 200, done)

    out = await get_job_result(context, job_id=JOB_ID.upper(), job_type="cheapest_room")

    assert out["done"] is True
    assert out["outcome"] == "no_data"
    assert [r.method for r in api.requests] == ["GET"]
    assert api.requests[0].url.path == CHEAPEST_POLL


async def test_get_job_result_still_running(context, api: FakeApi):
    api.add("GET", OTA_POLL, 200, {"id": JOB_ID, "status": "processing"})

    out = await get_job_result(context, job_id=JOB_ID, job_type="hotel_rates", max_wait_seconds=4)

    assert out["done"] is False
    assert out["job_type"] == "hotel_rates"
    assert len(api.requests) == 3  # at once, then every 2 seconds for 4 seconds


async def test_get_job_result_refuses_a_malformed_id(context, api: FakeApi):
    with pytest.raises(RetryableToolError):
        await get_job_result(context, job_id="../usage", job_type="flight_search")
    assert api.requests == []


async def test_get_job_result_unknown_job(context, api: FakeApi):
    api.add("GET", GOOGLE_POLL, 404, {"detail": "Job not found."})

    with pytest.raises(UpstreamError) as err:
        await get_job_result(context, job_id=JOB_ID, job_type="google_hotel_prices")

    assert err.value.status_code == 404


async def test_check_usage_with_an_unreadable_answer(context, api: FakeApi):
    def html(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, text="<html>oops</html>")

    api.add_rule("GET", USAGE, html)

    with pytest.raises(UpstreamError) as err:
        await check_usage(context)

    assert err.value.status_code == 502


async def test_check_usage_clamps_days(context, api: FakeApi):
    usage = {
        "client": "Example",
        "credits": {"plan": "hobby", "available": 15994},
        "limits": {"rate_limit_per_minute": 10},
        "usage": [],
    }
    api.add("GET", USAGE, 200, usage)

    out = await check_usage(context, days=365)

    assert out == usage
    assert api.requests[0].url.params["days"] == "90"


# --- the catalog ----------------------------------------------------------------------------


def test_catalog_lists_every_tool_with_its_secret():
    catalog = ToolCatalog()
    catalog.add_module(scrapeguys)
    names = {tool.definition.name for tool in catalog}
    assert names == {
        "SearchFlights",
        "GetHotelRates",
        "GetCheapestRoom",
        "CompareGoogleHotelPrices",
        "CheckUsage",
        "GetJobResult",
    }
    for tool in catalog:
        secrets = [s.key for s in tool.definition.requirements.secrets]
        assert secrets == ["SCRAPEGUYS_API_KEY"]


def test_public_wording():
    catalog = ToolCatalog()
    catalog.add_module(scrapeguys)
    text = " ".join(
        [t.definition.description for t in catalog]
        + [p.description or "" for t in catalog for p in t.definition.input.parameters]
    ).lower()
    for word in ("loyalty", "member", "genius", "signed-in"):
        assert word not in text
