import { axios } from "@pipedream/platform";
import { randomUUID } from "crypto";
import {
  BASE_URL,
  DEFAULT_MAX_WAIT_SECONDS,
  JOB_TYPE_OPTIONS,
  MAX_CONFLICT_DELAY_MS,
  MAX_MAX_WAIT_SECONDS,
  MIN_CALL_SECONDS,
  MIN_REQUEST_MS,
  OTA_OPTIONS,
  POLL_INTERVAL_MS,
  REQUEST_TIMEOUT_MS,
  SUBMIT_ATTEMPTS,
  TERMINAL_STATUSES,
} from "./common/constants.mjs";
import {
  clampWait,
  jobEnvelope,
  jobPath,
  retryAfterMs,
  sleep,
} from "./common/utils.mjs";

// Connection errors that mean the request never reached ScrapeGuys.
const NOT_SENT_CODES = [
  "ECONNREFUSED",
  "ENOTFOUND",
  "EAI_AGAIN",
  "EHOSTUNREACH",
  "ENETUNREACH",
];
const STILL_BEING_CREATED = "ScrapeGuys is still creating a job for an earlier copy of this same request, so it was not submitted again. Do not re-run the step: wait a minute, then look for the job in the account's recent jobs on the dashboard or run Check Usage before searching again.";
const MAYBE_ACCEPTED = "The search may have been accepted, and billed. Do not re-run the step yet: check the account's recent jobs on the dashboard, or run Check Usage, before searching again.";

