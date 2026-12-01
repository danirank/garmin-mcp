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

## Deployment

Infrastructure is defined in Bicep under [`infra/`](infra/) (not yet provisioned). It deploys
into an existing resource group:

| Resource | Notes |
|---|---|
| User-assigned managed identity | Used for storage, Key Vault, Application Insights and the deployment package. No keys or connection strings anywhere. |
| Storage account | Shared-key access disabled. Functions host state (identity-based `AzureWebJobsStorage__*`) and the Flex Consumption deployment container. |
| Key Vault (RBAC) | Holds `garmin-personal-api-key`, read by the app through a Key Vault reference. The key is never passed through Bicep. |
| Log Analytics + Application Insights | Local auth disabled; ingestion with Entra ID. The code never logs Garmin payloads. |
| Flex Consumption plan (FC1) + Function App | Linux, Python 3.13 by default, HTTPS only, TLS 1.2, FTP/SCM basic auth disabled, max 10 instances. |

### Deploy

```bash
az login
az group create --name rg-garmin-mcp --location swedencentral

az deployment group create \
  --resource-group rg-garmin-mcp \
  --parameters infra/main.bicepparam \
  --parameters keyVaultAdminPrincipalId=$(az ad signed-in-user show --query id -o tsv)

# Use the outputs of the deployment:
az keyvault secret set --vault-name <keyVaultName> --name garmin-personal-api-key --value <key>
func azure functionapp publish <functionAppName>
```

Preview changes first with `az deployment group what-if` and the same parameters. Validate the
templates locally with `az bicep build --file infra/main.bicep` and
`az bicep lint --file infra/main.bicep`. Flex Consumption Python versions per region:
`az functionapp list-flexconsumption-runtimes --location <region> --runtime python`.

`keyVaultAdminPrincipalId` grants you Key Vault Secrets Officer so that you can set the key.
When the Garmin key expires, set a new secret version; the Function App picks it up without
a redeploy (Key Vault references refresh within 24 hours, or restart the app).

### MCP endpoint authentication

The endpoint must never be anonymous without one of these in place. In order:

1. **Function access key**: the default. The MCP extension requires the `mcp_extension` system
   key (`x-functions-key` header). Works with Claude Code:

   ```bash
   az functionapp keys list -g rg-garmin-mcp -n <functionAppName> --query systemKeys.mcp_extension -o tsv
   claude mcp add --transport http garmin https://<app>.azurewebsites.net/runtime/webhooks/mcp --header "x-functions-key: <key>"
   ```
2. **Built-in MCP authorization with Microsoft Entra ID** (preview), for Claude web, mobile and
   Desktop custom connectors, which cannot send custom headers: set
   `extensions.mcp.system.webhookAuthorizationLevel` to `Anonymous` in `host.json` and enable
   App Service Authentication with Protected Resource Metadata. Microsoft Entra ID has no Dynamic
   Client Registration, so Claude must use "Use your own OAuth client" with redirect URI
   `https://claude.ai/api/mcp/auth_callback`. Not part of the Bicep templates yet.

### CI/CD with GitHub Actions

| Workflow | Runs on | Jobs |
|---|---|---|
| [`infra.yml`](.github/workflows/infra.yml) | Push touching `infra/**` or the workflow, or manual | Bicep build + lint → what-if (summary in the run) → deploy |
| [`app.yml`](.github/workflows/app.yml) | Push touching anything else except `*.md`, or manual | Ruff + pytest → deploy (remote build) → smoke test of the live MCP endpoint |

Validation and tests run on every branch. **Deploy jobs run only on the repository's default
branch.** Every job that logs in to Azure runs in the single `production` environment. The smoke test checks that a call without the key is
rejected (HTTP 401) and that `tools/list` returns all six tools. The app workflow finds the
Function App by its `application: garmin-mcp` tag, so deploy the infrastructure first.

Azure access uses OpenID Connect: GitHub holds no password or client secret for Azure. The
workflows read these settings (Settings → Secrets and variables → Actions):

| Name | Kind | Value |
|---|---|---|
| `AZURE_CLIENT_ID` | Secret | Application (client) id of the `garmin-mcp-github` app registration |
| `AZURE_TENANT_ID` | Secret | Entra ID tenant id |
| `AZURE_SUBSCRIPTION_ID` | Secret | Azure subscription id |
| `KEYVAULT_ADMIN_PRINCIPAL_ID` | Secret | Your own user object id (`az ad signed-in-user show --query id -o tsv`); gets Key Vault Secrets Officer so you can set the Garmin key |
| `AZURE_RESOURCE_GROUP` | Variable | Resource group name, e.g. `rg-garmin-mcp` |

The ids are not credentials on their own (login needs GitHub's OIDC token); keeping them as
secrets masks them in logs. One-time setup (replace `<owner>/<repo>` and the resource group as
needed):

```bash
RG=rg-garmin-mcp
REPO=<owner>/<repo>
SUB=$(az account show --query id -o tsv)
az group create --name $RG --location swedencentral

# Identity for GitHub Actions
APP_ID=$(az ad app create --display-name garmin-mcp-github --query appId -o tsv)
SP_ID=$(az ad sp create --id $APP_ID --query id -o tsv)

# Trust the GitHub environment used by the workflows
az ad app federated-credential create --id $APP_ID --parameters "{
  \"name\": \"github-production\",
  \"issuer\": \"https://token.actions.githubusercontent.com\",
  \"subject\": \"repo:$REPO:environment:production\",
  \"audiences\": [\"api://AzureADTokenExchange\"]
}"

# The templates create resources and role assignments in the resource group
for role in "Contributor" "Role Based Access Control Administrator"; do
  az role assignment create --assignee-object-id $SP_ID --assignee-principal-type ServicePrincipal \
    --role "$role" --scope /subscriptions/$SUB/resourceGroups/$RG
done

# Repository secrets and variable read by the workflows
gh secret set AZURE_CLIENT_ID --body $APP_ID
gh secret set AZURE_TENANT_ID --body $(az account show --query tenantId -o tsv)
gh secret set AZURE_SUBSCRIPTION_ID --body $SUB
gh secret set KEYVAULT_ADMIN_PRINCIPAL_ID --body $(az ad signed-in-user show --query id -o tsv)
gh variable set AZURE_RESOURCE_GROUP --body $RG
```

Then create the environment `production` under **Settings → Environments**. All jobs that
log in to Azure (what-if and both deploys) use it, so one federated credential covers every
branch. Rules you add to the environment apply to all of them: a required reviewer also gates
what-if, and a branch restriction to the default branch stops what-if on other branches. After
the first infrastructure deploy, set the Garmin key in Key Vault (see [Deploy](#deploy)); it is never
handled by the workflows.

## Project layout

```
function_app.py            Function App entry point; registers tool blueprints
host.json                  Functions host, extension bundle and MCP server settings
authentication/            Garmin token acquisition and caching
clients/                   Garmin HTTP client and error types
models/                    Pydantic models for Garmin responses and tool output
tools/                     MCP tools (one blueprint per area) and shared helpers
tests/                     pytest suite with mocked Garmin API
infra/                     Bicep templates for Azure (main.bicep, main.bicepparam)
.github/workflows/          CI/CD: infra.yml (Bicep) and app.yml (code)
```
