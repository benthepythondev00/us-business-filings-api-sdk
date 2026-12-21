export type FilingState = 'CO' | 'CT' | 'NY' | 'OR' | 'TX';
export type EntityType = 'LLC' | 'Corporation' | 'LP' | 'Nonprofit' | 'Other';
export type FilingStatus = 'Active' | 'Inactive' | 'Unknown';

export interface Filing {
  state: FilingState;
  entity_id: string;
  entity_name: string;
  entity_type: EntityType;
  raw_entity_type: string | null;
  status: FilingStatus;
  raw_status: string | null;
  formation_date: string | null;
  city: string | null;
  postal_code: string | null;
  county: string | null;
  registered_agent: string | null;
  source_agency: string;
  synced_at: string;
}

export interface SearchResult {
  total: number;
  count: number;
  limit: number;
  offset: number;
  filings: Filing[];
  filters: Record<string, unknown>;
}

export interface EntityResult {
  source: 'cache' | 'live' | string;
  entity: Filing;
}

export interface StateFilingCount {
  state: FilingState;
  filings: number;
  latest_formation_date: string | null;
}

export interface EntityTypeCount {
  entity_type: EntityType | string;
  filings: number;
}

export interface StatsResult {
  window_days: number;
  since: string | null;
  state_filter: string | null;
  total_filings: number;
  by_state: StateFilingCount[];
  by_entity_type: EntityTypeCount[];
}

export interface StateCoverage {
  state: FilingState;
  name: string;
  source_agency: string;
  cached_filings: number;
  latest_formation_date: string | null;
  last_sync_at: string | null;
  last_sync_rows: number;
  last_sync_ok: boolean;
}

export interface StatesResult {
  count: number;
  states: StateCoverage[];
  data_notice: string | null;
}

export interface Health {
  status: string;
  supported_states: number;
  states_loaded: number;
  total_filings: number;
  last_sync: string;
}

export interface SearchParams {
  state?: FilingState | string;
  q?: string;
  entityType?: EntityType | string;
  status?: FilingStatus | string;
  city?: string;
  since?: string;
  until?: string;
  days?: number;
  limit?: number;
  offset?: number;
}

export interface ClientOptions {
  apiKey?: string;
  baseUrl?: string;
  healthBaseUrl?: string;
  fetchImpl?: typeof fetch;
  timeoutMs?: number;
}

export class UsBusinessFilingsError extends Error {
  status: number | null;
  detail: string;
  hint: string;
  constructor(message: string, options?: { status?: number | null; detail?: string; hint?: string });
}

export const ZYLA_API_BASE: string;
export const ORIGIN_BASE: string;
export const SUPPORTED_STATES: readonly FilingState[];
export const ENTITY_TYPES: readonly EntityType[];
export const STATUSES: readonly FilingStatus[];
export const ENDPOINTS: Readonly<Record<'search' | 'entity' | 'stats' | 'states', string>>;
export const BUYER_URL: string;

export class UsBusinessFilingsClient {
  apiKey: string;
  baseUrl: string;
  healthBaseUrl: string;
  constructor(options?: ClientOptions);
  buildUrl(path: string, params?: Record<string, unknown>): string;
  requestJson(url: string, options?: { auth?: boolean }): Promise<Record<string, unknown>>;
  searchFilings(params?: SearchParams): Promise<SearchResult>;
  getEntity(params: { state: FilingState | string; entityId: string; live?: boolean }): Promise<EntityResult>;
  getStats(params?: { state?: FilingState | string; days?: number }): Promise<StatsResult>;
  listStates(): Promise<StatesResult>;
  health(): Promise<Health>;
  iterFilings(params?: SearchParams & { pageSize?: number; maxOffset?: number }): AsyncGenerator<Filing, void, void>;
}