// A refused status check that asking again will not fix, as an error that names the job: it
// was submitted (and may be billed) whatever the check says.
const pollError = (err, jobType, jobId) => {
  const status = err.response.status;
  const job = `job ${jobId} (job type \`${jobType}\`)`;
  if (status === 401) {
    return new Error(`ScrapeGuys did not accept the API key while checking ${job}. Fix the connected account's API key, then collect the job with Get Job Result; do not run the search again.`);
  }
  if (status === 403) {
    return new Error(`ScrapeGuys refused access to ${job}: ${err.message}`);
  }
  if (status === 404) {
    return new Error(`ScrapeGuys has no ${job} on this account. Check that Job Type matches the action that started the job.`);
  }
  return new Error(`ScrapeGuys refused the status check of ${job} with HTTP ${status}: ${err.message}`);
};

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
    // One request. With a `deadline` (ms since the epoch), its timeout is REQUEST_TIMEOUT_MS
    // or the time left before the deadline, whichever is shorter.
    _makeRequest({
      $ = this, headers, deadline, ...args
    }) {
      const timeout = deadline
        ? Math.max(1, Math.min(REQUEST_TIMEOUT_MS, deadline - Date.now()))
        : REQUEST_TIMEOUT_MS;
      return axios($, {
        baseURL: BASE_URL,
        headers: {
          "X-API-Key": this.$auth.api_key,
          "Accept": "application/json",
          ...headers,
        },
        timeout,
        // The timeout above applies to an idle connection; the signal ends the whole request.
        signal: AbortSignal.timeout(timeout),
        ...args,
      });
    },
    // Submit one job by `deadline`. Every attempt sends the same Idempotency-Key, so a retry
    // gets the first job back instead of creating (and billing) a second one. The key lasts
    // this one call: re-running the step sends a new key, and so a new job.
    async submitJob({
      $, jobType, data, deadline = Date.now() + MIN_CALL_SECONDS * 1000,
    }) {
      const url = jobPath(jobType);
      const idempotencyKey = randomUUID();
      let failures = 0;
      // Both stay set once seen: after a 409, or an attempt that may have reached ScrapeGuys,
      // a job may exist under this key, which a re-run of the step would not reuse.
      let conflict = false;
      let maybeSent = false;
      for (;;) {
        let answer;
        let answered = false;
        let delayMs;
        try {
          answer = await this._makeRequest({
            $,
            method: "POST",
            url,
            headers: {
              "Idempotency-Key": idempotencyKey,
            },
            data,
            deadline,
          });
          answered = true;
        } catch (err) {
          const status = err.response?.status;
          let retry = false;
          if (status === 409) {
            // The first copy of this request is still being created.
            conflict = true;
            retry = true;
            delayMs = Math.min(retryAfterMs(err, 1000), MAX_CONFLICT_DELAY_MS);
          } else if (!status || status === 429 || status >= 500) {
            // No answer (a network error or a timeout), the rate limit, or a server error.
            if (!status && !NOT_SENT_CODES.includes(err.code)) maybeSent = true;
            failures += 1;
            retry = failures < SUBMIT_ATTEMPTS;
            delayMs = status === 429
              ? retryAfterMs(err, 60000)
              : failures * 1000;
          }
          if (!retry || deadline - Date.now() - delayMs < MIN_REQUEST_MS) {
            if (conflict) throw new Error(STILL_BEING_CREATED, {
              cause: err,
            });
            if (maybeSent) throw new Error(`${MAYBE_ACCEPTED} The last attempt failed with: ${err.message}`, {
              cause: err,
            });
            throw err;
          }
        }
        if (answered) {
          if (!answer?.job_id) {
            throw new Error(`ScrapeGuys answered the submit without a job ID. ${MAYBE_ACCEPTED}`);
          }
          return answer;
        }
        await sleep(delayMs);
      }
    },
    getJob({
      jobType, jobId, ...args
    }) {
      return this._makeRequest({
        url: `${jobPath(jobType)}${jobId}/`,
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
    // Polls start until Max Wait Seconds after `started`; every request ends by `deadline`. A
    // check that gets no answer, a 429 or a 5xx is tried again within that time; if the last
    // one failed, the job is returned as still running, with its job ID and a note. Any other
    // refused check throws an error that names the job.
    async waitForJob({
      $, jobType, jobId, maxWaitSeconds, last, pollFirst = false, started = Date.now(), deadline,
    }) {
      jobPath(jobType);
      const wait = clampWait(maxWaitSeconds, DEFAULT_MAX_WAIT_SECONDS, MAX_MAX_WAIT_SECONDS);
      const pollsUntil = started + wait * 1000;
      const end = deadline ?? started + Math.max(wait, MIN_CALL_SECONDS) * 1000;
      let job = last;
      let failedCheck;
      let delayMs = POLL_INTERVAL_MS;
      let first = pollFirst;
      for (;;) {
        if (!first) {
          if (job && TERMINAL_STATUSES.includes(job.status)) break;
          const remaining = pollsUntil - Date.now();
          // Out of time, or rate-limited past the end of the wait.
          if (remaining <= 0 || (delayMs > POLL_INTERVAL_MS && delayMs >= remaining)) break;
          await sleep(Math.min(delayMs, remaining));
          if (end - Date.now() < MIN_REQUEST_MS) break;
        }
        first = false;
        delayMs = POLL_INTERVAL_MS;
        try {
          const answer = await this.getJob({
            $,
            jobType,
            jobId,
            deadline: end,
          });
          if (answer && typeof answer === "object") {
            job = answer;
            failedCheck = undefined;
          } else {
            failedCheck = "an unreadable answer";
          }
        } catch (err) {
          const status = err.response?.status;
          if (status && status !== 429 && status < 500) throw pollError(err, jobType, jobId);
          failedCheck = status
            ? `HTTP ${status}`
            : (err.code || err.name || "no answer");
          if (status === 429) delayMs = Math.max(POLL_INTERVAL_MS, retryAfterMs(err, 60000));
        }
      }
      return jobEnvelope(jobType, jobId, job, failedCheck);
    },
    // Submit one job and wait for it. One deadline covers the submit, its retries and the
    // polls, so a slow submit shortens the polling instead of stretching the step.
    async runJob({
      $, jobType, data, maxWaitSeconds,
    }) {
      const budget = clampWait(maxWaitSeconds, DEFAULT_MAX_WAIT_SECONDS, MAX_MAX_WAIT_SECONDS);
      const started = Date.now();
      const deadline = started + Math.max(budget, MIN_CALL_SECONDS) * 1000;
      const submitted = await this.submitJob({
        $,
        jobType,
        data,
        deadline,
      });
      return this.waitForJob({
        $,
        jobType,
        jobId: submitted.job_id,
        maxWaitSeconds: budget,
        last: submitted,
        started,
        deadline,
      });
    },
  },
};
