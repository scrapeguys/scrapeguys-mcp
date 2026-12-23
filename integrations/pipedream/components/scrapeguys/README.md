# Overview

ScrapeGuys is a managed scraping API for live travel prices: flight fares by route and date, one hotel's room rates on a booking site, its cheapest room, and the price each booking site shows for a hotel on Google Hotels. Every answer states its currency, price basis and tax status.

On Pipedream, the ScrapeGuys actions submit a scrape, wait for it and return the result, so a workflow or an AI agent can work with live prices without handling the API's job polling itself.

# Example Use Cases

- **Fare watch**: run **Search Flights** on a schedule for the routes and dates you track, store the cheapest fare in Google Sheets and send a Slack message when it drops.
- **Hotel rate parity**: run **Compare Google Hotel Prices** for your property each morning and flag any booking site that undercuts your own rate.
- **Competitor rate check**: run **Get Cheapest Room** for a set of competing hotels on one booking site and write the results to a database for your revenue team.

# Getting Started

Create a free ScrapeGuys account at [scrapeguys.com](https://scrapeguys.com) (1,000 free credits, no card needed) and copy your API key from the dashboard. Connect ScrapeGuys in Pipedream with that key. Credit plans from $25/month + 1,000 free credits: see [pricing](https://scrapeguys.com/pricing).

# Troubleshooting

- **The action returned `done: false`.** The scrape was still running when the wait ended. Run **Get Job Result** with the returned `job_id` and `job_type`; it is free. Do not run the search again, which would be billed again. To wait longer in one step, raise the workflow's timeout and **Max Wait Seconds** together.
- **`outcome: no_data`.** The source had nothing matching (a sold-out stay, a hotel the booking site does not list, a route with no flights). It is an answer and is billed.
- **`failed` with a `failure_reason`.** `timeout` and `server_error` are worth a new search; `validation_error` needs a different request. A `validation_error` failure can be billed too: a job is billed when it succeeded or failed with an answer about the request (`error_category` `not_matched`, `not_bookable`, `invalid_input`, `invalid_search`, `fare_unavailable` or `pan_required`).
- **HTTP 402.** The account is out of credits. Nothing was submitted or charged. Run **Check Usage** to see the balance.
- **HTTP 429.** A limit was reached: the per-minute rate limit, or the account's daily or monthly quota. The error message says which. A per-minute limit clears within a minute; a daily quota resets at midnight UTC and a monthly one with the next billing period. Run **Check Usage** to see the account's limits.
