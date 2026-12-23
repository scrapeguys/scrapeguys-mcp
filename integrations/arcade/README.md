# ScrapeGuys for Arcade

An [Arcade](https://arcade.dev) MCP server with ScrapeGuys' live travel-pricing tools. It is
built with Arcade's MCP framework (`arcade-mcp-server`) and laid out the way `arcade new`
scaffolds a server, so `arcade deploy` can host it on Arcade Cloud.

| Tool | What it does | Cost |
|---|---|---|
| `search_flights` | Live fares on a route and date (Google Flights, MakeMyTrip, Cleartrip, Paytm, ixigo or Goibibo) | One search |
| `get_hotel_rates` | Every room and rate plan of one hotel on one booking site for one stay | One job |
| `get_cheapest_room` | The cheapest room that fits the party, all-in with taxes | One job |
| `compare_google_hotel_prices` | One hotel's price on each booking site, as Google Hotels shows it | One job |
| `check_usage` | Remaining credits, rate limit and daily usage | Free |
| `get_job_result` | Collect a job that was still running when its tool returned | Free |

Arcade lists them as `Scrapeguys.SearchFlights`, `Scrapeguys.GetHotelRates` and so on; over
MCP they are `ScrapeGuys_SearchFlights` and so on.

## How a call works

ScrapeGuys runs every scrape as an asynchronous job. A search tool submits the job, polls it
every 2 seconds and returns when it finishes, waiting at most `max_wait_seconds` (default and
maximum 25: Arcade Cloud ends a tool call after roughly 30 to 60 seconds). The answer is:

```json
{"done": true, "job_id": "…", "job_type": "flight_search", "status": "completed",
 "outcome": "data", "failure_reason": null, "job": { "…the API's full job answer…" }}
```

If the job is still running, the tool returns `"done": false` with the `job_id` and
`job_type`, and the model calls `get_job_result` to collect it. Polling is free, so collecting
a job never bills it again; searching again would.

- `status: "completed"` with `outcome: "no_data"` means the source had nothing matching (a
  sold-out stay, a hotel the site does not list, a route with no flights). It is an answer and
  is billed.
- `status: "failed"` carries `failure_reason`: `timeout` and `server_error` are worth a new
  search, `validation_error` needs a different request. A `validation_error` failure can be
  billed too: a job is billed when it succeeded or failed with an answer about the request
  (`error_category` `not_matched`, `not_bookable`, `invalid_input`, `invalid_search`,
  `fare_unavailable` or `pan_required`), so correct the request rather than repeating it.

Each submit carries an `Idempotency-Key`. A submit that hits a network error or a 5xx is
retried up to three times, and one that gets a 409 (the first copy of the same request is still
being created) is retried until the call's time is up, all with the same key, so these retries
never create a second job. A new tool call sends a new key, so if the 409 persists the tool
fails without asking to be retried and says to check the account's recent jobs or usage before
searching again.

The submit, its retries, the waits between them and the polls share one deadline:
`max_wait_seconds`, or 10 seconds if that is less, so a slow submit shortens the polling
instead of stretching the call. Once the job is accepted, a status check that fails with a
network error, a timeout, a 429 or a 5xx is retried within that time; if it still fails, the
tool returns `"done": false` with the `job_id` and a `note`, so the job can still be collected
with `get_job_result`. A 401, 403 or 404 on a status check is an error that names the job.

## Setup

You need a ScrapeGuys API key: create a free account at [scrapeguys.com](https://scrapeguys.com)
(1,000 free credits, no card) and copy the key from the dashboard. Credit plans from $25/month
+ 1,000 free credits; see [pricing](https://scrapeguys.com/pricing).

The tools read the key from the Arcade secret `SCRAPEGUYS_API_KEY`. The key never reaches the
model: Arcade injects it into the tool at run time.

### Run it locally

Requires [uv](https://docs.astral.sh/uv/).

```bash
cd integrations/arcade
cp .env.example .env            # then put your key in .env (never commit it)
uv sync --extra dev
uv run src/scrapeguys/server.py # stdio, for a desktop MCP client
```

Point a client at it with `arcade configure cursor` (or `vscode`, or another client the CLI supports) from this
directory. Use the stdio transport locally: a local HTTP server does not pass secrets to tools.

### Tests

The tests mock every HTTP call (`httpx.MockTransport`), so they never reach
`api.scrapeguys.com` and cost nothing:

```bash
uv run pytest
uv run ruff check . && uv run ruff format --check . && uv run mypy src
```

### Evals

`evals/eval_scrapeguys.py` checks that a model picks the right tool with the right arguments
for typical requests. Evals never run a tool, so they cost no ScrapeGuys credits, but they call
the model provider:

```bash
export OPENAI_API_KEY=...      # or ANTHROPIC_API_KEY with: arcade evals evals/ -p anthropic
uv run arcade evals evals/ --details
```

## Publish on Arcade (owner steps)

1. **Arcade account and plan.** Sign up at [arcade.dev](https://arcade.dev). Deploying to
   Arcade Cloud needs a paid Arcade plan; the free plan does not include deployments.
2. **Install the CLI** (once): `uv tool install arcade-mcp` (or `pip install arcade-mcp`).
3. **Sign in:** `arcade login` (opens the browser).
4. **Store the key as an Arcade secret** (once):
   `arcade secret set SCRAPEGUYS_API_KEY="<your key>"`, or in the dashboard under **Secrets**.
   Use a key from a dedicated ScrapeGuys account for the listing, not a customer's.
5. **Deploy** from this directory (the one with `pyproject.toml`):

   ```bash
   cd integrations/arcade
   arcade deploy -e src/scrapeguys/server.py
   ```

   `arcade deploy` starts the server, checks it is healthy, finds the six tools and the
   `SCRAPEGUYS_API_KEY` secret and uploads the package. If a `.env` with the key is present it
   uploads that value as the secret too.
6. **Check it** on the dashboard's **Servers** page: run each tool once from there (each search
   tool costs credits; `check_usage` is free).
7. **Use it:** create an MCP Gateway in the dashboard and add the ScrapeGuys tools, or call
   them through Arcade's client libraries.

`arcade deploy` puts the tools in your own Arcade project's catalog. Being listed in Arcade's
public catalog is a separate request to Arcade: their FAQ asks tool authors to get in touch
(or open a pull request to their GitHub repository) with the server. See
[the integrations README](../README.md) for that step.

To ship a new version, bump `version` in `pyproject.toml` and in `MCPApp(...)` in
`src/scrapeguys/server.py`, then run `arcade deploy` again.

## Layout

```
integrations/arcade/
├── pyproject.toml           # package, dependencies, the arcade_toolkits entry point
├── .env.example             # SCRAPEGUYS_API_KEY placeholder
├── src/scrapeguys/
│   ├── server.py            # MCPApp entrypoint (arcade deploy -e src/scrapeguys/server.py)
│   ├── client.py            # REST client: submit, bounded polling, error mapping
│   └── tools/               # flights.py, hotels.py, account.py
├── tests/                   # unit tests with mocked HTTP
└── evals/                   # arcade evals suite
```

API reference: [scrapeguys.com/docs](https://scrapeguys.com/docs).
