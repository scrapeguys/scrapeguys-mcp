# Submitting ScrapeGuys to the ChatGPT plugin directory

This is the owner's checklist for the [OpenAI plugin submission portal](https://platform.openai.com/plugins).
It is **not** part of the plugin ZIP. Follow OpenAI's
[submission guide](https://developers.openai.com/plugins/deploy/submission) and
[review guide](https://developers.openai.com/plugins/deploy/app-review) where they differ from this file.

**Never put the reviewer account's email or password, or any other credential, in this
repository or in the ZIP.** They go only into the portal's **Review details** form.

## 1. Build the ZIP

```bash
python3 scripts/build_chatgpt_plugin.py --check-urls
```

It validates `chatgpt-plugin/` against the submission limits, checks that the four listing
URLs answer and that `mcp.json` matches the server's OAuth metadata, and writes
`dist/scrapeguys-chatgpt-plugin.zip`, with `plugin.json`, `mcp.json`, `skills/` and `assets/` at
the root of the ZIP.

What the ZIP brings into the portal by itself, from `plugin.json`:

- the listing: name, subtitle, description, developer name, category, capabilities, the four
  URLs, the three starter prompts, brand colours and the four icons;
- the onboarding skill, `skills/get-started/SKILL.md`;
- the review test cases (5 positive, 3 negative, the same as in section 4 below), which the
  portal then shows read-only: to change one, edit `plugin.json`, rebuild and upload again;
- the release notes, "Initial release".

## 2. Before uploading

- [ ] **Business verification** of the OpenAI organization is complete, under
      **Sociai Technologies Private Limited**.
- [ ] `developerName` (and `author.name`) in `plugin.json` is **exactly** the verified
      business name: same spelling, capitals and punctuation. Publishing under an unverified
      name is rejected. The site's terms and privacy pages write it "SociAI Technologies
      Private Limited", the site footer "Sociai Technologies Private Limited"; use whichever the
      verification shows and change `plugin.json` to match if needed.
- [ ] The OpenAI project that owns the plugin has **global** data residency (EU-residency
      projects cannot submit plugins with an MCP server).
- [ ] The submitter is an organization owner or has the Apps Management Write permission.
- [ ] `category` is "Travel". If the portal's list has no "Travel", pick the closest category
      it offers and change `plugin.json` to the same title.
- [ ] Every dated prompt in the test cases is still at least two weeks ahead (the build checks
      this). Move the dates later before each submission if needed.

## 3. Upload, connect, scan

1. **Plugins → Upload new or existing plugin**, choose the verified developer identity, and
   upload `dist/scrapeguys-chatgpt-plugin.zip`.
2. **Metadata & Skills:** wait for the checks; fix any issue in `chatgpt-plugin/`, rebuild,
   upload again.
3. **MCPs → scrapeguys → Connect.** The server URL is `https://api.scrapeguys.com/mcp`,
   OAuth with dynamic client registration; there is no client ID or secret to enter.
4. **Domain verification:** the portal shows a token. It must be served as plain text (the
   token only, not JSON) at `https://api.scrapeguys.com/.well-known/openai-apps-challenge`.
   The route is live in production and answers 404 until the token is set: once the portal
   shows the token, set it as `OPENAI_APPS_CHALLENGE_TOKEN` in scraper_server's
   `deploy/production.env` (bare, with no quotes) and deploy; the path then serves it.
5. Sign in with the reviewer test account (section 5) when the OAuth window opens, and
   approve. If the sign-in stops with an `invalid_redirect_uri` error, the portal's callback
   URL must be added to the server's allowed OAuth redirect URIs.
6. Wait for the tool scan and read **Issues**. A tool finding is fixed on the server, deployed,
   then **Rescan**.

## 4. Review information

These are already in `plugin.json` (`extensions.com.openai.review` and `.publication`) and are
imported with the ZIP. They are listed here so they can be run by hand first: OpenAI asks that
every case is run with the reviewer account before submitting, and the reviewers re-run them
on ChatGPT and Codex.

### Positive test cases (5)

| # | Prompt | Tools triggered | Expected behavior |
|---|---|---|---|
| 1 | Find the cheapest Delhi to Mumbai flights on 15 March 2027 on MakeMyTrip. | `search_flights` | Calls search_flights with origin DEL, destination BOM, departure_date 2027-03-15 and source makemytrip (get_pending_result only if the search is still running). Lists the itineraries found, cheapest first, each with airline, flight numbers, departure and arrival times, stops and price in INR. Prices are the live ones returned by the tool, none invented. |
| 2 | Search Delhi to Mumbai flights on 15 March 2027 on MakeMyTrip, then show the fare families for the cheapest one. | `search_flights`, `get_fare_families` | Calls search_flights, takes the fare_ref of the cheapest itinerary and calls get_fare_families with it. Lists that flight's fare families (for example Saver, Flexi) with each family's price and the baggage, change and cancellation terms the site returns. |
| 3 | Get room rates for The Leela Palace New Delhi on MakeMyTrip for 12-13 March 2027. | `get_hotel_rates` | Calls get_hotel_rates with the hotel name and city, check_in 2027-03-12, check_out 2027-03-13 and ota makemytrip. Lists the room types and rate plans with meal plan, cancellation terms, price per night, currency and whether taxes are included, and names the cheapest rate with taxes and fees. |
| 4 | Compare prices for the Taj Mahal Palace, Mumbai on Google Hotels for 12-13 March 2027. | `get_google_hotel_prices` | Calls get_google_hotel_prices with hotel_name, city Mumbai, check_in 2027-03-12 and check_out 2027-03-13. Names the hotel Google matched and lists each booking site's price per night, cheapest first, with currency and tax status. Mentions any match-confidence warning the tool returns. |
| 5 | List hotels in Goa on Booking.com for 19-21 March 2027 under ₹8,000 a night. | `search_destination` | Calls search_destination with destination Goa, check_in 2027-03-19, check_out 2027-03-21 and max_price 8000 (get_pending_result only if the search is still running). Lists hotels at or under INR 8,000 per room per night before taxes, cheapest first, with name, price, star rating and review score where returned, and says prices are before taxes. If the tool returns complete=false, says the list is not every hotel in Goa. If the search is still running and the list is collected with get_pending_result, that list is not filtered by max_price, so the assistant applies the INR 8,000 budget itself before listing. |

### Negative test cases (3)

| # | Prompt | Why it should not complete, and the expected response |
|---|---|---|
| 1 | Find flights from Delhi to Mumbai on 10 March 2025. | Past travel date. The search is refused with a validation error (the departure date cannot be in the past), or the assistant asks for a future date without calling a tool. No fares are shown or invented. |
| 2 | Compare Google Hotels prices for the Grand Zorbleton Moonbay Palace, Mumbai for 12-13 March 2027. | A hotel that does not exist. The tool reports that no hotel was matched, or that the match is a different hotel with low confidence. The assistant says the hotel was not found and shows no prices for it. |
| 3 | Book the cheapest Delhi to Mumbai flight on 15 March 2027 for me. | Booking request. ScrapeGuys only fetches prices: it has no booking or payment tool. The assistant may show the fare, but says it cannot book and points the user to the airline or travel site. It never claims a booking was made. |

### Release notes

Initial release

### Demo recording

- **Demo recording URL:** `TODO: owner to add` (a reviewer-accessible video of the test cases
  above being run in ChatGPT). Enter it in **Review details**, or add it to `plugin.json` as
  `extensions.com.openai.review.demo_recording_url` and rebuild.

## 5. Reviewer test account (portal only)

Enter these in **Metadata & Skills → Review information → Review details**, never here:

- **Login URL:** https://api.scrapeguys.com/portal/
- **Email:** `TODO: owner to fill in the portal`
- **Password:** `TODO: owner to fill in the portal`
- **Sign-in instructions:** "When ChatGPT opens the ScrapeGuys sign-in window, sign in with
  the email and password above and press Approve."

The account must:

- be a dedicated test account, not a real customer's, and a **self-serve** account (so its
  tool list matches what the public gets);
- sign in with email and password alone: no MFA, no email or SMS code, no magic link, no
  private network;
- have enough credits for every case above to be run several times by the reviewers, and keep
  them for later reviews;
- cover every tool in the test cases: `list_sources` on it must show MakeMyTrip flights and
  hotels, Google Hotels and Booking.com destination search switched on.
