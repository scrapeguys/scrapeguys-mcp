# ScrapeGuys for Pipedream

Pipedream components (actions) for ScrapeGuys, written to Pipedream's registry conventions so
they can be contributed to [PipedreamHQ/pipedream](https://github.com/PipedreamHQ/pipedream).
Once merged there they appear in the [Pipedream marketplace](https://pipedream.com/apps), in
workflows, and as tools through Pipedream Connect and its MCP server.

`components/scrapeguys/` mirrors the directory it will have in that repository:

```
components/scrapeguys/
├── README.md                  # the app page text (Overview, use cases, getting started)
├── package.json               # @pipedream/scrapeguys
├── scrapeguys.app.mjs         # auth, shared propDefinitions, _makeRequest, submit/poll methods
├── common/constants.mjs       # base URL, job endpoints, option lists, wait limits
├── common/utils.mjs           # input parsing, job envelope, $summary text
└── actions/
    ├── search-flights/            Search Flights
    ├── get-hotel-rates/           Get Hotel Rates
    ├── get-cheapest-room/         Get Cheapest Room
    ├── compare-google-hotel-prices/  Compare Google Hotel Prices
    ├── check-usage/               Check Usage (free)
    └── get-job-result/            Get Job Result (free)
```

Every action is version `0.0.1`, `type: "action"`, `ai: "optimized"`, with `annotations`
(`readOnlyHint: true`, `destructiveHint: false`, `openWorldHint: true`) and a description that
ends with a link to the ScrapeGuys docs, as Pipedream's component guidelines require.

## How the actions work

ScrapeGuys runs every scrape as an asynchronous job. A search action submits it (with an
`Idempotency-Key`), polls every 2 seconds and returns when the job finishes, waiting at most
**Max Wait Seconds** (default 25, so it fits a workflow's default 30-second timeout; up to 600
if the workflow's timeout is raised). The result is
`{done, job_id, job_type, status, outcome, failure_reason, job}`, where `job` is the API's full
answer. If the job is still running it returns `done: false` with the `job_id` and `job_type`,
and **Get Job Result** collects it. Polling is free; only the submit is billed.

The submit, its retries and the polls share one deadline: **Max Wait Seconds**, but at least
10 seconds. Each request times out after 20 seconds, or sooner if less time is left. A submit
that gets no answer, a 5xx or a 429 gets up to three attempts, and one that gets a 409 (the
first copy of the same request is still being created) is retried until the deadline, every
attempt with the same `Idempotency-Key`, so these retries never create a second job. The key
lasts one run of the step: re-running the step, or a workflow retry, sends a new key and so
submits (and bills) a new job. When a job may already exist (the 409 persists, or an attempt
got no answer after the request may have reached ScrapeGuys), the error says so and asks you
to check the account's recent jobs or run **Check Usage** before running the search again.
Once the job is accepted, a status check that gets no answer, a 429 or a 5xx is tried again
within the deadline; if it still fails, the action returns `done: false` with the `job_id` and
a `note` instead of an error, so the job can still be collected. A 401, 403 or 404 on a status
check is an error that names the job.

## Assumptions to confirm when Pipedream registers the app

- App slug `scrapeguys` (sets the directory, the `app` field, the action keys
  `scrapeguys-…` and the package name). If Pipedream picks another slug, rename all of them.
- Auth is one custom field named `api_key`, read as `this.$auth.api_key` and sent as the
  `X-API-Key` header. Ask for exactly that name in the request below.

## Checked locally

- `eslint` with the repository's own config (`eslint.config.mjs`, eslint 8.57) on
  `components/scrapeguys`: no errors.
- The repository's PR check scripts `scripts/findBadKeys.js` and
  `scripts/checkComponentAppProp.js`: no findings for these files.
- An offline smoke run of every action with a stubbed HTTP adapter (no network): request
  bodies, headers, polling, the wait limit and the `$summary` text.

## Owner steps

These are also in the [integrations README](../README.md#pipedream).

1. **Request the app** (Pipedream must integrate an app before it reviews components for it).
   Open an issue with the "App / Integration Request" template:
   <https://github.com/PipedreamHQ/pipedream/issues/new?template=app---service-integration.md>.
   Title: `[APP] ScrapeGuys`. Fill in:
   - **Name of app / service:** ScrapeGuys (https://scrapeguys.com)
   - **Link to developer documentation:** https://scrapeguys.com/docs
   - **Is lack of support preventing you from moving forward?** Say that we are the vendor and
     have the actions ready to contribute.
   - **Specific actions or triggers:** the six actions above.
   - Add the auth details Pipedream needs: API key auth, one custom field `api_key` (label
     "API Key", secret), sent as the `X-API-Key` header to `https://api.scrapeguys.com/api/v1`.
     A test request that checks a key without running a scrape:
     `GET https://api.scrapeguys.com/api/v1/scraper/usage/` with `X-API-Key: {{api_key}}`
     (free, never counted, answers 401 to a bad key). Keys come from the ScrapeGuys dashboard
     after a free sign-up.
2. **Wait for Pipedream to integrate the app.** They create `components/scrapeguys/` in the
   repository (an app file stub and `package.json`). Check that the slug and the auth field
   name match the assumptions above, and adjust these files if they do not.
3. **Fork and branch:** fork https://github.com/PipedreamHQ/pipedream, then
   `git checkout -b scrapeguys-actions` from `master`.
4. **Copy the files:** replace `components/scrapeguys/` in the fork with this directory's
   `components/scrapeguys/` (keep any file Pipedream added that is not here).
5. **Add the brand words to `.wordlist.txt`** at the root of the fork, or the Markdown
   spellcheck fails on the README: `ScrapeGuys`, `Agoda`, `Cleartrip`, `Goibibo`, `ixigo`,
   `MakeMyTrip`, `Paytm`, `OTA`.
6. **Lint:** `pnpm install` at the root, then `pnpm exec eslint components/scrapeguys`.
7. **Test on your own Pipedream account** (optional; it works only once step 2 is done,
   because the actions need the registered app). Install the
   [Pipedream CLI](https://pipedream.com/docs/cli/install), run `pd login`, then
   `pd publish components/scrapeguys/actions/check-usage/check-usage.mjs` to publish an
   action privately to your workspace and run it in a workflow with a connected ScrapeGuys
   account. Each search action costs ScrapeGuys credits; Check Usage is free.
8. **Open the pull request** against `master` at
   <https://github.com/PipedreamHQ/pipedream/compare>, titled e.g. "ScrapeGuys: new actions".
   Fill in the template: versions are `0.0.1`, and tick "The app updated in this PR is already
   integrated" with a link to the app request issue.
9. **Review:** CodeRabbit reviews the pull request automatically. Reply to each of its
   comments (Pipedream asks contributors not to mark them resolved), push any fixes, and
   answer the Pipedream reviewer. Once merged, the actions go live on
   https://pipedream.com/apps/scrapeguys.
