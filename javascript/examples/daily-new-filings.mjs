#!/usr/bin/env node
/**
 * Daily new-filings feed example for the JavaScript wrapper.
 *
 * Usage:
 *   ZYLA_API_KEY=your_key node javascript/examples/daily-new-filings.mjs --states CO,TX --days 2
 *   node javascript/examples/daily-new-filings.mjs --states CO,TX --days 2 --dry-run
 */
import { UsBusinessFilingsClient, UsBusinessFilingsError, SUPPORTED_STATES } from '../us-business-filings.js';

function parseArgs(argv) {
  const options = { states: 'CO,CT,NY,OR,TX', days: 2, limit: 100, dryRun: false };
  for (let i = 0; i < argv.length; i += 1) {
    const arg = argv[i];
    if (arg === '--dry-run') options.dryRun = true;
    else if (arg === '--states') options.states = argv[++i];
    else if (arg === '--days') options.days = Number(argv[++i]);
    else if (arg === '--limit') options.limit = Number(argv[++i]);
    else throw new Error(`unknown argument: ${arg}`);
  }
  return options;
}

function main() {
  const options = parseArgs(process.argv.slice(2));
  const states = [...new Set(String(options.states || '').split(',').map((s) => s.trim().toUpperCase()).filter(Boolean))];
  if (!states.length) throw new Error(`select at least one state: ${SUPPORTED_STATES.join(', ')}`);
  const unknown = states.filter((state) => !SUPPORTED_STATES.includes(state));
  if (unknown.length) throw new Error(`unsupported states: ${unknown.join(', ')}; supported: ${SUPPORTED_STATES.join(', ')}`);
  if (!Number.isInteger(options.days) || options.days < 1 || options.days > 365) {
    throw new Error('--days must be a whole number from 1 to 365');
  }
  if (!Number.isInteger(options.limit) || options.limit < 1 || options.limit > 100) {
    throw new Error('--limit must be a whole number from 1 to 100');
  }

  const client = new UsBusinessFilingsClient();
  if (options.dryRun) {
    const requests = states.map((state) => ({
      method: 'GET',
      url: client.buildUrl('46437/search-new-business-filings', {
        state, days: options.days, limit: options.limit,
      }),
      headers: { Accept: 'application/json', Authorization: 'Bearer <redacted>' },
    }));
    console.log(JSON.stringify({ dry_run: true, requests }, null, 2));
    return;
  }

  return (async () => {
    const filings = [];
    for (const state of states) {
      const page = await client.searchFilings({ state, days: options.days, limit: options.limit });
      for (const filing of page.filings || []) filings.push(filing);
    }
    console.log(JSON.stringify({
      captured_at: new Date().toISOString(),
      states,
      requests: states.length,
      count: filings.length,
      filings,
    }, null, 2));
  })();
}

try {
  await main();
} catch (error) {
  console.error(`Error: ${error instanceof UsBusinessFilingsError || error instanceof Error ? error.message : error}`);
  process.exitCode = error instanceof Error && /unsupported states|--days|--limit/.test(error.message) ? 2 : 1;
}
