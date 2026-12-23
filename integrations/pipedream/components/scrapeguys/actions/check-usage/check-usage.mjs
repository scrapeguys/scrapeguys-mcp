import scrapeguys from "../../scrapeguys.app.mjs";

export default {
  key: "scrapeguys-check-usage",
  name: "Check Usage",
  description: "Check the ScrapeGuys account's remaining credits, per-minute rate limit and recent daily usage."
    + " Free: runs no scrape and is never counted."
    + " On a credit plan, `credits.available` is what the next request can spend and `credits.reserved` is held for jobs still running."
    + " Use it before a large batch of **Search Flights** or hotel searches so the batch is sized against what remains."
    + " [See the documentation](https://scrapeguys.com/docs#usage)",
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
    days: {
      type: "integer",
      label: "Days",
      description: "Days of daily usage history to include, 1-90, e.g. `7`. Defaults to `7`.",
      min: 1,
      max: 90,
      optional: true,
    },
  },
  async run({ $ }) {
    const response = await this.scrapeguys.getUsage({
      $,
      params: {
        days: this.days ?? 7,
      },
    });
    const available = response.credits?.available;
    $.export("$summary", available === undefined
      ? `Retrieved usage for the last ${this.days ?? 7} days`
      : `${available} credits available on the ${response.credits.plan} plan`);
    return response;
  },
};
