"""Hotel room rates on a booking site, and Google Hotels' price per booking site."""

from enum import Enum
from typing import Annotated, Any

from arcade_mcp_server import Context, tool
from arcade_mcp_server.exceptions import RetryableToolError

from scrapeguys.client import JobType, clamp_wait, drop_none
from scrapeguys.tools._common import SCRAPE_METADATA, SECRETS, client_for


class Ota(str, Enum):
    """The booking site (online travel agency) to price on."""

    AGODA = "agoda"
    BOOKING = "booking"
    MAKEMYTRIP = "makemytrip"
    EXPEDIA = "expedia"
    GOIBIBO = "goibibo"
    CLEARTRIP = "cleartrip"


HotelName = Annotated[
    str | None,
    "The hotel's name, e.g. 'The Taj Mahal Palace'. Needs city too, unless place_id or "
    "ota_hotel_id is given",
]
City = Annotated[str | None, "The hotel's city, e.g. 'Mumbai'. Sent with hotel_name"]
PlaceId = Annotated[
    str | None,
    "Google Place ID of the hotel: the precise way to name it, used instead of hotel_name + city",
]
CheckIn = Annotated[str, "Check-in date, YYYY-MM-DD, today to one year ahead"]
CheckOut = Annotated[str, "Check-out date, YYYY-MM-DD, after check_in, at most 30 nights later"]
Adults = Annotated[int, "Adults in the whole party across all rooms, 1-10 (default 2)"]
ChildrenAges = Annotated[
    list[int] | None,
    "One age (0-17) per child, e.g. [6, 9]. Never a bare count. Goibibo cannot price children",
]
MaxWait = Annotated[
    int,
    "Seconds to wait for the result, 0-25 (default 25). If the job is still running you get "
    "a job_id for get_job_result",
]
JobResult = Annotated[dict[str, Any], "The finished job, or the job_id to collect it with"]


def _ota_body(
    ota: Ota,
    hotel_name: str | None,
    city: str | None,
    place_id: str | None,
    ota_hotel_id: str | None,
    check_in: str,
    check_out: str,
    adults: int,
    rooms: int,
    children_ages: list[int] | None,
    currency: str | None,
) -> dict[str, Any]:
    if not (place_id or ota_hotel_id or (hotel_name and city)):
        raise RetryableToolError(
            "Name the hotel: hotel_name with city, a place_id, or an ota_hotel_id.",
            additional_prompt_content=(
                "Call again with hotel_name and city (e.g. 'The Taj Mahal Palace', 'Mumbai'), "
                "or with the hotel's Google place_id."
            ),
        )
    return drop_none(
        {
            "ota": Ota(ota).value,
            "hotel_name": hotel_name,
            "city": city,
            "place_id": place_id,
            "ota_hotel_id": ota_hotel_id,
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "rooms": rooms,
            "children_ages": children_ages or None,
            "currency": currency.upper() if currency else None,
        }
    )


@tool(requires_secrets=SECRETS, metadata=SCRAPE_METADATA)
async def get_hotel_rates(
    context: Context,
    ota: Annotated[
        Ota,
        "Booking site to price on: agoda, booking (Booking.com), makemytrip, expedia, "
        "goibibo or cleartrip",
    ],
    check_in: CheckIn,
    check_out: CheckOut,
    hotel_name: HotelName = None,
    city: City = None,
    place_id: PlaceId = None,
    ota_hotel_id: Annotated[
        str | None, "The booking site's own property id; skips name matching"
    ] = None,
    adults: Adults = 2,
    rooms: Annotated[int, "Rooms, 1-8, at most one per adult (default 1)"] = 1,
    children_ages: ChildrenAges = None,
    currency: Annotated[
        str | None,
        "3-letter ISO code (default INR). Booking.com takes INR, USD, GBP, EUR or AED; "
        "MakeMyTrip, Goibibo and Cleartrip INR only",
    ] = None,
    max_wait_seconds: MaxWait = 25,
) -> JobResult:
    """Get live room rates for ONE hotel on ONE booking site for ONE stay.

    Returns every room type and rate plan the site shows publicly, with meal plan,
    cancellation terms, tax status, price basis and currency, so rates can be compared
    like-for-like. The answer names the property the site priced (read it to confirm the
    match). A sold-out stay or a hotel the site does not list is an answer (outcome 'no_data').
    Use get_cheapest_room when only the cheapest room is needed, and
    compare_google_hotel_prices to see every site's price at once.
    """
    body = _ota_body(
        ota,
        hotel_name,
        city,
        place_id,
        ota_hotel_id,
        check_in,
        check_out,
        adults,
        rooms,
        children_ages,
        currency,
    )
    async with client_for(context) as client:
        return await client.run_job(JobType.HOTEL_RATES, body, clamp_wait(max_wait_seconds))


