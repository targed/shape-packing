// site/tests/api.test.js
import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import {
  DEFAULT_COORDINATOR_URL,
  DEFAULT_FETCH_TIMEOUT_MS,
  fetchClusterStats,
  fetchLeaderboard,
  fetchRecentSolutions,
  getDefaultCoordinatorUrl,
  validateCoordinatorUrl,
} from '../src/lib/api.ts';

describe('Coordinator API Client', () => {
  it('parses cluster stats response correctly', async () => {
    const mockFetch = async () => ({
      ok: true,
      json: async () => ({
        total_problems: 2249,
        active_workers: 4,
        total_cluster_attempts: 125000,
        total_records_broken: 3,
        tighter_bounds: 2,
        first_solves: 14,
        with_coords: 120,
        flagged_anomalies: 1,
        total_workers: 5,
      }),
    });

    const result = await fetchClusterStats('http://localhost:8000', mockFetch);
    assert.equal(result.ok, true);
    assert.equal(result.data.active_workers, 4);
    assert.equal(result.data.total_attempts, 125000);
    assert.equal(result.data.records_broken, 3);
    assert.equal(result.data.tighter_bounds, 2);
    assert.equal(result.data.first_solves, 14);
    assert.equal(result.data.with_coords, 120);
    assert.equal(result.data.flagged_anomalies, 1);
  });

  it('leaves optional cluster stats fields undefined when omitted by older coordinators', async () => {
    const mockFetch = async () => ({
      ok: true,
      json: async () => ({
        total_problems: 2249,
        active_workers: 1,
        total_attempts: 500,
        records_broken: 0,
      }),
    });

    const result = await fetchClusterStats('http://localhost:8000', mockFetch);
    assert.equal(result.ok, true);
    assert.equal(result.data.tighter_bounds, undefined);
    assert.equal(result.data.first_solves, undefined);
    assert.equal(result.data.with_coords, undefined);
    assert.equal(result.data.flagged_anomalies, undefined);
  });

  it('handles server offline gracefully with fallback status', async () => {
    const mockFailingFetch = async () => {
      throw new Error('Connection refused');
    };

    const result = await fetchClusterStats('http://localhost:8000', mockFailingFetch);
    assert.equal(result.ok, false);
    assert.match(result.error, /Connection refused/);
  });

  it('parses leaderboard rankings correctly', async () => {
    const mockFetch = async () => ({
      ok: true,
      json: async () => ([
        {
          username: 'targed',
          total_attempts: 90000,
          records_broken: 2,
          tighter_bounds: 1,
          client_types: ['native', 'python'],
          worker_count: 3,
          last_seen_at: '2026-12-25 06:00:00',
          is_active: true,
        },
        { username: 'worker-beta', total_attempts: 35000, records_broken: 1 },
      ]),
    });

    const result = await fetchLeaderboard('http://localhost:8000', mockFetch);
    assert.equal(result.ok, true);
    assert.equal(result.data.length, 2);
    assert.equal(result.data[0].username, 'targed');
    assert.equal(result.data[0].records_broken, 2);
    assert.equal(result.data[0].tighter_bounds, 1);
    assert.deepEqual(result.data[0].client_types, ['native', 'python']);
    assert.equal(result.data[0].worker_count, 3);
    assert.equal(result.data[0].last_seen_at, '2026-12-25 06:00:00');
    assert.equal(result.data[0].is_active, true);
    assert.equal(result.data[1].tighter_bounds, undefined);
    assert.equal(result.data[1].client_types, undefined);
    assert.equal(result.data[1].worker_count, undefined);
    assert.equal(result.data[1].last_seen_at, undefined);
    assert.equal(result.data[1].is_active, undefined);
  });

  it('parses recent solutions correctly', async () => {
    const mockFetch = async () => ({
      ok: true,
      json: async () => ([
        {
          id: 116,
          problem_id: '21_dominhex',
          n: 21,
          inner_token: 'DOMINO',
          container_token: '6',
          metric_s: 4.517339,
          reference_s: 4.5981,
          diff: -0.080761,
          is_current_record: true,
          worker_username: 'web_volunteer',
          source_note: 'Improved via annealing run',
          source_url: 'https://example.com/solution/116',
          verified_at: '2026-11-22 00:01:44',
        },
      ]),
    });

    const result = await fetchRecentSolutions(10, 'http://localhost:8000', mockFetch);
    assert.equal(result.ok, true);
    assert.equal(result.data.length, 1);
    assert.equal(result.data[0].problem_id, '21_dominhex');
    assert.equal(result.data[0].metric_s, 4.517339);
    assert.equal(result.data[0].worker_username, 'web_volunteer');
    assert.equal(result.data[0].is_current_record, true);
    assert.equal(result.data[0].source_note, 'Improved via annealing run');
    assert.equal(result.data[0].source_url, 'https://example.com/solution/116');
  });

  it('allows only official coordinator origins for query overrides and rejects unsafe schemes', () => {
    assert.equal(
      validateCoordinatorUrl('https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net/'),
      'https://shape-packing-ggd4d5e8c2ctggam.eastus-01.azurewebsites.net'
    );
    assert.equal(getDefaultCoordinatorUrl(), DEFAULT_COORDINATOR_URL);
    assert.ok(DEFAULT_FETCH_TIMEOUT_MS >= 10000);
    assert.equal(validateCoordinatorUrl('http://localhost:8000/api'), 'http://localhost:8000');
    assert.equal(validateCoordinatorUrl('https://evil.example.com'), null);
    assert.equal(validateCoordinatorUrl('javascript:alert(1)', { allowCustomHttps: true }), null);
    assert.equal(validateCoordinatorUrl('http://evil.example.com', { allowCustomHttps: true }), null);
    assert.equal(validateCoordinatorUrl('https://user:pass@custom.example.com', { allowCustomHttps: true }), null);
    assert.equal(validateCoordinatorUrl('https://custom.example.com/path', { allowCustomHttps: true }), 'https://custom.example.com');
  });
});
