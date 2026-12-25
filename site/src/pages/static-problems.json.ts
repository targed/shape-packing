import type { APIRoute } from 'astro';
import fs from 'node:fs';
import path from 'node:path';
import { parseShapeToken } from '../lib/visualization/render_packing';

function toCanonical(raw: unknown): string {
  return String(parseShapeToken(raw)).toUpperCase();
}

export const GET: APIRoute = () => {
  const siteData = JSON.parse(
    fs.readFileSync(path.resolve(process.cwd(), 'src/data/site_data.json'), 'utf-8')
  );

  const staticProblems: Record<string, Record<string, unknown>> = {};
  for (const p of siteData.problems || []) {
    const inner = toCanonical(p.inner_shape);
    const container = toCanonical(p.container_shape);
    const canonicalId = `${p.N}_${inner}_in_${container}`;
    const hasCoords = Boolean(
      typeof p.has_coords === 'boolean'
        ? p.has_coords
        : p.solution && Array.isArray(p.solution.values) && p.solution.values.length > 0
    );
    const benchmarkType = String(p.status || 'unattempted');
    const comparisonStatus = String(p.comparison_status || 'unattempted');
    const entry: Record<string, unknown> = {
      id: canonicalId,
      inner_token: inner,
      container_token: container,
      n: p.N,
      best_s: typeof p.our_best_metric === 'number' ? p.our_best_metric : null,
      reference_s:
        typeof p.best_value === 'number'
          ? p.best_value
          : typeof p.known_value === 'number'
            ? p.known_value
            : null,
      status: benchmarkType,
      benchmark_type: benchmarkType,
      comparison_status: comparisonStatus,
      tier: String(p.tier || 'benchmark'),
      total_attempts: Number(p.attempts || 0),
      closeness_pct: typeof p.closeness_pct === 'number' ? p.closeness_pct : null,
      density: typeof p.density === 'number' ? p.density : null,
      lower_bound_s: typeof p.lower_bound_s === 'number' ? p.lower_bound_s : null,
      source_url: p.source_url ?? null,
      source_note: p.source_note ?? null,
      worker_username: p.solution?.worker_username ?? p.worker_username ?? null,
      verified_at: p.solution?.verified_at ?? p.verified_at ?? null,
      has_coords: hasCoords,
    };
    if (p.solution && Array.isArray(p.solution.values) && p.solution.values.length > 0) {
      entry.coordinates = p.solution.values;
    }
    staticProblems[canonicalId] = entry;
  }

  return new Response(JSON.stringify(staticProblems), {
    headers: { 'Content-Type': 'application/json' },
  });
};