@tool(requires_secrets=SECRETS, metadata=SCRAPE_METADATA)
async def get_cheapest_room(
    context: Context,
    check_in: CheckIn,
    check_out: CheckOut,
    ota: Annotated[
        Ota,
        "Booking site to price on: agoda (default), booking (Booking.com), makemytrip, "
        "expedia, goibibo or cleartrip",
    ] = Ota.AGODA,
    hotel_name: HotelName = None,
    city: City = None,
    place_id: PlaceId = None,
    ota_hotel_id: Annotated[
        str | None, "The booking site's own property id; skips name matching"
    ] = None,
    adults: Adults = 2,
    rooms: Annotated[int, "Rooms, 1-8, at most one per adult (default 1)"] = 1,
    children_ages: ChildrenAges = None,
    currency: Annotated[str | None, "3-letter ISO code (default INR)"] = None,
    max_wait_seconds: MaxWait = 25,
) -> JobResult:
    """Get the cheapest room that fits the party at ONE hotel on ONE booking site.

    Returns the room's name, its all-in price with taxes and fees, meal plan and whether it is
    refundable, in job.cheapest_room. The price is for one room for one night: multiply by
    rooms and nights for the stay. When cheapest_room is null, job.reason says why (for
    example sold out). Use get_hotel_rates for every room and rate plan.
    """
    body = _ota_body(
        ota,
        hotel_name,
        city,
        place_id,
        ota_hotel_id,
        check_in,
        check_out,
        adults,
        rooms,
        children_ages,
        currency,
    )
    async with client_for(context) as client:
        return await client.run_job(JobType.CHEAPEST_ROOM, body, clamp_wait(max_wait_seconds))


@tool(requires_secrets=SECRETS, metadata=SCRAPE_METADATA)
async def compare_google_hotel_prices(
    context: Context,
    check_in: CheckIn,
    check_out: CheckOut,
    hotel_name: Annotated[
        str | None,
        "The hotel's name, e.g. 'Rambagh Palace'. Needs city too, unless place_id is given",
    ] = None,
    city: Annotated[str | None, "The hotel's city, e.g. 'Jaipur'. Required with hotel_name"] = None,
    place_id: PlaceId = None,
    adults: Adults = 2,
    children_ages: Annotated[
        list[int] | None, "One age (0-17) per child, at most 6, e.g. [5, 9]"
    ] = None,
    max_wait_seconds: MaxWait = 25,
) -> JobResult:
    """Compare ONE hotel's price across booking sites for ONE stay, as Google Hotels shows it.

    Returns the nightly price each booking site (and the hotel's own site, when listed) offers
    on Google Hotels, with currency, tax status, room type and cancellation flags, plus the
    hotel Google matched. Name lookup is fuzzy: check the matched hotel in the result, or pass
    place_id to be exact. Use it for 'where is this hotel cheapest'; use get_hotel_rates for
    one site's full room matrix.
    """
    if not (place_id or (hotel_name and city)):
        raise RetryableToolError(
            "Name the hotel: hotel_name with city, or a place_id.",
            additional_prompt_content=(
                "Call again with hotel_name and city (e.g. 'Rambagh Palace', 'Jaipur'), or "
                "with the hotel's Google place_id."
            ),
        )
    body = drop_none(
        {
            "hotel_name": hotel_name,
            "city": city,
            "place_id": place_id,
            "check_in": check_in,
            "check_out": check_out,
            "adults": adults,
            "children_ages": children_ages or None,
        }
    )
    async with client_for(context) as client:
        return await client.run_job(JobType.GOOGLE_HOTEL_PRICES, body, clamp_wait(max_wait_seconds))
