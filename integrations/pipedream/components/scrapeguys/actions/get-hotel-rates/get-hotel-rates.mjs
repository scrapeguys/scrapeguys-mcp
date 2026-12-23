import scrapeguys from "../../scrapeguys.app.mjs";
import {
  jobSummary,
  parseChildrenAges,
  requireHotel,
  upper,
} from "../../common/utils.mjs";

export default {
  key: "scrapeguys-get-hotel-rates",
  name: "Get Hotel Rates",
  description: "Get live room rates for one hotel on one booking site (Agoda, Booking.com, MakeMyTrip, Expedia, Goibibo or Cleartrip) for one stay."
    + " Returns every room type and rate plan the site shows publicly, with meal plan, cancellation terms, tax status, price basis and currency, in `job.result`; `job.result.origin_hotel_name` is the site's own name for the property it priced, so read it to confirm the match."
    + " Name the hotel with **Hotel Name** + **City**, a **Place ID** or an **OTA Hotel ID**."
    + " A sold-out stay or a hotel the site does not list is an answer (`outcome: no_data`), not a failure."
    + " Use **Get Cheapest Room** when only the cheapest room is needed, and **Compare Google Hotel Prices** to see every site's price at once."
    + " If `done` is `false`, use **Get Job Result** with the returned `job_id` and `job_type`."
    + " [See the documentation](https://scrapeguys.com/docs/agoda)",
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
    ota: {
      propDefinition: [
        scrapeguys,
        "ota",
      ],
    },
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
    },
    city: {
      propDefinition: [
        scrapeguys,
        "city",
      ],
    },
    placeId: {
      propDefinition: [
        scrapeguys,
        "placeId",
      ],
    },
    otaHotelId: {
      propDefinition: [
        scrapeguys,
        "otaHotelId",
      ],
    },
    adults: {
      propDefinition: [
        scrapeguys,
        "adults",
      ],
    },
    rooms: {
      propDefinition: [
        scrapeguys,
        "rooms",
      ],
    },
    childrenAges: {
      propDefinition: [
        scrapeguys,
        "childrenAges",
      ],
    },
    currency: {
      propDefinition: [
        scrapeguys,
        "currency",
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
    requireHotel(this);
    const response = await this.scrapeguys.runJob({
      $,
      jobType: "hotel_rates",
      maxWaitSeconds: this.maxWaitSeconds,
      data: {
        ota: this.ota,
        hotel_name: this.hotelName,
        city: this.city,
        place_id: this.placeId,
        ota_hotel_id: this.otaHotelId,
        check_in: this.checkIn,
        check_out: this.checkOut,
        adults: this.adults,
        rooms: this.rooms,
        children_ages: parseChildrenAges(this.childrenAges),
        currency: upper(this.currency),
      },
    });
    $.export("$summary", jobSummary(`Rates on ${this.ota} for ${this.hotelName || this.placeId || this.otaHotelId}, ${this.checkIn} to ${this.checkOut}`, response));
    return response;
  },
};
