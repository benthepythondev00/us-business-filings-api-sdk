/**
 * Zero-dependency fetch wrapper for the US Secretary of State New Business
 * Filings API (Zyla API Hub listing 16138).
 */

export const ZYLA_API_BASE = 'https://zylalabs.com/api/16138/us-secretary-of-state-new-business-filings-api';
export const ORIGIN_BASE = 'https://new-us-filings-api.45-81-7-108.nip.io';
export const SUPPORTED_STATES = Object.freeze(['CO', 'CT', 'NY', 'OR', 'TX']);
export const ENTITY_TYPES = Object.freeze(['LLC', 'Corporation', 'LP', 'Nonprofit', 'Other']);
export const STATUSES = Object.freeze(['Active', 'Inactive', 'Unknown']);
export const ENDPOINTS = Object.freeze({
  search: '46437/search-new-business-filings',
  entity: '46438/lookup-business-entity-by-state-and-id',
  stats: '46439/get-state-filing-statistics',
  states: '46440/list-supported-states-and-freshness',
});
export const BUYER_URL = 'https://zylalabs.com/api-marketplace/company+data/us+secretary+of+state+new+business+filings+api/16138';

const ERROR_HINTS = {
  400: 'Use one of the supported states: CO, CT, NY, OR, TX. Check parameter ranges in the README.',
  401: 'Check the Zyla API key. Get a key from the Free plan or 8-day trial on Zyla API Hub.',
  404: 'Entity not found. Check state and entityId, or retry with live: true.',
  422: 'A parameter is outside its allowed range. See the README parameter tables.',
  429: 'Plan rate limit reached. Wait and retry (60 to 240 requests per minute depending on plan).',
};

export class UsBusinessFilingsError extends Error {
  constructor(message, { status = null, detail = '', hint = '' } = {}) {
    super(hint ? `${message} ${hint}` : message);
    this.name = 'UsBusinessFilingsError';
    this.status = status;
    this.detail = detail;
    this.hint = hint;
  }
}

function hintFor(status, retryAfter) {
  if (status === 429 && retryAfter) {
    return `Plan rate limit reached (${retryAfter}s retry-after). Wait and retry.`;
  }
  return ERROR_HINTS[status] || '';
}

export class UsBusinessFilingsClient {
  /**
   * @param {import('./us-business-filings').ClientOptions} [options]
   */
  constructor(options = {}) {
    const env = typeof process !== 'undefined' && process.env ? process.env : {};
    this.apiKey = String(options.apiKey ?? env.ZYLA_API_KEY ?? '').trim();
    this.baseUrl = String(options.baseUrl ?? env.US_FILINGS_API_BASE ?? ZYLA_API_BASE).replace(/\/+$/, '');
    this.healthBaseUrl = String(
      options.healthBaseUrl ?? env.US_FILINGS_HEALTH_BASE ?? ORIGIN_BASE,
    ).replace(/\/+$/, '');
    this.fetchImpl = options.fetchImpl ?? (typeof fetch === 'function' ? fetch.bind(globalThis) : undefined);
    this.timeoutMs = Number(options.timeoutMs ?? 30000);
    if (typeof this.fetchImpl !== 'function') {
      throw new Error('fetch is not available in this runtime; pass options.fetchImpl');
    }
  }

  buildUrl(path, params = {}) {
    const url = new URL(`${this.baseUrl}/${String(path).replace(/^\/+/, '')}`);
    for (const [key, value] of Object.entries(params)) {
      if (value === undefined || value === null || value === '') continue;
      url.searchParams.set(key, String(value));
    }
    return url.toString();
  }

  async requestJson(url, { auth = true } = {}) {
    if (auth && !this.apiKey) {
      throw new UsBusinessFilingsError(
        'ZYLA_API_KEY is not set. Subscribe to the Free plan (100 requests per month) '
        + `or start the 8-day trial at ${BUYER_URL}, then pass apiKey or set ZYLA_API_KEY.`,
      );
    }
    const headers = { Accept: 'application/json' };
    if (auth) headers.Authorization = `Bearer ${this.apiKey}`;

    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), this.timeoutMs);
    let response;
    try {
      response = await this.fetchImpl(url, { method: 'GET', headers, signal: controller.signal });
    } catch (error) {
      if (error && error.name === 'AbortError') {
        throw new UsBusinessFilingsError(`Request timed out after ${this.timeoutMs} ms`, {
          detail: String(error),
        });
      }
      throw new UsBusinessFilingsError(`Network error: ${error && error.message ? error.message : error}`);
    } finally {
      clearTimeout(timer);
    }

    const raw = await response.text();
    let payload = null;
    try {
      payload = raw ? JSON.parse(raw) : null;
    } catch (error) {
      payload = null;
    }
    if (!response.ok) {
      const found = payload && typeof payload === 'object'
        ? (payload.detail ?? payload.message ?? payload.error ?? raw)
        : raw;
      const detail = typeof found === 'string' ? found : JSON.stringify(found);
      const retryAfter = response.headers.get('retry-after');
      throw new UsBusinessFilingsError(
        `HTTP ${response.status}: ${detail || 'no response body'}`,
        { status: response.status, detail, hint: hintFor(response.status, retryAfter) },
      );
    }
    if (payload === null || typeof payload !== 'object' || Array.isArray(payload)) {
      throw new UsBusinessFilingsError('API returned a non-JSON object response.');
    }
    return payload;
  }

  async searchFilings({
    state, q, entityType, status, city, since, until, days, limit = 20, offset = 0,
  } = {}) {
    const url = this.buildUrl(ENDPOINTS.search, {
      state: state ? String(state).trim().toUpperCase() : undefined,
      q,
      entity_type: entityType,
      status,
      city,
      since,
      until,
      days,
      limit,
      offset,
    });
    return this.requestJson(url);
  }

  async getEntity({ state, entityId, live = false } = {}) {
    if (!state || !entityId) {
      throw new UsBusinessFilingsError('getEntity requires state and entityId');
    }
    const url = this.buildUrl(ENDPOINTS.entity, {
      state: String(state).trim().toUpperCase(),
      entity_id: entityId,
      live: live ? true : undefined,
    });
    return this.requestJson(url);
  }

  async getStats({ state, days = 30 } = {}) {
    const url = this.buildUrl(ENDPOINTS.stats, {
      state: state ? String(state).trim().toUpperCase() : undefined,
      days,
    });
    return this.requestJson(url);
  }

  async listStates() {
    return this.requestJson(this.buildUrl(ENDPOINTS.states));
  }

  async health() {
    return this.requestJson(`${this.healthBaseUrl}/health`, { auth: false });
  }

  async *iterFilings({ pageSize = 100, offset = 0, maxOffset = 10000, ...filters } = {}) {
    const size = Math.trunc(Number(pageSize));
    if (!Number.isFinite(size) || size < 1 || size > 100) {
      throw new UsBusinessFilingsError('pageSize must be between 1 and 100');
    }
    let cursor = Math.max(0, Math.trunc(Number(offset) || 0));
    while (true) {
      const page = await this.searchFilings({ ...filters, limit: size, offset: cursor });
      const filings = Array.isArray(page.filings) ? page.filings : [];
      for (const filing of filings) yield filing;
      const count = Number(page.count ?? filings.length);
      const total = Number(page.total ?? 0);
      if (!filings.length || count === 0) break;
      const next = Number(page.offset ?? cursor) + count;
      if (next >= total || next > maxOffset || next <= cursor) break;
      cursor = next;
    }
  }
}
