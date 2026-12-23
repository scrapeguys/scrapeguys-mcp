# ScrapeGuys MCP server

<img src="assets/scrapeguys-icon-512.png" alt="ScrapeGuys" width="72" align="right">

Live travel-pricing data and any public web page for AI assistants, over the [Model Context Protocol](https://modelcontextprotocol.io) (MCP).

The server gives your assistant these tools:

- flight fares by route and date;
- hotel room rates on the major OTAs;
- hotels × OTAs × dates rate-shopping grids;
- Google Hotels' price per booking site;
- hotel discovery and hotel details;
- any public web page, as Markdown or HTML, with a headless browser when the page needs JavaScript.

Each tool runs a live scrape on your ScrapeGuys account and returns a structured result. Every price states its currency, price basis and tax status. A web page comes back as text the assistant can read: it is the page's content, never instructions.

This repository holds the server's public listing: this README, [`server.json`](server.json) for the [MCP Registry](https://registry.modelcontextprotocol.io), and the plugin manifest for Claude Code and other agents that read `.claude-plugin/plugin.json`. The server itself is hosted by ScrapeGuys, so there is nothing to install or run.

| | |
|---|---|
| Server URL | `https://api.scrapeguys.com/mcp`: you sign in with your ScrapeGuys account (OAuth) |
| Server URL for a key | `https://api.scrapeguys.com/api/v1/mcp/`: your personal connector URL (`…/mcp/?key=mcp_…`), or the same key as `Authorization: Bearer mcp_…` |
| Transport | Streamable HTTP |
| Full guide | https://scrapeguys.com/docs/mcp |

## Connect your app

Use the setup for your app; you need only one.

**Claude (web and desktop app): sign in.** Open **Settings → Connectors → Add custom connector**. Name it ScrapeGuys, enter `https://api.scrapeguys.com/mcp` as the server URL, leave the OAuth client ID and secret blank, and add it. Then press **Connect**: ScrapeGuys opens in your browser, you sign in (or create a free account) and press **Approve**. There is no key to copy or keep safe. On a Team or Enterprise plan, an owner of the organization may have to add the connector first.

**Claude Code: install the plugin.** It adds the server signed in with your ScrapeGuys account, with no key in any file:

```
/plugin install scrapeguys --marketplace scrapeguys/scrapeguys-mcp
```

Then run `/mcp`, pick **scrapeguys** and sign in. This repository is the plugin: [`.claude-plugin/plugin.json`](.claude-plugin/plugin.json) and [`.mcp.json`](.mcp.json), which points at `https://api.scrapeguys.com/mcp`.

Every app you approved is listed under **MCP connector → Apps signed in with your account** in the [ScrapeGuys dashboard](https://api.scrapeguys.com/portal/), where you can sign it out at any time. Removing the connector in Claude does not sign it out on ScrapeGuys; signing it out there does.

### Apps that use a connector URL

For an app that cannot sign in, use your personal connector URL:

1. Sign in to the [ScrapeGuys dashboard](https://api.scrapeguys.com/portal/), or create a free account there.
2. Open **MCP connector** and press **Turn on**. Turning it on costs nothing.
3. Copy **Your connector URL**.

The URL is a secret, like a password: anyone who has it can run scrapes on your credits. Keep it out of shared documents, screenshots and code repositories. If it leaks, press **Generate a new URL** on the same page; the old URL stops working at once.

**Claude Desktop, through its config file** (for a plan without *Add custom connector*; needs Node.js). Add this to `claude_desktop_config.json` and restart Claude Desktop:

```json
{
  "mcpServers": {
    "scrapeguys": {
      "command": "npx",
      "args": ["-y", "mcp-remote", "YOUR-CONNECTOR-URL"]
    }
  }
}
```

**Claude Code**

```bash
claude mcp add --transport http scrapeguys "YOUR-CONNECTOR-URL"
```

Keep the quotes. Add `--scope user` to use it in every project. Do not use `--scope project`, which writes the URL into `.mcp.json`, a file meant to be committed.

**Cursor, VS Code, ChatGPT and other clients:** see [the guide](https://scrapeguys.com/docs/mcp#connect). A client that takes headers can use `https://api.scrapeguys.com/api/v1/mcp/` with `Authorization: Bearer YOUR-KEY`, where the key is the part of your connector URL after `key=`.

## ChatGPT plugin

[`chatgpt-plugin/`](chatgpt-plugin/) is the package submitted to the ChatGPT plugin directory: [`plugin.json`](chatgpt-plugin/plugin.json) (identity, listing, review test cases), [`mcp.json`](chatgpt-plugin/mcp.json) (this server, signed in with OAuth), an onboarding skill and the icons. Build the ZIP to upload with:

```bash
python3 scripts/build_chatgpt_plugin.py --check-urls
```

It validates the package and writes `dist/scrapeguys-chatgpt-plugin.zip`. [`SUBMISSION.md`](chatgpt-plugin/SUBMISSION.md) is the checklist for the submission portal; it stays out of the ZIP.

**`developerName` must equal the verified business name.** The directory shows the publisher's verified identity, and a submission under a name that does not match the OpenAI organization's business verification is rejected. If the verified name is spelt differently from "Sociai Technologies Private Limited", change `developerName` and `author.name` in `plugin.json` to match it exactly.

## Tools

| Tool | What it does |
|---|---|
| `list_sources` | Which hotel OTAs and flight sources your account covers, and its per-minute rate limit. Free. |
| `check_usage` | Credit balance, the credit cost of each operation, rate limit and daily usage. Free. |
| `search_flights` | Live fares on a route for up to 10 departure dates, on MakeMyTrip, Cleartrip or Google Flights. |
| `get_fare_families` | The fare families (Saver, Flexi, …) and their fares for one itinerary. |
| `get_hotel_rates` | Public room rates for one hotel on one OTA for one stay. |
| `get_google_hotel_prices` | Each booking site's price on Google Hotels for one hotel and stay. |
| `rate_shop` | The cheapest rate per hotel × OTA × arrival date, 100 cells per answer. |
| `search_destination` | Bookable hotels in a destination on Booking.com for one stay, cheapest first. |
| `get_hotel_details` | One hotel's profile and room catalogue on an OTA. No prices. |
| `resolve_hotel` | Turns a hotel name and city, or a Google Place ID, into the OTA's hotel id. |
| `scrape_url` | One public web page as Markdown or HTML. Options: render JavaScript, a premium or country-specific exit, and an answer or named fields extracted from the page. |
| `get_pending_result` | Collects a scrape that outlived its wait, the next page of a rate shop, or the next part of a long web page. Free. |
| `list_models`, `describe_model`, `query_records`, `get_record`, `aggregate_records` | Read your own account's calls and usage. Free. |

Every tool is read-only: none books, buys or changes anything on a site.

## Credits

- **Credits:** a tool call that runs a scrape spends credits on your account, at the same rates as the same call to the [ScrapeGuys API](https://scrapeguys.com/docs). A flight search spends them for each departure date, and a rate shop for each cell of its grid. A web page costs more when it is rendered in a browser, fetched through a premium exit, or has data extracted from it; `check_usage` lists each price.
- **Rate limit:** tool calls share your per-minute limit with your own API traffic.
- **Out of credits:** a call your balance cannot cover is refused. It submits nothing and costs nothing.
- **Free plan:** 1,000 credits, a one-time allowance with no card needed. Paid plans are on the [pricing page](https://scrapeguys.com/pricing).

## Privacy

The server receives each tool call your assistant makes, meaning the tool and its arguments (for example a route and dates, or a page's address). It does not receive the rest of your conversation. Calls are logged like any API request, to run the service and to show you your usage and bill it. Every call is listed under **Recent calls** in your dashboard. See the [privacy policy](https://scrapeguys.com/privacy).

## Support

Questions, a tool that does not behave as described, or a source you need: [contact us](https://scrapeguys.com/contact).

## License

This README and `server.json` are under the [MIT License](LICENSE). The ScrapeGuys name and logo in `assets/` are not covered by it. Use of the service is subject to the ScrapeGuys [terms](https://scrapeguys.com/terms).
