import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const workflow = JSON.parse(
  fs.readFileSync(path.join(root, 'n8n', 'us-business-filings-daily-feed.json'), 'utf8'),
);
const nodes = new Map(workflow.nodes.map((node) => [node.name, node]));
const splitCode = nodes.get('Split selected states')?.parameters?.jsCode;
const filterCode = nodes.get('Filter new filings and dedupe')?.parameters?.jsCode;
assert.ok(splitCode, 'workflow must contain the Split selected states Code node');
assert.ok(filterCode, 'workflow must contain the Filter new filings and dedupe Code node');

const real = JSON.parse(
  fs.readFileSync(path.join(root, 'examples', 'search-responses.json'), 'utf8'),
);
const responses = real.responses.map((entry) => entry.response);
const allRows = responses.flatMap((response) => response.filings);

function makeRunner(code) {
  return (input, staticData, config) => {
    const $input = { all: () => input.map((json) => ({ json })) };
    const $getWorkflowStaticData = (scope) => {
      assert.equal(scope, 'global');
      return staticData;
    };
    const $ = (name) => {
      assert.equal(name, 'Set feed settings');
      return { first: () => ({ json: config }) };
    };
    const fn = new Function('$input', '$getWorkflowStaticData', '$', code);
    return fn($input, $getWorkflowStaticData, $);
  };
}

const runSplit = makeRunner(splitCode);
const runFilter = makeRunner(filterCode);

const baseSettings = {
  states: 'CO,CT,NY,OR,TX',
  days: 2,
  limit: 100,
  entityTypes: '',
  stateDays: 45,
  sendToCrm: false,
  crmWebhookUrl: 'https://hooks.example.com/REPLACE-WITH-YOUR-CRM-WEBHOOK',
};

// Split node builds one request per unique selected state.
const split = runSplit([], {}, { ...baseSettings, states: 'co, TX, OR, TX' });
assert.deepEqual(split.map((item) => item.json.state), ['CO', 'TX', 'OR']);
assert.deepEqual(split.map((item) => item.json.url), [
  'https://zylalabs.com/api/16138/us-secretary-of-state-new-business-filings-api/46437/search-new-business-filings?state=CO&days=2&limit=100',
  'https://zylalabs.com/api/16138/us-secretary-of-state-new-business-filings-api/46437/search-new-business-filings?state=TX&days=2&limit=100',
  'https://zylalabs.com/api/16138/us-secretary-of-state-new-business-filings-api/46437/search-new-business-filings?state=OR&days=2&limit=100',
]);
const custom = runSplit([], {}, { ...baseSettings, states: 'CO', days: 7, limit: 25 });
assert.equal(
  custom[0].json.url,
  'https://zylalabs.com/api/16138/us-secretary-of-state-new-business-filings-api/46437/search-new-business-filings?state=CO&days=7&limit=25',
);

for (const bad of [
  { states: '' },
  { states: 'CO,ZZ' },
  { days: 0 },
  { days: 366 },
  { days: 2.5 },
  { days: 'two' },
  { limit: 0 },
  { limit: 101 },
  { limit: 2.5 },
]) {
  assert.throws(() => runSplit([], {}, { ...baseSettings, ...bad }), /state|days|limit/);
}

// First run: every live captured row is new, with full field set and dedupe key.
const state1 = {};
const first = runFilter(responses, state1, baseSettings);
assert.equal(first.length, 1);
const firstJson = first[0].json;
assert.equal(firstJson.count, 25);
assert.equal(firstJson.rows.length, 25);
assert.equal(firstJson.subject, 'US new business filings: 25 new filings');
assert.match(firstJson.feedDate, /^\d{4}-\d{2}-\d{2}$/);
assert.deepEqual(firstJson.states, ['CO', 'CT', 'NY', 'OR', 'TX']);
assert.equal(firstJson.sendToCrm, false);
assert.ok(firstJson.digest.startsWith('US new business filings: 25 new filings'));
assert.ok(firstJson.digest.includes('https://zylalabs.com/api-marketplace/company+data/us+secretary+of+state+new+business+filings+api/16138'));
assert.equal(Object.keys(state1.usBusinessFilingsSeen).length, 25);
const expectedKeys = new Set(allRows.map((row) => `${row.state}:${row.entity_id}`));
assert.deepEqual(new Set(Object.keys(state1.usBusinessFilingsSeen)), expectedKeys);
for (const row of firstJson.rows) {
  assert.equal(row.dedupe_key, `${row.state}:${row.entity_id}`);
  assert.equal(row.feed_date, firstJson.feedDate);
  const baseKeys = [
    'dedupe_key', 'feed_date', 'state', 'entity_id', 'entity_name', 'entity_type',
    'raw_entity_type', 'status', 'raw_status', 'formation_date', 'city', 'postal_code',
    'county', 'registered_agent', 'source_agency', 'synced_at',
  ];
  assert.deepEqual(Object.keys(row), baseKeys);
  assert.ok(allRows.some((source) => source.state === row.state && source.entity_id === row.entity_id));
}
const sorted = [...firstJson.rows].sort((a, b) => a.state.localeCompare(b.state)
  || String(b.formation_date || '').localeCompare(String(a.formation_date || ''))
  || a.entity_name.localeCompare(b.entity_name)
  || a.entity_id.localeCompare(b.entity_id));
