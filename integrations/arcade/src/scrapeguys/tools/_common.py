"""What every ScrapeGuys tool shares: its secret, its metadata and its API client."""

from __future__ import annotations

from arcade_mcp_server import Context
from arcade_mcp_server.exceptions import ToolExecutionError
from arcade_mcp_server.metadata import (
    Behavior,
    Classification,
    Operation,
    ServiceDomain,
    ToolMetadata,
)

from scrapeguys.client import API_KEY_SECRET, ScrapeGuysClient

SECRETS = [API_KEY_SECRET]

# A scrape reads live public prices and changes nothing anywhere, but each call starts a new
# billable job, so it is not idempotent.
SCRAPE_METADATA = ToolMetadata(
    classification=Classification(
        service_domains=[ServiceDomain.TRAVEL, ServiceDomain.WEB_SCRAPING],
    ),
    behavior=Behavior(
        operations=[Operation.READ],
        read_only=True,
        destructive=False,
        idempotent=False,
        open_world=True,
    ),
)

# Reading a job or the account's usage is free and repeatable. It still calls the ScrapeGuys
# API, so Arcade's metadata rules make it open-world.
ACCOUNT_METADATA = ToolMetadata(
    classification=Classification(
        service_domains=[ServiceDomain.TRAVEL, ServiceDomain.WEB_SCRAPING],
    ),
    behavior=Behavior(
        operations=[Operation.READ],
        read_only=True,
        destructive=False,
        idempotent=True,
        open_world=True,
    ),
)


def client_for(context: Context) -> ScrapeGuysClient:
    """A client authenticated with the caller's SCRAPEGUYS_API_KEY secret."""
    try:
        api_key = context.get_secret(API_KEY_SECRET)
    except ValueError as exc:
        raise ToolExecutionError(
            f"The {API_KEY_SECRET} secret is not set. Create a free ScrapeGuys account at "
            "https://scrapeguys.com, copy the API key from the dashboard and store it as "
            f"the {API_KEY_SECRET} secret."
        ) from exc
    return ScrapeGuysClient(api_key)
