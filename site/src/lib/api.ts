// site/src/lib/api.ts

export interface ClusterStats {
  total_problems: number;
  active_workers: number;
  total_workers?: number;
  total_attempts: number;
  records_broken: number;
  tighter_bounds?: number;
  first_solves?: number;
  with_coords?: number;
  flagged_anomalies?: number;
  verified_solutions: number;
}

export type ClientType = 'native' | 'wasm' | 'python' | 'web' | 'agent';

export interface LeaderboardEntry {
  username: string;
  total_attempts: number;
  records_broken: number;
  tighter_bounds?: number;
  client_types?: string[];
  worker_count?: number;
  last_seen_at?: string | null;
  is_active?: boolean;
}

export interface RecentSolution {
  id: number;
  problem_id: string;
  n: number;
  inner_token: string;
  container_token: string;
  metric_s: number;
  reference_s?: number;
  diff?: number;
  is_current_record: boolean;
  worker_username: string;
  source_note?: string | null;
  source_url?: string | null;
  verified_at: string;
}

export interface ApiResult<T> {
  ok: boolean;
  data?: T;
  error?: string;
}

export const DEFAULT_COORDINATOR_URL =
  'https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net';

export const DEFAULT_FETCH_TIMEOUT_MS = 12_000;

export const OFFICIAL_COORDINATOR_ORIGINS = new Set([
  DEFAULT_COORDINATOR_URL,
  'http://localhost:8000',
  'http://127.0.0.1:8000',
]);

export function validateCoordinatorUrl(
  raw: string | null | undefined,
  options: { allowCustomHttps?: boolean } = {}
): string | null {
  if (!raw || typeof raw !== 'string') return null;
  try {
    const parsed = new URL(raw.trim());
    if (parsed.username || parsed.password) return null;
    const isLoopbackHttp =
      parsed.protocol === 'http:' &&
      (parsed.hostname === 'localhost' || parsed.hostname === '127.0.0.1');
    if (options.allowCustomHttps) {
      if (parsed.protocol === 'https:' || isLoopbackHttp) {
        return parsed.origin;
      }
      return null;
    }
    if (OFFICIAL_COORDINATOR_ORIGINS.has(parsed.origin)) {
      return parsed.origin;
    }
    return null;
  } catch {
    return null;
  }
}

export function getDefaultCoordinatorUrl(): string {
  if (typeof window !== 'undefined') {
    const params = new URLSearchParams(window.location.search);
    const queryOverride = validateCoordinatorUrl(params.get('coordinator'), {
      allowCustomHttps: false,
    });
    if (queryOverride) {
      return queryOverride;
    }
    const stored = validateCoordinatorUrl(
      window.localStorage.getItem('shape_packing_coordinator_url'),
      { allowCustomHttps: true }
    );
    if (stored) {
      return stored;
    }
  }
  return DEFAULT_COORDINATOR_URL;
}

export async function fetchClusterStats(
  baseUrl?: string,
  fetchFn: typeof fetch = fetch
): Promise<ApiResult<ClusterStats>> {
  const url = `${baseUrl || getDefaultCoordinatorUrl()}/api/v1/stats`;
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timeoutId = controller ? setTimeout(() => controller.abort(), DEFAULT_FETCH_TIMEOUT_MS) : null;
  try {
    const response = await fetchFn(url, { signal: controller ? controller.signal : undefined });

    if (!response.ok) {
      return { ok: false, error: `HTTP ${response.status}: ${response.statusText}` };
    }
    const raw = (await response.json()) as any;
    const data: ClusterStats = {
      total_problems: Number(raw.total_problems || 0),
      active_workers: Number(raw.active_workers || 0),
      total_workers: Number(raw.total_workers || 0),
      total_attempts: Number(raw.total_attempts ?? raw.total_cluster_attempts ?? 0),
      records_broken: Number(raw.records_broken ?? raw.total_records_broken ?? 0),
      tighter_bounds:
        raw.tighter_bounds !== undefined && raw.tighter_bounds !== null
          ? Number(raw.tighter_bounds)
          : undefined,
      first_solves:
        raw.first_solves !== undefined && raw.first_solves !== null
          ? Number(raw.first_solves)
          : undefined,
      with_coords:
        raw.with_coords !== undefined && raw.with_coords !== null
          ? Number(raw.with_coords)
          : undefined,
      flagged_anomalies:
        raw.flagged_anomalies !== undefined && raw.flagged_anomalies !== null
          ? Number(raw.flagged_anomalies)
          : undefined,
      verified_solutions: Number(raw.verified_solutions ?? 0),
    };
    return { ok: true, data };
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : String(err);
    return { ok: false, error: message };
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
  }
}

