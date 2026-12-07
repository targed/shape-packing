import type { APIRoute } from 'astro';
import fs from 'node:fs';
import path from 'node:path';
import { parseFamilySlug } from '../lib/visualization/shape_badge';
import { parseShapeToken } from '../lib/visualization/render_packing';

export const GET: APIRoute = () => {
  const siteData = JSON.parse(
    fs.readFileSync(path.resolve(process.cwd(), 'src/data/site_data.json'), 'utf-8')
  );

  const compactIndex = (siteData.problems || []).map((p: any) => {
    const innerToken = p.inner_shape || parseFamilySlug(p.problem_family).inner;
    const containerToken = p.container_shape || parseFamilySlug(p.problem_family).container;
    const id = `${p.N}_${String(parseShapeToken(innerToken)).toUpperCase()}_in_${String(parseShapeToken(containerToken)).toUpperCase()}`;
    return {
      id,
      problem_family: p.problem_family,
      N: p.N,
      inner_token: innerToken,
      container_token: containerToken,
      known_value: p.known_value ?? null,
      our_best_metric: p.our_best_metric ?? null,
      our_best_s: p.our_best_s ?? null,
      diff: p.diff ?? null,
      closeness_pct: p.closeness_pct ?? null,
      status: p.status,
      attempted: Boolean(p.attempted),
      comparison_status: p.comparison_status,
      tier: p.tier || 'benchmark',
      priority_rank: p.priority_rank ?? null,
      has_solution: Boolean(p.solution),
      source_url: p.source_url ?? null,
      source_note: p.source_note ?? null,
    };
  });

  return new Response(JSON.stringify(compactIndex), {
    headers: { 'Content-Type': 'application/json' },
  });
};
