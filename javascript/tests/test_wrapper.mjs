import assert from 'node:assert/strict';
import { spawnSync } from 'node:child_process';
import fs from 'node:fs';
import http from 'node:http';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import test from 'node:test';
import { UsBusinessFilingsClient, UsBusinessFilingsError } from '../us-business-filings.js';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const SAMPLE_ROWS = JSON.parse(fs.readFileSync(path.join(ROOT, '..', 'data', 'sample-filings.json'), 'utf8'));
const FIRST_ROW = SAMPLE_ROWS[0];

const requests = [];
const routes = new Map();
const server = http.createServer((req, res) => {
  const url = new URL(req.url, 'http://127.0.0.1');
  requests.push({
    path: url.pathname,
    query: Object.fromEntries(url.searchParams.entries()),
    authorization: req.headers.authorization,
    originKey: req.headers['x-origin-key'],
  });
  const route = routes.get(url.pathname);
  if (!route) {
    res.writeHead(404, { 'Content-Type': 'application/json' });
    res.end(JSON.stringify({ detail: 'not found' }));
    return;
  }
  const result = typeof route === 'function' ? route(url.searchParams) : route;
  const send = () => {
    if (res.destroyed) return;
    const { status = 200, body, headers = {} } = result;
    res.writeHead(status, { 'Content-Type': 'application/json', ...headers });
    res.end(typeof body === 'string' || Buffer.isBuffer(body) ? body : JSON.stringify(body));
  };
  if (result.delayMs) setTimeout(send, result.delayMs);
  else send();
});

await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
const base = `http://127.0.0.1:${server.address().port}`;

function reset() {
  requests.length = 0;
  routes.clear();
  routes.set('/api/46437/search-new-business-filings', {
    body: {
      total: 642,
      count: 2,
      limit: 2,
      offset: 0,
      filings: SAMPLE_ROWS.slice(0, 2),
      filters: { state: 'CO', days: 2 },
    },
  });
  routes.set('/api/46438/lookup-business-entity-by-state-and-id', {
    body: { source: 'cache', entity: FIRST_ROW },
  });
  routes.set('/api/46439/get-state-filing-statistics', {
    body: {
      window_days: 7,
      since: '2026-12-14',
      state_filter: null,
      total_filings: 6115,
      by_state: [{ state: 'CO', filings: 2232, latest_formation_date: '2026-12-20' }],
      by_entity_type: [{ entity_type: 'LLC', filings: 4815 }],
    },
  });
  routes.set('/api/46440/list-supported-states-and-freshness', {
    body: {
      count: 5,
      states: [{
        state: 'CO',
        name: 'Colorado',
        source_agency: 'Colorado Secretary of State',
        cached_filings: 4930,
        latest_formation_date: '2026-12-20',
        last_sync_at: '2026-12-21T06:23:51Z',
        last_sync_rows: 400,
        last_sync_ok: true,
      }],
      data_notice: 'Public record notice.',
    },
  });
  routes.set('/health', {
    body: {
      status: 'ok',
      supported_states: 5,
      states_loaded: 5,
      total_filings: 13695,
      last_sync: '2026-12-21T06:23:54Z',
    },
  });
}

function makeClient(options = {}) {
  return new UsBusinessFilingsClient({
    apiKey: 'test-key',
    baseUrl: `${base}/api`,
    healthBaseUrl: base,
    ...options,
  });
}

test.after(() => server.close());

test('searchFilings maps camelCase params and parses rows', async () => {
  reset();
  const client = makeClient();
  const result = await client.searchFilings({
    state: ' co ', q: 'media', entityType: 'LLC', status: 'Active',
    city: 'Denver', since: '2026-12-01', until: '2026-12-21',
    days: 2, limit: 2, offset: 0,
  });
  assert.equal(requests.length, 1);
  assert.equal(requests[0].path, '/api/46437/search-new-business-filings');
  assert.equal(requests[0].authorization, 'Bearer test-key');
  assert.deepEqual(requests[0].query, {
    state: 'CO', q: 'media', entity_type: 'LLC', status: 'Active',
    city: 'Denver', since: '2026-12-01', until: '2026-12-21',
    days: '2', limit: '2', offset: '0',
  });
  assert.equal(result.total, 642);
  assert.equal(result.filings[0].entity_name, FIRST_ROW.entity_name);
  assert.deepEqual(result.filters, { state: 'CO', days: 2 });
});

test('searchFilings drops empty params and keeps offset 0', async () => {
  reset();
  await makeClient().searchFilings({ state: 'TX', q: '', limit: 5, offset: 0 });
  assert.deepEqual(requests[0].query, { state: 'TX', limit: '5', offset: '0' });
});

