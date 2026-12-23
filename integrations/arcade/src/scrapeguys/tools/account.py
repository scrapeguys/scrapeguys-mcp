"""Free tools: the account's usage, and collecting a job that outlived its tool call."""

from typing import Annotated, Any

from arcade_mcp_server import Context, tool

from scrapeguys.client import JobType, clamp_wait, normalize_job_id
from scrapeguys.tools._common import ACCOUNT_METADATA, SECRETS, client_for


@tool(requires_secrets=SECRETS, metadata=ACCOUNT_METADATA)
async def check_usage(
    context: Context,
    days: Annotated[int, "Days of daily usage history to include, 1-90 (default 7)"] = 7,
) -> Annotated[dict[str, Any], "The account's limits, remaining credits and daily usage"]:
    """Check the ScrapeGuys account's remaining credits, rate limit and recent daily usage.

    Free: runs no scrape and is never counted. On a credit plan, credits.available is what the
    next request can spend and credits.reserved is held for jobs still running. Call it before
    a large batch of searches so the batch is sized against what remains.
    """
    days = min(max(int(days), 1), 90)
    async with client_for(context) as client:
        return await client.usage(days)


@tool(requires_secrets=SECRETS, metadata=ACCOUNT_METADATA)
async def get_job_result(
    context: Context,
    job_id: Annotated[str, "The job_id a search tool returned with done=false"],
    job_type: Annotated[
        JobType,
        "The job_type that same answer gave: flight_search, hotel_rates, cheapest_room or "
        "google_hotel_prices",
    ],
    max_wait_seconds: Annotated[
        int, "Seconds to wait for the job to finish, 0-25 (default 25)"
    ] = 25,
) -> Annotated[dict[str, Any], "The finished job, or done=false if it is still running"]:
    """Collect a ScrapeGuys job that was still running when its search tool returned.

    Free: polling never runs or bills a new scrape. Returns the same shape as the search tool.
    If done is still false, call again with the same job_id and job_type. A job ends
    'completed' (read outcome: 'data', or 'no_data' when the source had nothing matching) or
    'failed' (failure_reason says whether a new search is worth trying: timeout and
    server_error are; validation_error needs a different request).
    """
    job_id = normalize_job_id(job_id)
    async with client_for(context) as client:
        return await client.wait(
            JobType(job_type), job_id, clamp_wait(max_wait_seconds), poll_first=True
        )
