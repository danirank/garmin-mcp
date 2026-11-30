# Garmin MCP Server

A lightweight, serverless [Model Context Protocol](https://modelcontextprotocol.io) server that
exposes **read-only** personal Garmin Connect health and activity data to AI agents such as
Claude Code. It runs on Azure Functions (Python v2 programming model) using the official
[Azure Functions MCP extension](https://learn.microsoft.com/azure/azure-functions/functions-bindings-mcp)
over the Streamable HTTP transport.

The server is strictly a data integration layer: it fetches, validates and compacts Garmin data.
All analysis and recommendations belong to the consuming agent.

## Status

| Tool | Garmin endpoint | Status |
|---|---|---|
| `get_sleep(date)` | `GET /sleep-service/sleep/dailySleep` | Implemented; verified locally against real data (2026-11-30) |
| `get_daily_health(date)` | `GET /usersummary-service/usersummary/daily?calendarDate=` | Implemented; verified locally against real data (2026-11-30) |
| `get_recovery(date)` | `GET /hrv-service/hrv/{date}`, `GET /wellness-service/wellness/bodyBattery/reports/daily?startDate=&endDate=` | Implemented; verified locally against real data (2026-11-30) |
| `get_activities(start_date, end_date)` | `GET /activitylist-service/activities/search/activities?startDate=&endDate=&start=&limit=` | Implemented; verified locally against real data (2026-11-30) |
| `get_activity_details(activity_id)` | `GET /activity-service/activity/{activityId}` | Implemented; verified locally against real data (2026-11-30) |
| `get_health_trends(start_date, end_date)` | `GET /usersummary-service/v2/dailysummaries?startDate=&endDate=`, `GET /hrv-service/hrv/daily/{start}/{end}` | Implemented; verified locally against real data (2026-11-30) |

Garmin's Personal API does not expose training readiness, training status or recovery time.

`get_daily_health` includes the day's Body Battery summary (highest, lowest, most recent, at
wake, charged, drained). For the current day its values are partial, up to the last sync.
Garmin's negative stress levels (-1/-2, "not enough data"/"activity") are returned as `null`.

HRV is only available from the HRV endpoint, not from the sleep or daily summary responses.
`get_recovery` returns the nightly HRV summary and baseline (in ms) but not the ~100 individual
5-minute readings, plus the Body Battery level samples and events (sleep, recovery, activities)
for the day. A 404 or empty response from one of the two sources sets that part to `null`
instead of failing the whole call.

`get_activities` lists activities that started in an inclusive date range (at most 366 days),
newest first, capped at 50 with a `truncated` flag. GPS coordinates, `locationName` and owner
details (name, id, profile images) are never returned. Note that Garmin's default activity
names often include the place (e.g. "<City> Running"); names are returned as Garmin stores them.

`get_activity_details` takes the `activity_id` as a string of digits (Garmin ids exceed the
safe integer range of some JSON clients) and adds running dynamics, power range, device
temperature (wrist sensor, so usually well above air temperature), training effect messages,
self-reported RPE (1-10) and feel, and run/walk segments. The Personal API has no lap,
HR-zone or weather sub-resources for activities (they return 404); `/details` exists but is a
per-sample time series plus GPS track and is deliberately not exposed.

`get_health_trends` covers up to 366 days with two Garmin calls. It returns a summary (per-day
averages over days with data) and rows: one per day for ranges up to 31 days, otherwise one per
Monday-to-Sunday week (a full year is ~53 rows, ~28 KB). `days_with_data` and `hrv_nights` show
coverage; days without data are not counted as zero. Notes on the v2 daily summaries: movement
values are nested (`{"value", "goal", "distanceInMeters"}`) and stress qualifiers are lower case,
which the tool normalises to upper case like the other tools. There is no sleep range endpoint in
the Personal API (404), so sleep is not part of the trends; use `get_sleep` per date.

## Architecture

```
MCP client (Claude Code)
   │  Streamable HTTP: /runtime/webhooks/mcp
   ▼
Azure Functions host + MCP extension
   │  mcp_tool_trigger
   ▼
tools/          Tool definitions, input validation, structured errors
models/         Pydantic models: Garmin response validation → compact tool output
clients/        GarminClient: httpx, timeouts, bounded retries, 429 handling, error mapping
authentication/ TokenProvider: personal API key → bearer token, in-memory cache
   │  HTTPS
   ▼
Garmin Connect Personal API (https://personal.connectapi.garmin.com)
```

### Garmin authentication

Garmin's [Personal API](https://developer.garmin.com/gc-developer-program/personal/personal-api)
is the official way for an individual to access their own data. The personal API key is
exchanged for a bearer token:

```
POST /personalapitoken-service/personal-api/personal-api-key/token
Authorization: ApiKey <personal-api-key>
```

The response body is the access token (a JWT). Tokens are valid for 24 hours, or until the key
expires, and there are no refresh tokens. `TokenProvider`:

- caches the token **in memory only**, per Function App instance;
- renews it when less than one hour of validity remains (read from the JWT `exp` claim);
- serialises renewal with a lock, so concurrent requests trigger a single token request;
- renews once and retries when a data request returns HTTP 401 (e.g. a revoked token).

Cold starts simply obtain a new token on first use. Multiple instances each hold their own
token; no shared state or persistent storage is needed.

Personal API keys expire after 30, 90, 180 or 365 days (chosen at creation). Garmin emails a
reminder about a week before expiry; create a new key and update the setting.

### Tool output conventions

- Success: `{"data": {...}}`. Failure: `{"error": {"code": "...", "message": "..."}}`.
- All keys are snake_case, including keys that come from Garmin (e.g. sleep score names such as
  `rem_percentage`).
- Units are part of field names (`*_seconds`, `*_bpm`, `*_percent`, `*_brpm`).
- `*_utc` timestamps are ISO 8601 UTC. `*_local` timestamps are the wall-clock time where the
  data was recorded (no offset).
- `null` means Garmin has no value. It never means zero.
- Error codes: `invalid_argument`, `configuration_error`, `authentication_failed`,
  `bad_request`, `not_found`, `rate_limited`, `upstream_unavailable`, `invalid_response`,
  `internal_error`.

### Privacy

- Garmin response bodies, tokens and API keys are never logged. Logs contain only endpoint
  paths, HTTP status codes, timings and error codes.
- No Garmin data is stored. There is no database or cache of health data.
- Tests use synthetic data only. Never commit real Garmin responses.

## Configuration

| Setting | Required | Description |
|---|---|---|
| `GARMIN_PERSONAL_API_KEY` | Yes | Personal API key from [Garmin Connect](https://connect.garmin.com/app/settings/personalApiToken). In Azure, use a Key Vault reference. |
| `GARMIN_API_BASE_URL` | No | Defaults to `https://personal.connectapi.garmin.com`. Use `https://personal.connectapi.garmin.cn` for accounts registered in China. |
| `GARMIN_HTTP_TIMEOUT_SECONDS` | No | Read timeout for Garmin requests. Defaults to `20`. |
| `AzureWebJobsStorage` | Yes | Functions host storage. Locally: `UseDevelopmentStorage=true` (Azurite). |

## Local development

### Prerequisites

- Python 3.12 or 3.13 (use the same version locally as in Azure)
- [Azure Functions Core Tools](https://learn.microsoft.com/azure/azure-functions/functions-run-local)
  4.0.7030 or later (required by the MCP extension)
- [Azurite](https://learn.microsoft.com/azure/storage/common/storage-use-azurite) storage emulator
  (`npm install -g azurite`, or run it without installing via `npx -y azurite`)
- Node.js, for MCP Inspector (`npx @modelcontextprotocol/inspector`)

### Setup

```bash
python3.12 -m venv .venv          # Windows: py -3.13 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\Activate.ps1
pip install -r requirements.txt pytest ruff

cp local.settings.example.json local.settings.json
# Edit local.settings.json and set GARMIN_PERSONAL_API_KEY. The file is gitignored.
```

### Run

```bash
# Terminal 1: storage emulator
azurite --silent --location .azurite      # or: npx -y azurite --silent --location .azurite

# Terminal 2: Function App
source .venv/bin/activate
func start
```

The MCP endpoint is `http://localhost:7071/runtime/webhooks/mcp` (Streamable HTTP). No access
key is required locally.

### Verify with MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

Choose transport **Streamable HTTP**, URL `http://localhost:7071/runtime/webhooks/mcp`, then
**Connect** → **List Tools** → run `get_sleep` with a date such as `2026-11-29`.

The Inspector also has a CLI mode, handy for quick checks:

```bash
npx @modelcontextprotocol/inspector --cli http://localhost:7071/runtime/webhooks/mcp   --transport http --method tools/call --tool-name get_sleep --tool-arg date=2026-11-29
```

`local.settings.json` is read when the host starts: restart `func start` after changing it.

### Connect Claude Code

```bash
claude mcp add --transport http garmin http://localhost:7071/runtime/webhooks/mcp
```

Then run `/mcp` in Claude Code to check the connection and ask, for example, "How did I sleep
last night?".

### Tests and linting

```bash
pytest
ruff check .
ruff format --check .
```

All Garmin HTTP traffic in the tests is mocked with `httpx.MockTransport`.

## Deployment (planned, not yet provisioned)

Target: Azure Functions **Flex Consumption** (HTTPS, scale to zero), with:

- `GARMIN_PERSONAL_API_KEY` stored in **Azure Key Vault** and read through a Key Vault reference
  with the Function App's **managed identity**;
- identity-based host storage;
- Application Insights without request/response bodies (the code never logs Garmin payloads).

MCP endpoint authentication, in order:

1. **Function access key**: the default. The MCP extension requires the `mcp_extension` system
   key (`x-functions-key` header). Works with Claude Code:
   `claude mcp add --transport http garmin https://<app>.azurewebsites.net/runtime/webhooks/mcp --header "x-functions-key: <key>"`.
2. **Built-in MCP authorization with Microsoft Entra ID** (preview), for Claude web and mobile:
   set `extensions.mcp.system.webhookAuthorizationLevel` to `Anonymous` in `host.json` and enable
   App Service Authentication with Protected Resource Metadata. Microsoft Entra ID has no Dynamic
   Client Registration, so Claude must use "Use your own OAuth client" with redirect URI
   `https://claude.ai/api/mcp/auth_callback`.

The endpoint must never be anonymous without one of these in place.

## Project layout

```
function_app.py            Function App entry point; registers tool blueprints
host.json                  Functions host, extension bundle and MCP server settings
authentication/            Garmin token acquisition and caching
clients/                   Garmin HTTP client and error types
models/                    Pydantic models for Garmin responses and tool output
tools/                     MCP tools (one blueprint per area) and shared helpers
tests/                     pytest suite with mocked Garmin API
```
