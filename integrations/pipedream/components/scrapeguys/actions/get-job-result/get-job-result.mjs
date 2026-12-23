import scrapeguys from "../../scrapeguys.app.mjs";
import {
  jobPath,
  jobSummary,
  normalizeJobId,
} from "../../common/utils.mjs";

export default {
  key: "scrapeguys-get-job-result",
  name: "Get Job Result",
  description: "Collect a ScrapeGuys job that was still running when its action returned (`done: false`)."
    + " Free: polling never runs or bills a new scrape. Returns the same shape as the action that started the job."
    + " Pass the `job_id` and `job_type` from **Search Flights**, **Get Hotel Rates**, **Get Cheapest Room** or **Compare Google Hotel Prices**."
    + " If `done` is still `false`, run it again."
    + " A finished job is `completed` (read `outcome`: `data`, or `no_data` when the source had nothing matching) or `failed` (`failure_reason`: `timeout` and `server_error` are worth a new search, `validation_error` needs a different request and can be billed too)."
    + " [See the documentation](https://scrapeguys.com/docs#workflow)",
  version: "0.0.2",
  type: "action",
  ai: "optimized",
  annotations: {
    readOnlyHint: true,
    destructiveHint: false,
    openWorldHint: true,
  },
  props: {
    scrapeguys,
    jobId: {
      propDefinition: [
        scrapeguys,
        "jobId",
      ],
    },
    jobType: {
      propDefinition: [
        scrapeguys,
        "jobType",
      ],
    },
    maxWaitSeconds: {
      propDefinition: [
        scrapeguys,
        "maxWaitSeconds",
      ],
    },
  },
  async run({ $ }) {
    // Throws a ConfigurationError for a job type that is not one of JOB_PATHS.
    jobPath(this.jobType);
    const response = await this.scrapeguys.waitForJob({
      $,
      jobType: this.jobType,
      jobId: normalizeJobId(this.jobId),
      maxWaitSeconds: this.maxWaitSeconds,
      pollFirst: true,
    });
    $.export("$summary", jobSummary(`Job ${this.jobType}`, response));
    return response;
  },
};
