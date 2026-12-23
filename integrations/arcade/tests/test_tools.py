"""Unit tests for the ScrapeGuys Arcade tools, against a mocked HTTP API."""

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
from scrapeguys.client import MAX_WAIT_SECONDS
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
