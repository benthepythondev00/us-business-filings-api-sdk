# n8n workflow: daily US new business filings feed

Import `us-business-filings-daily-feed.json` into n8n and configure three things.

## 1. Zyla credential

1. Open the [Zyla API Hub listing](https://zylalabs.com/api-marketplace/company+data/us+secretary+of+state+new+business+filings+api/16138), subscribe to the Free plan (100 requests per month) or start the 8-day trial, and copy your API key.
2. In n8n create a credential of type **Header Auth** named `Zyla API Key`.
3. Set the header name to `Authorization` and the header value to `Bearer YOUR_ZYLA_API_KEY`.
4. Select that credential on the **Fetch new filings** node.

The workflow JSON contains no key and no embedded credential.

## 2. Feed settings

Open **Set feed settings**:

| Field | Default | Notes |
| --- | --- | --- |
| `states` | `CO,CT,NY,OR,TX` | Comma-separated codes from CO, CT, NY, OR and TX |
| `days` | `2` | Formation-date window, 1 to 365; one request per state |
| `limit` | `100` | Rows per state response, 1 to 100 |
| `entityTypes` | empty | Local comma-separated filter such as `LLC, Corporation` |
| `stateDays` | `45` | Days to keep `state:entity_id` keys in static data |
| `sendToCrm` | `false` | Set true to post the batch to `crmWebhookUrl` |
| `crmWebhookUrl` | placeholder | Your CRM or automation webhook URL |

Dedupe state lives in n8n workflow static data under `usBusinessFilingsSeen`, keyed by
`STATE:entity_id` (for example `TX:6000094786`) with a millisecond timestamp. Entries
older than `stateDays` are removed at the start of each run, and duplicates inside one
run are dropped once. The schedule runs daily at 07:30 UTC. The API sync starts around
06:20 UTC, so the schedule runs after the daily refresh.

## 3. Delivery

**Google Sheets:** replace `REPLACE_GOOGLE_SHEET_ID` on **Append to Google Sheets** with
your spreadsheet ID and keep the tab name `Filings`. Create a header row with these 16
columns in order:

```text
dedupe_key, feed_date, state, entity_id, entity_name, entity_type, raw_entity_type, status, raw_status, formation_date, city, postal_code, county, registered_agent, source_agency, synced_at
```

The node uses auto-map, so column headers match item fields. Disable or delete the node
if you only want the webhook.

**CRM webhook:** set `sendToCrm` to true and paste a real URL. The workflow sends one
POST with `Content-Type: application/json`:

```json
{
  "event": "new_business_filings",
  "feed_date": "2026-12-21",
  "count": 2,
  "states": ["CO", "TX"],
  "filings": [
    {
      "dedupe_key": "CO:20268523244",
      "feed_date": "2026-12-21",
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
  ]
}
```

Both branches skip when no new rows are found, because the dedupe Code node returns an
empty array.

## Cost and limits

Zyla bills one request per successful 2xx response. With five states selected, one run
spends 5 requests; a daily run is about 150 requests per month. The Free plan includes
100 requests per month, Pro is $49.99 for 2,000 requests per month, and pay as you go is
$0.129948 per successful request. Each state response returns up to 100 rows, which
covers a typical day in CO, CT, NY and TX; raise `days` or run a catch-up when a day is
skipped. A failed call does not return a 2xx response and is free at the pay-as-you-go
rate. A 429 response fails the run in n8n; wait for the plan rate window and retry.

## Testing the workflow logic

The Code nodes are tested offline against real API responses:

```bash
node tests/workflow_code_harness.mjs
```

The harness covers state splitting, URL construction, validation errors, first-run row
capture, second-run dedupe, state pruning, entity type filtering, junk row handling and
CRM flag logic.
