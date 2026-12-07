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

  const families = (siteData.families || [])
    .map((f: any) => ({
      slug: String(f.slug),
      name: String(f.name),
      inner: toCanonical(f.inner_shape),
      container: toCanonical(f.container_shape),
      tier: String(f.tier || 'benchmark'),
      maxN: 100,
    }))
    .sort((a: any, b: any) => a.slug.localeCompare(b.slug));

  const snapshot: Record<string, [number | null, boolean, string]> = {};
  for (const p of siteData.problems || []) {
    const inner = toCanonical(p.inner_shape);
    const container = toCanonical(p.container_shape);
    const canonicalId = `${p.N}_${inner}_in_${container}`;
    const bestMetric = p.our_best_metric ?? p.known_value ?? null;
    snapshot[canonicalId] = [
      typeof bestMetric === 'number' ? bestMetric : null,
      Boolean(p.solution),
      String(p.status || 'unattempted'),
    ];
  }

  return new Response(JSON.stringify({ families, snapshot }), {
    headers: { 'Content-Type': 'application/json' },
  });
};
