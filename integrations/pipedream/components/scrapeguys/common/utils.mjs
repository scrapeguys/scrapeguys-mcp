import { ConfigurationError } from "@pipedream/platform";
import { JOB_PATHS } from "./constants.mjs";

export const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

// A job id is a UUID; refuse anything else before it reaches a URL.
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

export const normalizeJobId = (jobId) => {
  const value = String(jobId ?? "").trim()
    .toLowerCase();
  if (!UUID_PATTERN.test(value)) {
    throw new ConfigurationError(`\`${jobId}\` is not a ScrapeGuys job ID. A job ID is a UUID such as \`3f6c1a2b-0d4e-4c8a-9b1f-2a3b4c5d6e7f\`.`);
  }
  return value;
};

// Children are priced by age: one integer (0-17) per child. Accepts `["6", "9"]`, `[6, 9]` or
// a JSON string such as `"[6, 9]"`.
export const parseChildrenAges = (value) => {
  if (value === undefined || value === null || value === "") return undefined;
  let list = value;
  if (typeof list === "string") {
    try {
      list = JSON.parse(list);
    } catch {
      list = list.split(",");
    }
  }
  if (!Array.isArray(list)) list = [
    list,
  ];
  const ages = list.map((age) => Number(String(age).trim()));
  if (ages.some((age) => !Number.isInteger(age) || age < 0 || age > 17)) {
    throw new ConfigurationError("Children Ages must be whole numbers from 0 to 17, one per child, e.g. `[\"6\", \"9\"]`.");
  }
  return ages.length
    ? ages
    : undefined;
};

// The endpoint a job type is submitted to and polled on; refuse an unknown type before any
// request.
export const jobPath = (jobType) => {
  if (!Object.hasOwn(JOB_PATHS, jobType)) {
    const types = Object.keys(JOB_PATHS).join("`, `");
    throw new ConfigurationError(`\`${jobType}\` is not a ScrapeGuys job type. Use the \`job_type\` returned with the job ID: one of \`${types}\`.`);
  }
  return JOB_PATHS[jobType];
};

// The wait an error's Retry-After header asks for, in milliseconds.
export const retryAfterMs = (err, defaultMs) => {
  const seconds = Number(err?.response?.headers?.["retry-after"]);
  return Number.isFinite(seconds) && seconds >= 0
    ? seconds * 1000
    : defaultMs;
};

export const clampWait = (seconds, defaultSeconds, maxSeconds) => {
  if (seconds === undefined || seconds === null || seconds === "") return defaultSeconds;
  return Math.min(Math.max(Number(seconds) || 0, 0), maxSeconds);
};

export const upper = (value) => (value
  ? String(value).trim()
    .toUpperCase()
  : undefined);

// What an action returns: the finished job, or the job ID to collect it with later. `job` is
// undefined when no status was read; `failedCheck` says why the last status check failed.
export const jobEnvelope = (jobType, jobId, job, failedCheck) => {
  const status = job
    ? job.status || "pending"
    : "unknown";
  if (job && (status === "completed" || status === "failed")) {
    return {
      done: true,
      job_id: jobId,
      job_type: jobType,
      status,
      outcome: job.outcome ?? null,
      failure_reason: job.failure_reason ?? null,
      job,
    };
  }
  const envelope = {
    done: false,
    job_id: jobId,
    job_type: jobType,
    status,
    next_step: `The job is still running. Use Get Job Result with this job ID and job type \`${jobType}\` to collect it. Polling is free; running the search again would be billed again.`,
  };
  if (failedCheck) {
    envelope.note = `The last status check failed (${failedCheck}), so \`status\` is the last one ScrapeGuys reported (\`unknown\` if none was read). The job was accepted and is not lost: collect it with Get Job Result in a moment, and do not run the search again.`;
  }
  return envelope;
};

// The one-line `$summary` for a job action.
export const jobSummary = (label, envelope) => {
  if (!envelope.done) {
    return envelope.note
      ? `${label}: job ${envelope.job_id} accepted, but its last status check failed. Use Get Job Result to collect it.`
      : `${label}: still running (job ${envelope.job_id}). Use Get Job Result to collect it.`;
  }
  if (envelope.status === "failed") {
    return `${label}: job ${envelope.job_id} failed (${envelope.failure_reason || "no reason given"}).`;
  }
  return `${label}: job ${envelope.job_id} completed (${envelope.outcome || "data"}).`;
};

// A hotel is named by hotel name + city, a Google Place ID, or (OTA jobs) the OTA's own ID.
export const requireHotel = ({
  hotelName, city, placeId, otaHotelId, allowOtaHotelId = true,
}) => {
  if (placeId || (allowOtaHotelId && otaHotelId) || (hotelName && city)) return;
  throw new ConfigurationError(allowOtaHotelId
    ? "Name the hotel: Hotel Name with City, a Place ID, or an OTA Hotel ID."
    : "Name the hotel: Hotel Name with City, or a Place ID.");
};
