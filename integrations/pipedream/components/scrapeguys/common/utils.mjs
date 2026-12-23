import { ConfigurationError } from "@pipedream/platform";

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

export const clampWait = (seconds, defaultSeconds, maxSeconds) => {
  if (seconds === undefined || seconds === null || seconds === "") return defaultSeconds;
  return Math.min(Math.max(Number(seconds) || 0, 0), maxSeconds);
};

export const upper = (value) => (value
  ? String(value).trim()
    .toUpperCase()
  : undefined);

// What an action returns: the finished job, or the job ID to collect it with later.
export const jobEnvelope = (jobType, jobId, job) => {
  const status = job?.status || "pending";
  if (status === "completed" || status === "failed") {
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
  return {
    done: false,
    job_id: jobId,
    job_type: jobType,
    status,
    next_step: `The job is still running. Use Get Job Result with this job ID and job type \`${jobType}\` to collect it. Polling is free; running the search again would be billed again.`,
  };
};

// The one-line `$summary` for a job action.
export const jobSummary = (label, envelope) => {
  if (!envelope.done) {
    return `${label}: still running (job ${envelope.job_id}). Use Get Job Result to collect it.`;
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
