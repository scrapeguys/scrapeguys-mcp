"""Flight fares by route and date."""

from enum import Enum
from typing import Annotated, Any

from arcade_mcp_server import Context, tool

from scrapeguys.client import JobType, clamp_wait, drop_none
from scrapeguys.tools._common import SCRAPE_METADATA, SECRETS, client_for


class FlightSource(str, Enum):
    """Where the fares are read from."""

    GOOGLE_FLIGHTS = "google_flights"
    MAKEMYTRIP = "makemytrip"
    CLEARTRIP = "cleartrip"
    PAYTM = "paytm"
    IXIGO = "ixigo"
    GOIBIBO = "goibibo"


class CabinClass(str, Enum):
    ECONOMY = "economy"
    PREMIUM_ECONOMY = "premium_economy"
    BUSINESS = "business"
    FIRST = "first"


@tool(requires_secrets=SECRETS, metadata=SCRAPE_METADATA)
async def search_flights(
    context: Context,
    origin: Annotated[str, "Origin IATA airport code, e.g. 'DEL', or a metro code such as 'NYC'"],
    destination: Annotated[
        str, "Destination IATA airport or metro code, e.g. 'BOM'. Must differ from origin"
    ],
    departure_date: Annotated[str, "Departure date, YYYY-MM-DD, not in the past"],
    return_date: Annotated[
        str | None, "Return date, YYYY-MM-DD, on or after departure_date. Omit for one-way"
    ] = None,
    adults: Annotated[int, "Adult passengers, 1-9. Adults plus children total at most 9"] = 1,
    children: Annotated[int, "Child passengers, 0-8"] = 0,
    cabin_class: Annotated[CabinClass, "Cabin class"] = CabinClass.ECONOMY,
    max_stops: Annotated[
        int | None, "Most stops per direction, 0-3. 0 means nonstop only; omit for no limit"
    ] = None,
    source: Annotated[
        FlightSource,
        "Where to read fares: google_flights (default), or the Indian travel sites "
        "makemytrip, cleartrip, paytm, ixigo or goibibo. Each source has its own answer shape",
    ] = FlightSource.GOOGLE_FLIGHTS,
    region: Annotated[
        str | None,
        "Google Flights only: the market to price, one of in, us, gb, eu, ae, ca, au, th, my, "
        "id, sg (default in). The Indian travel sites price India only",
    ] = None,
    currency: Annotated[
        str | None, "3-letter ISO currency code, e.g. 'INR' or 'USD'. Defaults to the market's"
    ] = None,
    max_wait_seconds: Annotated[
        int,
        "Seconds to wait for the result, 0-25 (default 25). If the search is still running "
        "you get a job_id for get_job_result",
    ] = 25,
) -> Annotated[dict[str, Any], "The finished search job, or the job_id to collect it with"]:
    """Search live flight fares on a route for one departure date (and optional return date).

    Returns every itinerary the source lists with its price, airline, flight numbers, times and
    stops. Each call is one billable search; a search that finds no flights is still an answer
    (outcome 'no_data'). When done is false the search is still running: call get_job_result
    with the returned job_id and job_type instead of searching again.
    """
    body = drop_none(
        {
            "origin": origin.strip().upper(),
            "destination": destination.strip().upper(),
            "departure_date": departure_date,
            "return_date": return_date,
            "adults": adults,
            "children": children or None,
            "cabin_class": CabinClass(cabin_class).value,
            "max_stops": max_stops,
            "source": FlightSource(source).value,
            "region": region.lower() if region else None,
            "currency": currency.upper() if currency else None,
        }
    )
    async with client_for(context) as client:
        return await client.run_job(JobType.FLIGHT_SEARCH, body, clamp_wait(max_wait_seconds))