export async function fetchLeaderboard(
  baseUrl?: string,
  fetchFn: typeof fetch = fetch
): Promise<ApiResult<LeaderboardEntry[]>> {
  const url = `${baseUrl || getDefaultCoordinatorUrl()}/api/v1/leaderboard`;
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timeoutId = controller ? setTimeout(() => controller.abort(), DEFAULT_FETCH_TIMEOUT_MS) : null;
  try {
    const response = await fetchFn(url, { signal: controller ? controller.signal : undefined });

    if (!response.ok) {
      return { ok: false, error: `HTTP ${response.status}: ${response.statusText}` };
    }
    const raw = (await response.json()) as any[];
    const data: LeaderboardEntry[] = (Array.isArray(raw) ? raw : []).map((entry) => ({
      username: String(entry.username || 'anonymous'),
      total_attempts: Number(entry.total_attempts || 0),
      records_broken: Number(entry.records_broken || 0),
      tighter_bounds:
        entry.tighter_bounds !== undefined && entry.tighter_bounds !== null
          ? Number(entry.tighter_bounds)
          : undefined,
      client_types: Array.isArray(entry.client_types)
        ? entry.client_types.map(String)
        : undefined,
      worker_count:
        entry.worker_count !== undefined && entry.worker_count !== null
          ? Number(entry.worker_count)
          : undefined,
      last_seen_at:
        entry.last_seen_at !== undefined
          ? (typeof entry.last_seen_at === 'string' ? entry.last_seen_at : null)
          : undefined,
      is_active:
        entry.is_active !== undefined && entry.is_active !== null
          ? Boolean(entry.is_active)
          : undefined,
    }));
    return { ok: true, data };
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : String(err);
    return { ok: false, error: message };
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
  }
}

export async function fetchRecentSolutions(
  limit: number = 20,
  baseUrl?: string,
  fetchFn: typeof fetch = fetch
): Promise<ApiResult<RecentSolution[]>> {
  const url = `${baseUrl || getDefaultCoordinatorUrl()}/api/v1/recent_solutions?limit=${limit}`;
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timeoutId = controller ? setTimeout(() => controller.abort(), DEFAULT_FETCH_TIMEOUT_MS) : null;
  try {
    const response = await fetchFn(url, { signal: controller ? controller.signal : undefined });

    if (!response.ok) {
      return { ok: false, error: `HTTP ${response.status}: ${response.statusText}` };
    }
    const raw = (await response.json()) as any[];
    const data: RecentSolution[] = (Array.isArray(raw) ? raw : []).map((entry) => ({
      id: Number(entry.id || 0),
      problem_id: String(entry.problem_id || ''),
      n: Number(entry.n || 0),
      inner_token: String(entry.inner_token || ''),
      container_token: String(entry.container_token || ''),
      metric_s: Number(entry.metric_s || 0),
      reference_s: entry.reference_s !== null && entry.reference_s !== undefined ? Number(entry.reference_s) : undefined,
      diff: entry.diff !== null && entry.diff !== undefined ? Number(entry.diff) : undefined,
      is_current_record: Boolean(entry.is_current_record),
      worker_username: String(entry.worker_username || 'anonymous'),
      source_note: typeof entry.source_note === 'string' && entry.source_note.trim() ? entry.source_note.trim() : null,
      source_url: typeof entry.source_url === 'string' && entry.source_url.trim() ? entry.source_url.trim() : null,
      verified_at: String(entry.verified_at || ''),
    }));
    return { ok: true, data };
  } catch (err: unknown) {
    const message = err instanceof Error ? err.message : String(err);
    return { ok: false, error: message };
  } finally {
    if (timeoutId) clearTimeout(timeoutId);
  }
}
