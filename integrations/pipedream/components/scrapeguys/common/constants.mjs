export const BASE_URL = "https://api.scrapeguys.com/api/v1";

export const DOCS_URL = "https://scrapeguys.com/docs";

// The API asks clients to poll about every 2 seconds. Polling is free.
export const POLL_INTERVAL_MS = 2000;

// A workflow triggered over HTTP stops after 30 seconds by default, so an action waits at
// most this long unless the caller raises Max Wait Seconds.
export const DEFAULT_MAX_WAIT_SECONDS = 25;
export const MAX_MAX_WAIT_SECONDS = 600;

export const TERMINAL_STATUSES = Object.freeze([
  "completed",
  "failed",
]);

// Each job type is submitted to, and polled on, its own endpoint.
export const JOB_PATHS = Object.freeze({
  flight_search: "/flight-scraper/scrape/",
  hotel_rates: "/scraper/ota-price/",
  cheapest_room: "/scraper/cheapest-room/",
  google_hotel_prices: "/scraper/scrape/",
});

export const JOB_TYPE_OPTIONS = [
  {
    label: "Flight search (Search Flights)",
    value: "flight_search",
  },
  {
    label: "Hotel rates (Get Hotel Rates)",
    value: "hotel_rates",
  },
  {
    label: "Cheapest room (Get Cheapest Room)",
    value: "cheapest_room",
  },
  {
    label: "Google Hotels prices (Compare Google Hotel Prices)",
    value: "google_hotel_prices",
  },
];

export const OTA_OPTIONS = [
  {
    label: "Agoda",
    value: "agoda",
  },
  {
    label: "Booking.com",
    value: "booking",
  },
  {
    label: "MakeMyTrip",
    value: "makemytrip",
  },
  {
    label: "Expedia",
    value: "expedia",
  },
  {
    label: "Goibibo",
    value: "goibibo",
  },
  {
    label: "Cleartrip",
    value: "cleartrip",
  },
];

export const FLIGHT_SOURCE_OPTIONS = [
  {
    label: "Google Flights",
    value: "google_flights",
  },
  {
    label: "MakeMyTrip",
    value: "makemytrip",
  },
  {
    label: "Cleartrip",
    value: "cleartrip",
  },
  {
    label: "Paytm",
    value: "paytm",
  },
  {
    label: "ixigo",
    value: "ixigo",
  },
  {
    label: "Goibibo",
    value: "goibibo",
  },
];

export const CABIN_CLASS_OPTIONS = [
  {
    label: "Economy",
    value: "economy",
  },
  {
    label: "Premium economy",
    value: "premium_economy",
  },
  {
    label: "Business",
    value: "business",
  },
  {
    label: "First",
    value: "first",
  },
];

export const FLIGHT_REGIONS = [
  "in",
  "us",
  "gb",
  "eu",
  "ae",
  "ca",
  "au",
  "th",
  "my",
  "id",
  "sg",
];
