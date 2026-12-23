export const BASE_URL = "https://api.scrapeguys.com/api/v1";

export const DOCS_URL = "https://scrapeguys.com/docs";

// The API asks clients to poll about every 2 seconds. Polling is free.
export const POLL_INTERVAL_MS = 2000;

// A workflow triggered over HTTP stops after 30 seconds by default, so an action waits at
// most this long unless the caller raises Max Wait Seconds.
export const DEFAULT_MAX_WAIT_SECONDS = 25;
export const MAX_MAX_WAIT_SECONDS = 600;

// A request's timeout. Inside an action each request gets at most the time left before the
// action's deadline, whichever is shorter.
export const REQUEST_TIMEOUT_MS = 20000;
// An action ends by max(Max Wait Seconds, MIN_CALL_SECONDS) after it starts: the submit, its
// retries, the waits between them and the polls share that one deadline. The floor gives an
// action that asked for no wait (Max Wait Seconds 0) time to submit.
export const MIN_CALL_SECONDS = 10;
// No request (a submit retry or a poll) is started with less time than this left.
export const MIN_REQUEST_MS = 1000;
// A submit that gets no answer, a 5xx or a 429 is tried at most this many times; one that gets
// a 409 (the first copy of the request is still being created) until the deadline.
export const SUBMIT_ATTEMPTS = 3;
// The longest a submit waits between two attempts after a 409, whatever Retry-After says.
export const MAX_CONFLICT_DELAY_MS = 5000;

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