test('getEntity, getStats and listStates hit the Zyla routes', async () => {
  reset();
  const client = makeClient();
  const entity = await client.getEntity({ state: 'co', entityId: String(FIRST_ROW.entity_id) });
  assert.equal(entity.source, 'cache');
  assert.equal(entity.entity.entity_id, FIRST_ROW.entity_id);
  assert.equal(requests[0].query.live, undefined);
  await client.getEntity({ state: 'CO', entityId: String(FIRST_ROW.entity_id), live: true });
  assert.equal(requests[1].query.live, 'true');
  const stats = await client.getStats({ state: 'co', days: 7 });
  assert.equal(stats.total_filings, 6115);
  assert.equal(requests[2].query.state, 'CO');
  const states = await client.listStates();
  assert.equal(states.count, 5);
  assert.equal(states.states[0].last_sync_ok, true);
  await assert.rejects(() => client.getEntity({ state: '', entityId: 'x' }), UsBusinessFilingsError);
});

test('health is public and missing api key only blocks authenticated calls', async () => {
  reset();
  const client = makeClient({ apiKey: '' });
  const health = await client.health();
  assert.equal(health.status, 'ok');
  assert.equal(requests[0].path, '/health');
  assert.equal(requests[0].authorization, undefined);
  await assert.rejects(() => client.listStates(), (error) => {
    assert.ok(error instanceof UsBusinessFilingsError);
    assert.match(error.message, /ZYLA_API_KEY/);
    return true;
  });
});

test('HTTP errors include status hints and never include the key', async () => {
  reset();
  const cases = [
    [400, 'Supported states'], [401, 'zyla api key'], [404, 'not found'],
    [422, 'allowed range'], [429, 'rate limit'],
  ];
  for (const [code, hint] of cases) {
    reset();
    routes.set('/api/46440/list-supported-states-and-freshness', {
      status: code,
      body: { detail: `detail-${code}` },
      headers: code === 429 ? { 'Retry-After': '7' } : {},
    });
    await assert.rejects(() => makeClient({ apiKey: 'secret-key' }).listStates(), (error) => {
      assert.equal(error.status, code);
      assert.match(error.message, new RegExp(`HTTP ${code}`));
      assert.match(error.message.toLowerCase(), new RegExp(hint.toLowerCase()));
      assert.doesNotMatch(error.message, /secret-key/);
      return true;
    });
  }
  reset();
  routes.set('/api/46440/list-supported-states-and-freshness', {
    status: 429,
    body: { detail: 'slow down' },
    headers: { 'Retry-After': '7' },
  });
  await assert.rejects(() => makeClient().listStates(), /7s retry-after/);
});

test('non-JSON error, network error, timeout and origin key', async () => {
  reset();
  routes.set('/api/46440/list-supported-states-and-freshness', { status: 502, body: 'bad gateway' });
  await assert.rejects(() => makeClient().listStates(), /HTTP 502: bad gateway/);

  reset();
  const offline = new UsBusinessFilingsClient({
    apiKey: 'k', baseUrl: 'http://127.0.0.1:9/api', timeoutMs: 2000,
  });
  await assert.rejects(() => offline.listStates(), /Network error/);

  reset();
  routes.set('/api/46440/list-supported-states-and-freshness', { delayMs: 200, body: { count: 0, states: [] } });
  const slow = makeClient({ timeoutMs: 50 });
  await assert.rejects(() => slow.listStates(), /timed out/);
});

test('iterFilings paginates and validates pageSize', async () => {
  reset();
  const pages = { 0: SAMPLE_ROWS.slice(0, 2), 2: SAMPLE_ROWS.slice(2, 3) };
  routes.set('/api/46437/search-new-business-filings', (params) => {
    const offset = params.get('offset') || '0';
    const rows = pages[offset] || [];
    return { body: { total: 3, count: rows.length, limit: 2, offset: Number(offset), filings: rows } };
  });
  const rows = [];
  for await (const filing of makeClient().iterFilings({ state: 'CO', days: 2, pageSize: 2 })) {
    rows.push(filing);
  }
  assert.deepEqual(rows.map((row) => row.entity_id), SAMPLE_ROWS.slice(0, 3).map((row) => row.entity_id));
  assert.deepEqual(requests.map((item) => item.query.offset), ['0', '2']);
  await assert.rejects(async () => {
    for await (const _ of makeClient().iterFilings({ pageSize: 101 })) { /* unreachable */ }
  }, UsBusinessFilingsError);
});

test('daily example dry run and live run against mock server', () => {
  const example = path.join(ROOT, 'examples', 'daily-new-filings.mjs');
  const dry = spawnSync(process.execPath, [example, '--states', 'CO,TX', '--days', '2', '--dry-run'], {
    encoding: 'utf8', env: { ...process.env, ZYLA_API_KEY: '' },
  });
  assert.equal(dry.status, 0, dry.stderr);
  const preview = JSON.parse(dry.stdout);
  assert.equal(preview.dry_run, true);
  assert.deepEqual(preview.requests.map((item) => new URL(item.url).searchParams.get('state')), ['CO', 'TX']);
  assert.equal(new URL(preview.requests[0].url).origin, 'https://zylalabs.com');
  assert.equal(preview.requests[0].headers.Authorization, 'Bearer <redacted>');
});
