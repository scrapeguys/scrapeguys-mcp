#!/usr/bin/env python3
"""ScrapeGuys MCP server for Arcade.

Run locally:  uv run src/scrapeguys/server.py          (stdio)
Deploy:       arcade deploy -e src/scrapeguys/server.py
"""

import sys
from typing import cast

from arcade_mcp_server import MCPApp
from arcade_mcp_server.mcp_app import TransportType

import scrapeguys

app = MCPApp(
    name="ScrapeGuys",
    version="0.1.0",
    instructions=(
        "Live travel prices from ScrapeGuys: flight fares by route and date, one hotel's room "
        "rates on a booking site, its cheapest room, and Google Hotels' price per booking "
        "site. Every search is a billable scrape job; check_usage and get_job_result are "
        "free. When a tool returns done=false, collect the job with get_job_result instead "
        "of searching again."
    ),
)

app.add_tools_from_module(scrapeguys)

if __name__ == "__main__":
    # "stdio" (default) for desktop clients; "http" for streaming HTTP. A local HTTP server
    # does not pass secrets to tools: use stdio locally, or deploy with `arcade deploy`.
    transport = sys.argv[1] if len(sys.argv) > 1 else "stdio"
    app.run(transport=cast(TransportType, transport), host="127.0.0.1", port=8000)
