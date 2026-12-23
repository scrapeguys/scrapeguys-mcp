import { axios } from "@pipedream/platform";
import { randomUUID } from "crypto";
import {
  BASE_URL,
  DEFAULT_MAX_WAIT_SECONDS,
  JOB_PATHS,
  JOB_TYPE_OPTIONS,
  MAX_MAX_WAIT_SECONDS,
  OTA_OPTIONS,
  POLL_INTERVAL_MS,
  TERMINAL_STATUSES,
} from "./common/constants.mjs";
import {
  clampWait,
  jobEnvelope,
  sleep,
} from "./common/utils.mjs";

export default {
  type: "app",
  app: "scrapeguys",
  propDefinitions: {
    checkIn: {
      type: "string",
      label: "Check-in Date",
      description: "Check-in date in `YYYY-MM-DD` format, from today to one year ahead, e.g. `2027-03-15`.",
    },
    checkOut: {
      type: "string",
      label: "Check-out Date",
      description: "Check-out date in `YYYY-MM-DD` format, after the check-in date and at most 30 nights later, e.g. `2027-03-16`.",
    },
    hotelName: {
      type: "string",
      label: "Hotel Name",
      description: "The hotel's name, e.g. `The Taj Mahal Palace`. Send it with **City**, unless you send a **Place ID** instead.",
      optional: true,
    },
    city: {
      type: "string",
      label: "City",
      description: "The hotel's city, e.g. `Mumbai`. Required with **Hotel Name**.",
      optional: true,
    },
    placeId: {
      type: "string",
      label: "Place ID",
      description: "The hotel's Google Place ID, e.g. `ChIJxQqXeB-0bTkRHId_W2Lvng4`: the precise way to name a hotel, used instead of **Hotel Name** + **City**. Find it with [Google's Place ID finder](https://developers.google.com/maps/documentation/places/web-service/place-id).",
      optional: true,
    },
    otaHotelId: {
      type: "string",
      label: "OTA Hotel ID",
      description: "The booking site's own property ID, e.g. `16082488` (an Agoda property ID); skips name matching. A finished **Get Hotel Rates** job returns it as `job.result.hotel_id`. Each site's ID format is in the [ScrapeGuys hotel docs](https://scrapeguys.com/docs/agoda).",
      optional: true,
    },
    ota: {
      type: "string",
      label: "Booking Site",
      description: "The booking site (OTA) to price on. One of `agoda`, `booking`, `makemytrip`, `expedia`, `goibibo`, `cleartrip`, e.g. `agoda`.",
      options: OTA_OPTIONS,
    },
    adults: {
      type: "integer",
      label: "Adults",
      description: "Adults in the whole party across all rooms, 1-10, e.g. `2`. Defaults to `2`.",
      min: 1,
      max: 10,
      optional: true,
    },
    rooms: {
      type: "integer",
      label: "Rooms",
      description: "Number of rooms, 1-8 and at most one per adult, e.g. `1`. Defaults to `1`.",
      min: 1,
      max: 8,
      optional: true,
    },
    childrenAges: {
      type: "string[]",
      label: "Children Ages",
      description: "One age (0-17) per child, e.g. `[\"6\", \"9\"]` for two children aged 6 and 9. Never a bare count. Goibibo cannot price children.",
      optional: true,
    },
    currency: {
      type: "string",
      label: "Currency",
      description: "3-letter ISO currency code, e.g. `INR`. Defaults to `INR`. Booking.com takes `INR`, `USD`, `GBP`, `EUR` or `AED`; MakeMyTrip, Goibibo and Cleartrip take `INR` only.",
      optional: true,
    },
    maxWaitSeconds: {
      type: "integer",
      label: "Max Wait Seconds",
      description: `How long to wait for the scrape to finish before returning, 0-${MAX_MAX_WAIT_SECONDS}, e.g. \`25\`. Defaults to \`${DEFAULT_MAX_WAIT_SECONDS}\`, which fits a workflow's default 30-second timeout; raise the workflow's timeout before raising this. If the job is still running when the wait ends, the action returns its job ID: use **Get Job Result** to collect it.`,
      min: 0,
      max: MAX_MAX_WAIT_SECONDS,
      optional: true,
    },
    jobId: {
      type: "string",
      label: "Job ID",
      description: "The `job_id` a ScrapeGuys action returned with `done: false`, e.g. `3f6c1a2b-0d4e-4c8a-9b1f-2a3b4c5d6e7f`. Returned by **Search Flights**, **Get Hotel Rates**, **Get Cheapest Room** and **Compare Google Hotel Prices**.",
    },
    jobType: {
      type: "string",
      label: "Job Type",
      description: "The `job_type` returned with the job ID: one of `flight_search`, `hotel_rates`, `cheapest_room`, `google_hotel_prices`, e.g. `flight_search`.",
      options: JOB_TYPE_OPTIONS,
    },
  },
  methods: {
    _makeRequest({
      $ = this, headers, ...args
    }) {
      return axios($, {
        baseURL: BASE_URL,
        headers: {
          "X-API-Key": this.$auth.api_key,
          "Accept": "application/json",
          ...headers,
        },
        ...args,
      });
    },
    submitJob({
      jobType, ...args
    }) {
      return this._makeRequest({
        method: "POST",
        url: JOB_PATHS[jobType],
        // A retried submit with the same key returns the first job instead of a second one.
        headers: {
          "Idempotency-Key": randomUUID(),
        },
        ...args,
      });
    },
    getJob({
      jobType, jobId, ...args
    }) {
      return this._makeRequest({
        url: `${JOB_PATHS[jobType]}${jobId}/`,
        ...args,
      });
    },
    getUsage(args = {}) {
      return this._makeRequest({
        url: "/scraper/usage/",
        ...args,
      });
    },
    // Poll every 2 seconds until the job finishes or the wait budget is spent. Polling is free.
    async waitForJob({
      $, jobType, jobId, maxWaitSeconds, last, pollFirst = false,
    }) {
      const wait = clampWait(maxWaitSeconds, DEFAULT_MAX_WAIT_SECONDS, MAX_MAX_WAIT_SECONDS);
      const deadline = Date.now() + wait * 1000;
      let job = last || {
        status: "pending",
      };
      if (pollFirst) {
        job = await this.getJob({
          $,
          jobType,
          jobId,
        });
      }
      while (!TERMINAL_STATUSES.includes(job.status)) {
        const remaining = deadline - Date.now();
        if (remaining <= 0) break;
        await sleep(Math.min(POLL_INTERVAL_MS, remaining));
        job = await this.getJob({
          $,
          jobType,
          jobId,
        });
      }
      return jobEnvelope(jobType, jobId, job);
    },
    // Submit one job and wait for it. The budget covers the submit too.
    async runJob({
      $, jobType, data, maxWaitSeconds,
    }) {
      const budget = clampWait(maxWaitSeconds, DEFAULT_MAX_WAIT_SECONDS, MAX_MAX_WAIT_SECONDS);
      const started = Date.now();
      const submitted = await this.submitJob({
        $,
        jobType,
        data,
      });
      return this.waitForJob({
        $,
        jobType,
        jobId: submitted.job_id,
        maxWaitSeconds: Math.max(0, budget - (Date.now() - started) / 1000),
        last: submitted,
      });
    },
  },
};
