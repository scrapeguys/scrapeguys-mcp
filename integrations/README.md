# Integrations

ScrapeGuys' travel-pricing tools packaged for two agent and automation platforms. Both wrap
the same REST API (`https://api.scrapeguys.com/api/v1`, `X-API-Key` header) and offer the
same tools:

| Tool | What it does | Cost |
|---|---|---|
| Search flights | Live fares on a route and date: Google Flights, MakeMyTrip, Cleartrip, Paytm, ixigo or Goibibo | One search |
| Get hotel rates | Every room and rate plan of one hotel on one booking site for one stay | One job |
| Get cheapest room | The cheapest room that fits the party, all-in with taxes | One job |
| Compare Google hotel prices | One hotel's price on each booking site, as Google Hotels shows it | One job |
| Check usage | Remaining credits, rate limit and daily usage | Free |
| Get job result | Collect a job that was still running when its tool returned | Free |

Every scrape is an asynchronous job. Each tool submits it, polls it for a bounded time and
returns the result; if the job is still running it returns the `job_id` and `job_type`, and
"Get job result" collects it for free. Credit plans from $25/month + 1,000 free credits
([pricing](https://scrapeguys.com/pricing)).

| | Arcade | Pipedream |
|---|---|---|
| Directory | [`arcade/`](arcade/) | [`pipedream/`](pipedream/) |
| What it is | A Python MCP server built with Arcade's framework (`arcade-mcp-server`) | JavaScript components (`.mjs` actions) for Pipedream's registry |
| Published by | The owner, with `arcade deploy` to their Arcade project | A pull request to `PipedreamHQ/pipedream`, after Pipedream registers the app |
| Where it appears | The owner's Arcade tool catalog and MCP Gateways; Arcade's public catalog only by arrangement with Arcade | The Pipedream marketplace, workflows, Connect and Pipedream's MCP server |
| Credential | Arcade secret `SCRAPEGUYS_API_KEY` | The user's connected ScrapeGuys account (`api_key`) |
| Wait per call | 25 s at most (Arcade Cloud ends a tool call after about 30-60 s) | 25 s by default, up to 600 s |

Neither integration is published yet. Nothing here contains a key: each user brings their own
ScrapeGuys API key.

## Owner steps

### Before either platform

1. Create a dedicated ScrapeGuys account for testing the listings (not a customer's), and copy
   its API key from the dashboard. Keep it out of this repository.

### Arcade

Details in [`arcade/README.md`](arcade/README.md).

1. Create an Arcade account at https://arcade.dev and take a **paid plan**: deploying to
   Arcade Cloud is not included in the free plan.
2. Install the CLI: `uv tool install arcade-mcp`, then sign in with `arcade login`.
3. Store the key: `arcade secret set SCRAPEGUYS_API_KEY="<key>"`.
4. Deploy from the package directory:
   ```bash
   cd integrations/arcade
   arcade deploy -e src/scrapeguys/server.py
   ```
5. On the Arcade dashboard's **Servers** page, check the server is healthy and run
   **CheckUsage** (free). Run one search tool to see a real answer (it costs credits).
6. Create an MCP Gateway with the ScrapeGuys tools to use them from an MCP client.
7. For a listing in Arcade's **public** catalog (where other Arcade users find it), contact
   Arcade: their FAQ asks authors to get in touch, or open a pull request to their GitHub
   repository (https://github.com/ArcadeAI/arcade-mcp), with the server. Ask them which they
   want; the repository has no directory of third-party servers today. Point them at this
   directory and the deployed server.

### Pipedream

Details in [`pipedream/README.md`](pipedream/README.md).

1. **Request the app.** Open an "App / Integration Request" issue:
   https://github.com/PipedreamHQ/pipedream/issues/new?template=app---service-integration.md
   with title `[APP] ScrapeGuys`, the docs link https://scrapeguys.com/docs, the six actions,
   and the auth details: API key in one custom field named `api_key`, sent as `X-API-Key`;
   test request `GET https://api.scrapeguys.com/api/v1/scraper/usage/` (free, 401 on a bad
   key). Pipedream reviews component pull requests only for apps it has already integrated.
2. **Wait for the app.** Pipedream adds `components/scrapeguys/` to its repository. Check the
   slug is `scrapeguys` and the auth field is `api_key`; if not, adjust the files here.
3. **Fork** https://github.com/PipedreamHQ/pipedream and create a branch from `master`.
4. **Copy** `integrations/pipedream/components/scrapeguys/` into the fork's
   `components/scrapeguys/`.
5. **Add to `.wordlist.txt`** in the fork: `ScrapeGuys`, `Agoda`, `Cleartrip`, `Goibibo`,
   `ixigo`, `MakeMyTrip`, `Paytm`, `OTA` (the Markdown spellcheck runs on the README).
6. **Lint:** `pnpm install`, then `pnpm exec eslint components/scrapeguys`.
7. **Optional private test** once the app exists: `pd login`, then
   `pd publish components/scrapeguys/actions/check-usage/check-usage.mjs`, and run it in a
   workflow with a connected ScrapeGuys account.
8. **Open the pull request** against `master` (https://github.com/PipedreamHQ/pipedream/compare),
   tick "already integrated" with a link to the app request, and note that every component is
   `0.0.1`.
9. **Answer the review.** CodeRabbit reviews automatically: reply to each comment (Pipedream
   asks contributors not to mark them resolved) and push fixes; then a Pipedream reviewer
   merges. The actions then go live at https://pipedream.com/apps/scrapeguys.