assert.deepEqual(firstJson.rows.map((row) => row.dedupe_key), sorted.map((row) => row.dedupe_key));
assert.equal(firstJson.rows.find((row) => row.registered_agent === null)?.registered_agent, null);
assert.equal(firstJson.rows.find((row) => row.county === null)?.county, null);

// Second run with unchanged API responses returns nothing and keeps state stable.
const second = runFilter(responses, state1, baseSettings);
assert.deepEqual(second, []);
assert.equal(Object.keys(state1.usBusinessFilingsSeen).length, 25);

// Third run: one unseen row appears; only that row is returned, dedupe state grows to 26.
const newRow = { ...allRows[0], entity_id: '9999999999', entity_name: 'New Haven Robotics LLC' };
const third = runFilter(
  [responses[0], { ...responses[1], filings: [newRow, ...responses[1].filings] }],
  state1,
  baseSettings,
);
assert.equal(third.length, 1);
assert.equal(third[0].json.count, 1);
assert.equal(third[0].json.rows[0].entity_id, '9999999999');
assert.equal(third[0].json.subject, 'US new business filings: 1 new filing');
assert.equal(Object.keys(state1.usBusinessFilingsSeen).length, 26);

// Duplicate state:entity_id pairs inside one run are dropped once.
const state2 = {};
const dup = runFilter([{ filings: [allRows[0], allRows[0], allRows[1]] }], state2, baseSettings);
assert.equal(dup[0].json.count, 2);

// Local entityTypes filter is case-insensitive and matches normalized types only.
const entityTypeFilter = runFilter(responses, {}, { ...baseSettings, entityTypes: 'llc, corporation' });
assert.equal(entityTypeFilter[0].json.count, allRows.filter((row) => ['LLC', 'Corporation'].includes(row.entity_type)).length);
assert.ok(entityTypeFilter[0].json.rows.every((row) => ['LLC', 'Corporation'].includes(row.entity_type)));
const otherFilter = runFilter(responses, {}, { ...baseSettings, entityTypes: 'Other' });
assert.equal(otherFilter[0].json.count, allRows.filter((row) => row.entity_type === 'Other').length);
assert.ok(otherFilter[0].json.rows.every((row) => row.entity_type === 'Other'));
const nonprofitFilter = runFilter(responses, {}, { ...baseSettings, entityTypes: 'Nonprofit' });
assert.deepEqual(nonprofitFilter, []);

// Invalid rows are ignored and empty input returns no items.
const state3 = {};
const junk = runFilter([{
  filings: [
    null,
    { state: 'TX' },
    { state: '', entity_id: '1' },
    { state: 'NY', entity_id: '', entity_name: 'No id' },
    allRows[0],
  ],
}], state3, baseSettings);
assert.equal(junk[0].json.count, 1);
assert.deepEqual(runFilter([], {}, baseSettings), []);
assert.deepEqual(runFilter([{ filings: [] }], {}, baseSettings), []);

// Static data pruning drops entries older than stateDays and keeps recent ones.
const old = Date.now() - 50 * 86400000;
const fresh = Date.now() - 2 * 86400000;
const state4 = {
  usBusinessFilingsSeen: {
    'CO:gone': old,
    [allRows[0].state + ':' + allRows[0].entity_id]: fresh,
  },
};
const pruned = runFilter([{ filings: [{ ...allRows[0], entity_id: 'old' }, allRows[0]] }], state4, baseSettings);
assert.equal(pruned[0].json.count, 1);
assert.equal(pruned[0].json.rows[0].entity_id, 'old');
assert.equal('CO:gone' in state4.usBusinessFilingsSeen, false);
assert.ok(state4.usBusinessFilingsSeen['CO:old'] > 0);
assert.ok(state4.usBusinessFilingsSeen[`${allRows[0].state}:${allRows[0].entity_id}`] > 0);

// CRM webhook payload flags.
const crmOn = runFilter(responses, {}, {
  ...baseSettings,
  sendToCrm: true,
  crmWebhookUrl: 'https://crm.example.test/hooks/filings',
});
assert.equal(crmOn[0].json.sendToCrm, true);
assert.equal(crmOn[0].json.crmWebhookUrl, 'https://crm.example.test/hooks/filings');
const crmPlaceholder = runFilter(responses, {}, {
  ...baseSettings,
  sendToCrm: true,
});
assert.equal(crmPlaceholder[0].json.sendToCrm, false);
const crmOff = runFilter(responses, {}, { ...baseSettings, crmWebhookUrl: 'https://crm.example.test/hooks/filings' });
assert.equal(crmOff[0].json.sendToCrm, false);

console.log('all checks passed');
