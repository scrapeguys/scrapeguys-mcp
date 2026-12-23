import scrapeguys from "../../scrapeguys.app.mjs";
import {
  jobSummary,
  parseChildrenAges,
  requireHotel,
  upper,
} from "../../common/utils.mjs";

export default {
  key: "scrapeguys-get-cheapest-room",
  name: "Get Cheapest Room",
  description: "Get the cheapest room that fits the party at one hotel on one booking site (Agoda, Booking.com, MakeMyTrip, Expedia, Goibibo or Cleartrip) for one stay."
    + " Returns the room's name, its all-in price with taxes and fees, meal plan and whether it is refundable, in `job.cheapest_room`."
    + " The price is for one room for one night: multiply by rooms and nights for the stay. When `job.cheapest_room` is null, `job.reason` says why (for example sold out)."
    + " Name the hotel with **Hotel Name** + **City**, a **Place ID** or an **OTA Hotel ID**."
    + " Use **Get Hotel Rates** for every room and rate plan."
    + " If `done` is `false`, use **Get Job Result** with the returned `job_id` and `job_type`."
    + " [See the documentation](https://scrapeguys.com/docs/cheapest-room)",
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
    ota: {
      propDefinition: [
        scrapeguys,
        "ota",
      ],
      description: "The booking site (OTA) to price on. One of `agoda`, `booking`, `makemytrip`, `expedia`, `goibibo`, `cleartrip`, e.g. `agoda`. Defaults to `agoda`.",
      optional: true,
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
      jobType: "cheapest_room",
      maxWaitSeconds: this.maxWaitSeconds,
      data: {
        ota: this.ota || "agoda",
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
    $.export("$summary", jobSummary(`Cheapest room on ${this.ota || "agoda"} for ${this.hotelName || this.placeId || this.otaHotelId}`, response));
    return response;
  },
};
