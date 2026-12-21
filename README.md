# US Business Filings API SDK and n8n workflow

Typed Python client, JavaScript fetch wrapper and importable n8n workflow for the
[US Secretary of State New Business Filings API](https://zylalabs.com/api-marketplace/company+data/us+secretary+of+state+new+business+filings+api/16138)
on Zyla API Hub. The API returns newly registered US business entities from five official
state open-data registries in one normalized JSON schema and syncs daily.

- Buyer page and API key: <https://zylalabs.com/api-marketplace/company+data/us+secretary+of+state+new+business+filings+api/16138>
- Public health check (no key): <https://new-us-filings-api.45-81-7-108.nip.io/health>
- OpenAPI 3.1.0: <https://new-us-filings-api.45-81-7-108.nip.io/openapi.json>
- Documentation repository: <https://github.com/benthepythondev00/us-business-filings-api-llms>
- Operator: [Listingrail](https://listingrail.com/)

## What is in this repository

| Path | Purpose |
| --- | --- |
| `python/us_business_filings/` | Typed Python client (`UsBusinessFilingsClient`, dataclass models, `py.typed`). Standard library only. |
| `python/examples/daily_new_filings.py` | Runnable daily feed example with a local JSON dedupe store keyed by `state:entity_id`. |
| `javascript/us-business-filings.js` | Zero-dependency ESM fetch wrapper for Node 18+ and modern browsers. |
| `javascript/us-business-filings.d.ts` | TypeScript declarations for the wrapper. |
| `javascript/examples/daily-new-filings.mjs` | Runnable Node example for selected states. |
| `n8n/us-business-filings-daily-feed.json` | Importable n8n workflow: schedule, selected states, static-data dedupe, Google Sheets append and optional CRM webhook. |
| `n8n/README.md` | Import steps, credential setup, sheet header row and webhook payload. |
| `schema/filing.schema.json` | JSON Schema draft 2020-12 for one filing row. |
| `data/product.json` | Live product, pricing, endpoint, state and field snapshot captured 2026-12-21. |
| `data/state-coverage.json` | Live `/v1/states` response captured 2026-12-21. |
| `data/sample-filings.json` | 25 real filing rows captured 2026-12-21 across all five states. |
| `examples/search-responses.json` | Real per-state search responses used by the tests. |
| `llms.txt` | Machine-readable map of this repository and the API facts. |

## Quick start with Python

Get a key from the Free plan (100 requests per month) or the 8-day trial on the Zyla API
Hub listing, then run the daily feed example:

```bash
export ZYLA_API_KEY=your_zyla_key
PYTHONPATH=python python python/examples/daily_new_filings.py \
  --states CO,TX --days 2 --limit 100 --state-file us-filings-seen.json
```

The script calls `GET /46437/search-new-business-filings` once per selected state, skips
`state:entity_id` keys already in the local state file, prints the new rows as JSON and
writes the updated keys to `us-filings-seen.json`. Add `--dry-run` to print the request
URLs without spending a request. To install the package in a virtual environment, run
`pip install ./python`.

Direct client use:

```python
from us_business_filings import UsBusinessFilingsClient

client = UsBusinessFilingsClient()  # reads ZYLA_API_KEY
result = client.search(state="TX", days=7, entity_type="LLC", limit=3)
print(result.total, result.count, result.filings[0].entity_name)
print(result.filings[0].dedupe_key)  # TX:<entity_id>

entity = client.get_entity(state="TX", entity_id="6000094786")
stats = client.stats(days=7)
states = client.states()
health = client.health()  # public origin check, no key needed
```

On 2026-12-21 the live `state=TX&days=7&limit=5` query returned `total` 676, first row
`CIDCA ULTRASOUND LLC` (`6000094786`). `client.iter_filings(state="CO", days=7)` pages
through results at up to 100 rows per request and stops at the API offset ceiling.

Errors raise `UsBusinessFilingsError` with `status`, `detail` and a `hint`; the key is
never included in error text.

## Quick start with JavaScript

The wrapper uses the runtime `fetch` and needs Node 18 or newer. Run from the repository
root after setting `ZYLA_API_KEY`:

```bash
node javascript/examples/daily-new-filings.mjs --states CO,TX --days 2 --dry-run
ZYLA_API_KEY=your_zyla_key node javascript/examples/daily-new-filings.mjs --states CO,TX --days 2
```

```js
import { UsBusinessFilingsClient } from './javascript/us-business-filings.js';

const client = new UsBusinessFilingsClient(); // reads ZYLA_API_KEY
const page = await client.searchFilings({ state: 'TX', days: 7, entityType: 'LLC', limit: 3 });
console.log(page.total, page.filings[0].entity_name);

const entity = await client.getEntity({ state: 'TX', entityId: '6000094786' });
const states = await client.listStates();
const health = await client.health();
```

The wrapper accepts `apiKey`, `baseUrl`, `healthBaseUrl`, `fetchImpl` and `timeoutMs` in
its constructor.

## n8n workflow

Import `n8n/us-business-filings-daily-feed.json` into n8n, create a Header Auth credential
with header `Authorization` and value `Bearer YOUR_ZYLA_API_KEY`, select it on **Fetch new
filings**, edit **Set feed settings**, replace `REPLACE_GOOGLE_SHEET_ID` (or disable the
Sheets branch), run once, then activate the schedule.

The workflow:

1. Runs daily at 07:30 UTC, after the API daily sync at about 06:20 UTC.
2. Sends one search request per selected state (`CO`, `CT`, `NY`, `OR`, `TX`).
3. Filters by normalized `entityTypes` locally when set.
4. Deduplicates by `state:entity_id` in n8n workflow static data under
   `usBusinessFilingsSeen`, keeping keys for `stateDays` days (default 45).
5. Splits new rows into Google Sheets columns and, when `sendToCrm` is true, posts one
   JSON batch to your CRM webhook.
6. Returns no items when nothing is new, so both delivery branches are skipped.

See `n8n/README.md` for the Google Sheet header row and CRM webhook payload.

## State coverage and source cadence

| State | Source agency | Cached filings | Latest formation date | Last sync (UTC) |
| --- | --- | ---: | --- | --- |
| CO | Colorado Secretary of State | 4,930 | 2026-12-20 | 2026-12-21T06:23:51Z |
| CT | Connecticut Secretary of the State | 2,564 | 2026-12-19 | 2026-12-21T06:23:52Z |
| NY | New York Department of State | 4,883 | 2026-12-19 | 2026-12-21T06:23:52Z |
| OR | Oregon Secretary of State | 433 | 2026-12-15 | 2026-12-21T06:23:53Z |
| TX | Texas Comptroller / Secretary of State Open Data | 885 | 2027-02-23 | 2026-12-21T06:23:54Z |

Snapshot from `GET /v1/states` and `GET /health` on 2026-12-21: 13,695 cached filings
across 5 of 5 states, last sync `2026-12-21T06:23:54Z`. The rolling 7-day stats response
reported 6,115 filings since 2026-12-14.

Each state source syncs once per day from the official open-data portal listed in
`data/product.json`. Call `health()` or `states()` to read the current row count and
`last_sync_at` before a run. Coverage is five states only. Any other state code returns
HTTP 400 with the supported list. Texas publishes some future-dated formation dates;
the API returns them exactly as filed. Oregon's source updates less often than New York
or Colorado, so a short `days` window can return zero rows for OR on some days.

## Field schema

Every filing has these 14 fields, also defined in `schema/filing.schema.json`:

| Field | Type | Nullable | Meaning |
| --- | --- | --- | --- |
| `state` | string | no | Two-letter state code: CO, CT, NY, OR or TX |
| `entity_id` | string | no | Official state entity or filing number |
| `entity_name` | string | no | Registered business name as filed with the state |
| `entity_type` | string | no | Normalized legal type: LLC, Corporation, LP, Nonprofit or Other |
| `raw_entity_type` | string | yes | State entity type code or label, kept for audit |
| `status` | string | no | Normalized status: Active, Inactive or Unknown |
| `raw_status` | string | yes | State status code or text |
| `formation_date` | string | yes | Formation or registration date as YYYY-MM-DD, as published |
| `city` | string | yes | Principal or registered city |
| `postal_code` | string | yes | Postal code as published |
| `county` | string | yes | County name or state county code (Texas uses numeric codes) |
| `registered_agent` | string | yes | Registered agent name when the state publishes one |
| `source_agency` | string | no | Official state agency credited for the filing |
| `synced_at` | string | no | UTC timestamp of the last successful state sync for the row |

Example real row (Colorado, captured 2026-12-21):

```json
{
  "state": "CO",
  "entity_id": "20268523244",
  "entity_name": "White Pine Media LLC",
  "entity_type": "LLC",
  "raw_entity_type": "DLLC",
  "status": "Active",
  "raw_status": "Good Standing",
  "formation_date": "2026-12-20",
  "city": "Colorado Springs",
  "postal_code": "80908",
  "county": null,
  "registered_agent": "HANANIAH ORVEDAHL",
  "source_agency": "Colorado Secretary of State",
  "synced_at": "2026-12-21T06:23:51Z"
}
```

Normalization keeps `raw_entity_type` and `raw_status` for audit. Entity type values
collapse state codes into `LLC`, `Corporation`, `LP`, `Nonprofit` or `Other`; status
values collapse into `Active`, `Inactive` or `Unknown`. Personal email addresses and
phone numbers are stripped before storage. Sole-proprietor or individual registered
agent names appear only when an official state public record publishes them.

## Endpoints and parameters

Buyers call the Zyla API Hub gateway with `Authorization: Bearer <ZYLA_API_KEY>`.
`GET https://new-us-filings-api.45-81-7-108.nip.io/health` is public and needs no key.

| Client method | HTTP | Zyla gateway path | Endpoint id |
| --- | --- | --- | ---: |
| `search()` / `searchFilings()` | GET | `46437/search-new-business-filings` | 46437 |
| `get_entity()` / `getEntity()` | GET | `46438/lookup-business-entity-by-state-and-id` | 46438 |
| `stats()` / `getStats()` | GET | `46439/get-state-filing-statistics` | 46439 |
| `states()` / `listStates()` | GET | `46440/list-supported-states-and-freshness` | 46440 |
| `health()` | GET | public origin `/health` | none |

Gateway base URL:
`https://zylalabs.com/api/16138/us-secretary-of-state-new-business-filings-api`

Search parameters:

| Parameter | Required | Type | Limits |
| --- | --- | --- | --- |
| `state` | no | string | CO, CT, NY, OR or TX (case-insensitive) |
| `q` | no | string | Case-insensitive substring on entity name, max 120 chars |
| `entity_type` | no | string | LLC, Corporation, LP, Nonprofit or Other |
| `status` | no | string | Active, Inactive or Unknown |
| `city` | no | string | Case-insensitive substring on city, max 80 chars |
| `since` | no | string | Minimum formation date, YYYY-MM-DD |
| `until` | no | string | Maximum formation date, YYYY-MM-DD |
| `days` | no | integer | Formation dates in the last N days, 1 to 365 |
| `limit` | no | integer | Rows per page, 1 to 100, default 20 |
| `offset` | no | integer | Pagination offset, 0 to 10,000, default 0 |

Search responses return `total`, `count`, `limit`, `offset`, `filings` and `filters`.
Entity lookup takes `state`, `entity_id` (1 to 64 chars) and optional `live=true` to query
the state portal when the entity is not cached, and returns `source` plus `entity`.
Stats takes optional `state` and `days` (1 to 365) and returns `window_days`, `since`,
`state_filter`, `total_filings`, `by_state` and `by_entity_type`. Start pagination at
`limit=100&offset=0`, then add `count` to `offset` until `offset + count >= total` or
`offset` reaches 10,000.

## Pricing (checked 2026-12-21)

Zyla bills one request per 2xx response regardless of row count. Failed calls are free at
the pay-as-you-go rate. The listing has an 8-day trial enabled.

| Plan | Price per month | Requests per month | Rate limit |
| --- | ---: | ---: | ---: |
| Free | $0 | 100 | 60/min |
| Pay as you go | $0.129948 per successful request | none included | 60/min |
| Basic | $24.99 | 500 | 60/min |
| Pro | $49.99 | 2,000 | 60/min |
| ProPlus | $99.99 | 5,000 | 120/min |
| Premium | $199.99 | 20,000 | 120/min |
| Elite | $499.99 | 100,000 | 240/min |
| Ultimate | $999.99 | 300,000 | 240/min |

Yearly plans cost 10 times the monthly price for 12 months of quota. Budget note: one
request covers up to 100 rows for one state. Five states once a day is about 150
requests per month, above the Free plan quota of 100; run three states daily on Free or
use the Pro plan for all five states daily.

## Errors

| HTTP | Meaning | Client hint |
| --- | --- | --- |
| 400 | Unsupported state code or bad query value | Use CO, CT, NY, OR or TX; check parameter ranges |
| 401 | Missing or invalid Zyla API key | Check `ZYLA_API_KEY` on the Zyla listing |
| 404 | Entity not found in the state cache | Check state and entity id, or use `live=True` |
| 422 | Parameter outside its allowed range | Check `days`, `limit`, `offset` and text length limits |
| 429 | Plan rate limit reached | Wait for `Retry-After` seconds and retry |

## Runnable checks

```bash
export IE_DISABLE_FUNNEL_FORWARD=1 IE_FUNNEL_STEP_URL=http://127.0.0.1:9/qa-isolated IE_PUBLIC_CAPTURE_URL=http://127.0.0.1:9/qa-isolated
cd python && python3 -m unittest discover -s tests -v
cd ../javascript && node --test tests/test_wrapper.mjs
cd .. && node tests/workflow_code_harness.mjs
python3 -m unittest discover -s tests -p "test_bundle.py" -v
```

The Python tests mock the Zyla gateway and assert query mapping, auth headers, typed
parsing, pagination, error hints and the daily example dedupe store. The JavaScript tests
run the same cases against a local HTTP server. The workflow harness runs both Code nodes
against the real 2026-12-21 search responses. The bundle test checks workflow structure,
schema, sample data, links and prose rules.

## Data use and license

Rows come from official state public-record registries. The code and documentation in
this repository are MIT licensed. Product data accessed through the API is subject to
the Zyla API Hub listing terms. Listingrail is an independent operator and is not
affiliated with or endorsed by any state agency.
