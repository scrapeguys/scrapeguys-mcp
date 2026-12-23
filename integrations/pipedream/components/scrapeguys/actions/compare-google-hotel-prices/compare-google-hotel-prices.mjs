import scrapeguys from "../../scrapeguys.app.mjs";
import {
  jobSummary,
  parseChildrenAges,
  requireHotel,
} from "../../common/utils.mjs";

export default {
  key: "scrapeguys-compare-google-hotel-prices",
  name: "Compare Google Hotel Prices",
  description: "Compare one hotel's price across booking sites for one stay, as Google Hotels shows it."
    + " Returns the nightly price each booking site (and the hotel's own site, when listed) offers on Google Hotels, with currency, tax status, room type and cancellation flags, plus the hotel Google matched, in `job.result`."
    + " Name lookup is fuzzy: check the matched hotel in the result, or pass a **Place ID** to be exact."
    + " Use it for \"where is this hotel cheapest\"; use **Get Hotel Rates** for one site's full room matrix."
    + " If `done` is `false`, use **Get Job Result** with the returned `job_id` and `job_type`."
    + " [See the documentation](https://scrapeguys.com/docs/google-hotels)",
  version: "0.0.1",
  type: "action",
  ai: "optimized",
  annotations: {
    readOnlyHint: true,
    destructiveHint: false,
    openWorldHint: true,
  },
  props: {
    scrapeguys,
    checkIn: {
      propDefinition: [
        scrapeguys,
        "checkIn",
      ],
    },
    checkOut: {
      propDefinition: [
        scrapeguys,
        "checkOut",
      ],
    },
    hotelName: {
      propDefinition: [
        scrapeguys,
        "hotelName",
      ],
      description: "The hotel's name, e.g. `Rambagh Palace`. Send it with **City**, unless you send a **Place ID** instead.",
    },
    city: {
      propDefinition: [
        scrapeguys,
        "city",
      ],
      description: "The hotel's city, e.g. `Jaipur`. Required with **Hotel Name**.",
    },
    placeId: {
      propDefinition: [
        scrapeguys,
        "placeId",
      ],
    },
    adults: {
      propDefinition: [
        scrapeguys,
        "adults",
      ],
    },
    childrenAges: {
      propDefinition: [
        scrapeguys,
        "childrenAges",
      ],
      description: "One age (0-17) per child, at most 6, e.g. `[\"5\", \"9\"]` for two children aged 5 and 9.",
    },
    maxWaitSeconds: {
      propDefinition: [
        scrapeguys,
        "maxWaitSeconds",
      ],
    },
  },
  async run({ $ }) {
    requireHotel({
      ...this,
      allowOtaHotelId: false,
    });
    const response = await this.scrapeguys.runJob({
      $,
      jobType: "google_hotel_prices",
      maxWaitSeconds: this.maxWaitSeconds,
      data: {
        hotel_name: this.hotelName,
        city: this.city,
        place_id: this.placeId,
        check_in: this.checkIn,
        check_out: this.checkOut,
        adults: this.adults,
        children_ages: parseChildrenAges(this.childrenAges),
      },
    });
    $.export("$summary", jobSummary(`Google Hotels prices for ${this.hotelName || this.placeId}, ${this.checkIn} to ${this.checkOut}`, response));
    return response;
  },
};
