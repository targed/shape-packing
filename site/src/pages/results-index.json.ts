import type { APIRoute } from 'astro';
import fs from 'node:fs';
import path from 'node:path';
import { parseFamilySlug } from '../lib/visualization/shape_badge';
import { parseShapeToken } from '../lib/visualization/render_packing';
import { loadLeanBadgeMap } from '../lib/lean_proofs';

export const GET: APIRoute = () => {
  const siteData = JSON.parse(
    fs.readFileSync(path.resolve(process.cwd(), 'src/data/site_data.json'), 'utf-8')
  );

  const familyNameBySlug = new Map<string, string>();
  for (const f of siteData.families || []) {
    if (f && f.slug) {
      familyNameBySlug.set(String(f.slug), String(f.name || f.slug));
    }
  }

  const leanBadgeByProblemId = loadLeanBadgeMap();

  const compactIndex = (siteData.problems || []).map((p: any) => {
    const innerToken = p.inner_shape || parseFamilySlug(p.problem_family).inner;
    const containerToken = p.container_shape || parseFamilySlug(p.problem_family).container;
    const id = `${p.N}_${String(parseShapeToken(innerToken)).toUpperCase()}_in_${String(parseShapeToken(containerToken)).toUpperCase()}`;
    const hasCoords = Boolean(
      typeof p.has_coords === 'boolean'
        ? p.has_coords
        : p.solution && Array.isArray(p.solution.values) && p.solution.values.length > 0
    );
    const hasBest = typeof p.our_best_metric === 'number' && Number.isFinite(p.our_best_metric);
    const isFirstSolve = Boolean(
      p.comparison_status === 'first_solve' ||
        ((p.comparison_status === 'no_best_known' || p.comparison_status === 'frontier_best') &&
          p.attempted &&
          hasBest)
    );
    const benchmarkType = String(p.status || 'unattempted');

    return {
      id,
      problem_family: p.problem_family,
      family_name: familyNameBySlug.get(String(p.problem_family)) || String(p.problem_family),
      N: p.N,
      inner_token: innerToken,
      container_token: containerToken,
      known_value: p.known_value ?? null,
      our_best_metric: p.our_best_metric ?? null,
      our_best_s: p.our_best_s ?? null,
      diff: p.diff ?? null,
      closeness_pct: p.closeness_pct ?? null,
      status: benchmarkType,
      benchmark_type: benchmarkType,
      attempted: Boolean(p.attempted),
      comparison_status: p.comparison_status,
      first_solve: isFirstSolve,
      tier: p.tier || 'benchmark',
      priority_rank: p.priority_rank ?? null,
      has_coords: hasCoords,
      has_solution: hasCoords,
      source_url: p.source_url ?? null,
      source_note: p.source_note ?? null,
      verification_tier: p.verification_tier ?? null,
      lean_badge: leanBadgeByProblemId.get(id) ?? null,
      ai_model: p.ai_model ?? null,
      ai_harness: p.ai_harness ?? null,
    };
  });

  return new Response(JSON.stringify(compactIndex), {
    headers: { 'Content-Type': 'application/json' },
  });
};
