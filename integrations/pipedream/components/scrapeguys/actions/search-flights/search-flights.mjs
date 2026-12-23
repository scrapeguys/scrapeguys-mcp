import scrapeguys from "../../scrapeguys.app.mjs";
import {
  CABIN_CLASS_OPTIONS,
  FLIGHT_REGIONS,
  FLIGHT_SOURCE_OPTIONS,
} from "../../common/constants.mjs";
import {
  jobSummary,
  upper,
} from "../../common/utils.mjs";

export default {
  key: "scrapeguys-search-flights",
  name: "Search Flights",
  description: "Search live flight fares on a route for one departure date, one-way or round trip."
    + " Returns every itinerary the source lists with its price, airline, flight numbers, times and stops, in `job.result`."
    + " Sources: Google Flights (default), or the Indian travel sites MakeMyTrip, Cleartrip, Paytm, ixigo and Goibibo; each source has its own answer shape."
    + " Each call is one billable search, and a search that finds no flights is still an answer (`outcome: no_data`)."
    + " If `done` is `false` the search is still running: use **Get Job Result** with the returned `job_id` and `job_type` instead of searching again."
    + " Use **Check Usage** to see the credits left."
    + " [See the documentation](https://scrapeguys.com/docs/google-flights)",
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
    origin: {
      type: "string",
      label: "Origin",
      description: "Origin IATA airport code, or a metro code such as `NYC`, e.g. `DEL`.",
    },
    destination: {
      type: "string",
      label: "Destination",
      description: "Destination IATA airport or metro code, different from the origin, e.g. `BOM`.",
    },
    departureDate: {
      type: "string",
      label: "Departure Date",
      description: "Departure date in `YYYY-MM-DD` format, not in the past, e.g. `2027-03-15`.",
    },
    returnDate: {
      type: "string",
      label: "Return Date",
      description: "Return date in `YYYY-MM-DD` format, on or after the departure date, e.g. `2027-03-20`. Leave empty for a one-way search.",
      optional: true,
    },
    source: {
      type: "string",
      label: "Source",
      description: "Where to read fares: one of `google_flights`, `makemytrip`, `cleartrip`, `paytm`, `ixigo`, `goibibo`, e.g. `google_flights`. Defaults to `google_flights`.",
      options: FLIGHT_SOURCE_OPTIONS,
      optional: true,
    },
    adults: {
      propDefinition: [
        scrapeguys,
        "adults",
      ],
      description: "Adult passengers, 1-9, e.g. `1`. Defaults to `1`. Adults plus children total at most 9.",
      max: 9,
    },
    children: {
      type: "integer",
      label: "Children",
      description: "Child passengers, 0-8, e.g. `0`. Defaults to `0`.",
      min: 0,
      max: 8,
      optional: true,
    },
    cabinClass: {
      type: "string",
      label: "Cabin Class",
      description: "One of `economy`, `premium_economy`, `business`, `first`, e.g. `economy`. Defaults to `economy`.",
      options: CABIN_CLASS_OPTIONS,
      optional: true,
    },
    maxStops: {
      type: "integer",
      label: "Max Stops",
      description: "Most stops per direction, 0-3, e.g. `0` for nonstop only. Leave empty for no limit.",
      min: 0,
      max: 3,
      optional: true,
    },
    region: {
      type: "string",
      label: "Region",
      description: `Google Flights only: the market to price, one of ${FLIGHT_REGIONS.map((r) => `\`${r}\``).join(", ")}, e.g. \`in\`. Defaults to \`in\`. The Indian travel sites price India only.`,
      options: FLIGHT_REGIONS,
      optional: true,
    },
    currency: {
      propDefinition: [
        scrapeguys,
        "currency",
      ],
      description: "3-letter ISO currency code, e.g. `INR` or `USD`. Defaults to the market's currency.",
    },
    maxWaitSeconds: {
      propDefinition: [
        scrapeguys,
        "maxWaitSeconds",
      ],
    },
  },
  async run({ $ }) {
    const response = await this.scrapeguys.runJob({
      $,
      jobType: "flight_search",
      maxWaitSeconds: this.maxWaitSeconds,
      data: {
        origin: upper(this.origin),
        destination: upper(this.destination),
        departure_date: this.departureDate,
        return_date: this.returnDate || undefined,
        source: this.source,
        adults: this.adults,
        children: this.children || undefined,
        cabin_class: this.cabinClass,
        max_stops: this.maxStops,
        region: this.region,
        currency: upper(this.currency),
      },
    });
    $.export("$summary", jobSummary(`Flights ${upper(this.origin)} → ${upper(this.destination)} on ${this.departureDate}`, response));
    return response;
  },
};
