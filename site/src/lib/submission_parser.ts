import {
  parseShapeToken,
  getUnitShapeVertices,
  getRegularPolygonVertices,
  transformPoint,
  type PolygonPoint,
} from './visualization/render_packing.ts';

export type AngleUnit = 'rad' | 'deg';
export type ScaleMode = 'native' | 'unit_container';

export interface ParseOptions {
  angleUnit?: AngleUnit;
  scaleMode?: ScaleMode;
  unitInnerScale?: number | null;
  innerToken?: string | number;
  containerToken?: string | number;
}

export interface ParsedPackingResult {
  ok: boolean;
  format?: 'values_json' | 'positions_json' | 'json_array' | 'table_text';
  n: number;
  values: number[];
  metricS: number | null;
  containerS: number | null;
  problemHint: string | null;
  innerTokenHint: string | null;
  containerTokenHint: string | null;
  sourceNoteHint: string | null;
  warnings: string[];
  error?: string;
}

export interface FilenameProblemHint {
  problemId: string | null;
  familySlug: string | null;
  n: number | null;
}

const PACKOMANIA_PREFIX_FAMILY: Record<string, string> = {
  chp: 'CIRCLE_in_7',
  coc: 'CIRCLE_in_8',
  cno: 'CIRCLE_in_9',
  cdc: 'CIRCLE_in_10',
  csc: 'CIRCLE_in_SEMICIRCLE',
  ccq: 'CIRCLE_in_QUADRANT',
  crc: 'CIRCLE_in_DOMINO',
  cci: 'CIRCLE_in_CIRCLE',
  csq: 'CIRCLE_in_4',
  ctri: 'CIRCLE_in_3',
};

export function canonicalTokenString(raw: unknown): string | null {
  if (raw === undefined || raw === null || String(raw).trim() === '') return null;
  const parsed = parseShapeToken(raw);
  return String(parsed).toUpperCase();
}

export function inferProblemFromFilename(filename: string): FilenameProblemHint {
  const base = filename.replace(/^.*[\\/]/, '').replace(/\.[^.]+$/, '');
  const fullMatch = base.match(/(?:^|[^a-zA-Z0-9])(\d+)_([a-zA-Z0-9-]+)_in_([a-zA-Z0-9-]+)(?:$|[^a-zA-Z0-9])/i);
  if (fullMatch) {
    const n = parseInt(fullMatch[1], 10);
    const inner = canonicalTokenString(fullMatch[2]);
    const container = canonicalTokenString(fullMatch[3]);
    if (n > 0 && inner && container) {
      const familySlug = `${inner}_in_${container}`;
      return { problemId: `${n}_${familySlug}`, familySlug, n };
    }
  }

  const packoMatch = base.match(/^([a-z]{3,4})_?(\d+)$/i);
  if (packoMatch) {
    const fam = PACKOMANIA_PREFIX_FAMILY[packoMatch[1].toLowerCase()];
    const n = parseInt(packoMatch[2], 10);
    if (fam && n > 0) {
      return { problemId: `${n}_${fam}`, familySlug: fam, n };
    }
  }

  return { problemId: null, familySlug: null, n: null };
}

export function computeMetricFromContainerS(
  S: number,
  innerToken: string | number,
  containerToken: string | number
): number {
  if (!Number.isFinite(S) || S <= 0) return 0;
  const iToken = parseShapeToken(innerToken);
  const cToken = parseShapeToken(containerToken);

  if (cToken === 'L' && iToken === 'L') {
    return S;
  }

  const iScale = typeof iToken === 'number' && iToken >= 3 ? 2.0 * Math.sin(Math.PI / iToken) : 1.0;
  let cMetric: number;
  if (cToken === 'L') {
    cMetric = (iToken === 4 || iToken === 'CIRCLE') ? S * 2.0 : S;
  } else if (typeof cToken === 'number' && cToken >= 3) {
    cMetric = S * 2.0 * Math.sin(Math.PI / cToken);
  } else {
    cMetric = S;
  }
  return cMetric / iScale;
}

function pointInPolygon(pt: PolygonPoint, poly: PolygonPoint[]): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i].x;
    const yi = poly[i].y;
    const xj = poly[j].x;
    const yj = poly[j].y;
    const intersect =
      yi > pt.y !== yj > pt.y &&
      pt.x < ((xj - xi) * (pt.y - yi)) / (yj - yi + 1e-18) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function minCircleDistanceToSegments(cx: number, cy: number, poly: PolygonPoint[]): number {
  let minDist = Infinity;
  for (let i = 0; i < poly.length; i++) {
    const a = poly[i];
    const b = poly[(i + 1) % poly.length];
    const abx = b.x - a.x;
    const aby = b.y - a.y;
    const len2 = abx * abx + aby * aby;
    const t = len2 > 0 ? Math.max(0, Math.min(1, ((cx - a.x) * abx + (cy - a.y) * aby) / len2)) : 0;
    const px = a.x + t * abx;
    const py = a.y + t * aby;
    minDist = Math.min(minDist, Math.hypot(cx - px, cy - py));
  }
  return minDist;
}

export function estimateMinimalEnclosingScale(
  values: number[],
  innerToken: string | number,
  containerToken: string | number
): { S: number; metricS: number; flatEdgeViolation: boolean } {
  const n = Math.floor(values.length / 3);
  if (n <= 0) {
    return {
      S: 1.0,
      metricS: computeMetricFromContainerS(1.0, innerToken, containerToken),
      flatEdgeViolation: false,
    };
  }

  const iToken = parseShapeToken(innerToken);
  const cToken = parseShapeToken(containerToken);
  const isInnerCircle = iToken === 'CIRCLE';
  const unitInner = isInnerCircle ? null : (getUnitShapeVertices(iToken) || getRegularPolygonVertices(3, 1.0, 0));

  const points: PolygonPoint[] = [];
  const centers: PolygonPoint[] = [];
  for (let i = 0; i < n; i++) {
    const cx = values[i * 3];
    const cy = values[i * 3 + 1];
    const a = values[i * 3 + 2];
    centers.push({ x: cx, y: cy });
    if (!isInnerCircle && unitInner) {
      for (const v of unitInner) {
        points.push(transformPoint(v, cx, cy, a));
      }
    }
  }

  let requiredS = 0.0;
  let flatEdgeViolation = false;
  if (cToken === 'CIRCLE' || cToken === 'SEMICIRCLE' || cToken === 'QUADRANT') {
    if (isInnerCircle) {
      for (const c of centers) {
        if (cToken === 'SEMICIRCLE' && c.y - 1.0 < -1e-6) {
          flatEdgeViolation = true;
        }
        if (cToken === 'QUADRANT' && (c.x - 1.0 < -1e-6 || c.y - 1.0 < -1e-6)) {
          flatEdgeViolation = true;
        }
        requiredS = Math.max(requiredS, Math.hypot(c.x, c.y) + 1.0);
      }
    } else {
      for (const p of points) {
        if (cToken === 'SEMICIRCLE' && p.y < -1e-6) {
          flatEdgeViolation = true;
        }
        if (cToken === 'QUADRANT' && (p.x < -1e-6 || p.y < -1e-6)) {
          flatEdgeViolation = true;
        }
        requiredS = Math.max(requiredS, Math.hypot(p.x, p.y));
      }
    }
  } else if (cToken === 'L') {
    const unitL = getUnitShapeVertices('L')!;
    const fitsAtScale = (s: number): boolean => {
      if (s <= 0) return false;
      const invS = 1.0 / s;
      if (isInnerCircle) {
        const margin = invS;
        for (const c of centers) {
          const scaledCenter = { x: c.x * invS, y: c.y * invS };
          if (!pointInPolygon(scaledCenter, unitL)) return false;
          if (minCircleDistanceToSegments(scaledCenter.x, scaledCenter.y, unitL) < margin - 1e-12) return false;
        }
        return true;
      }
      for (const p of points) {
        if (!pointInPolygon({ x: p.x * invS, y: p.y * invS }, unitL)) return false;
      }
      return true;
    };

    let lo = 0.01;
    let hi = 2.0;
    while (!fitsAtScale(hi) && hi < 1e6) hi *= 2.0;
    for (let iter = 0; iter < 56; iter++) {
      const mid = 0.5 * (lo + hi);
      if (fitsAtScale(mid)) hi = mid;
      else lo = mid;
    }
    requiredS = hi;
  } else {
    const unitContainer = getUnitShapeVertices(cToken) || getRegularPolygonVertices(4, 1.0, 0);
    // Measure outward support against each convex container edge
    for (let i = 0; i < unitContainer.length; i++) {
      const a = unitContainer[i];
      const b = unitContainer[(i + 1) % unitContainer.length];
      const ex = b.x - a.x;
      const ey = b.y - a.y;
      const len = Math.hypot(ex, ey);
      if (len <= 0) continue;
      // Pick outward normal assuming origin (0,0) lies inside unitContainer
      let nx = ey / len;
      let ny = -ex / len;
      let edgeDist = a.x * nx + a.y * ny;
      if (edgeDist < 0) {
        nx = -nx;
        ny = -ny;
        edgeDist = -edgeDist;
      }
      if (edgeDist <= 1e-12) continue;

      if (isInnerCircle) {
        for (const c of centers) {
          requiredS = Math.max(requiredS, (c.x * nx + c.y * ny + 1.0) / edgeDist);
        }
      } else {
        for (const p of points) {
          requiredS = Math.max(requiredS, (p.x * nx + p.y * ny) / edgeDist);
        }
      }
    }
  }

  const finalS = requiredS > 0 ? requiredS : 1.0;
  return {
    S: finalS,
    metricS: computeMetricFromContainerS(finalS, iToken, cToken),
    flatEdgeViolation,
  };
}

function finalizeCoordinates(
  rawTriples: number[][],
  options: ParseOptions,
  rawMetricS: number | null,
  rawContainerS: number | null,
  innerHint: string | null,
  containerHint: string | null
): { values: number[]; metricS: number | null; containerS: number | null; warnings: string[] } {
  const warnings: string[] = [];
  const angleFactor = options.angleUnit === 'deg' ? Math.PI / 180.0 : 1.0;

  let coordScale = 1.0;
  let metricS = rawMetricS;
  let containerS = rawContainerS;

  if (options.scaleMode === 'unit_container') {
    const innerScale = options.unitInnerScale;
    if (!innerScale || !Number.isFinite(innerScale) || innerScale <= 0) {
      warnings.push('Unit container mode selected: provide inner unit radius/scale (r) or verify scale manually.');
    } else {
      coordScale = 1.0 / innerScale;
      if (metricS === null) {
        const cTok = options.containerToken ?? containerHint ?? 'CIRCLE';
        const iTok = options.innerToken ?? innerHint ?? 'CIRCLE';
        metricS = computeMetricFromContainerS(coordScale, iTok, cTok);
        containerS = coordScale;
      }
    }
  }

  const values: number[] = [];
  for (const row of rawTriples) {
    values.push(row[0] * coordScale, row[1] * coordScale, (row[2] ?? 0) * angleFactor);
  }

  return { values, metricS, containerS, warnings };
}

function isSequentialIndexColumn(rows: number[][]): boolean {
  if (rows.length < 2) return false;
  const first = rows[0][0];
  if (first !== 0 && first !== 1) return false;
  for (let i = 0; i < rows.length; i++) {
    if (rows[i][0] !== first + i) return false;
  }
  return true;
}

export function parsePackingSubmission(rawText: string, options: ParseOptions = {}): ParsedPackingResult {
  const trimmed = (rawText || '').trim();
  if (!trimmed) {
    return {
      ok: false,
      n: 0,
      values: [],
      metricS: null,
      containerS: null,
      problemHint: null,
      innerTokenHint: null,
      containerTokenHint: null,
      sourceNoteHint: null,
      warnings: [],
      error: 'Input is empty. Paste packing JSON or coordinate rows, or drop solution files.',
    };
  }

  if (trimmed.startsWith('{') || trimmed.startsWith('[')) {
    try {
      const data = JSON.parse(trimmed);
      if (Array.isArray(data)) {
        if (data.length === 0) {
          throw new Error('JSON array is empty.');
        }
        const triples: number[][] = [];
        if (typeof data[0] === 'number') {
          if (data.length % 3 !== 0) {
            throw new Error(`Flat numeric JSON array length (${data.length}) must be divisible by 3.`);
          }
          for (let i = 0; i < data.length; i += 3) {
            triples.push([Number(data[i]), Number(data[i + 1]), Number(data[i + 2])]);
          }
        } else if (Array.isArray(data[0])) {
          for (const row of data) {
            if (!Array.isArray(row) || (row.length !== 2 && row.length !== 3)) {
              throw new Error('Nested array items must have 2 [x, y] or 3 [x, y, theta] numbers.');
            }
            triples.push([Number(row[0]), Number(row[1]), row.length === 3 ? Number(row[2]) : 0]);
          }
        } else if (typeof data[0] === 'object' && data[0] !== null) {
          for (const item of data) {
            const x = Number(item.cx ?? item.x);
            const y = Number(item.cy ?? item.y);
            const a = Number(item.a ?? item.angle ?? item.theta ?? 0);
            if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(a)) {
              throw new Error('Object array entries must provide finite x/cx and y/cy coordinates.');
            }
            triples.push([x, y, a]);
          }
        } else {
          throw new Error('Unsupported JSON array structure.');
        }

        const fin = finalizeCoordinates(triples, options, null, null, null, null);
        return {
          ok: true,
          format: 'json_array',
          n: triples.length,
          values: fin.values,
          metricS: fin.metricS,
          containerS: fin.containerS,
          problemHint: null,
          innerTokenHint: null,
          containerTokenHint: null,
          sourceNoteHint: null,
          warnings: fin.warnings,
        };
      }

      if (typeof data === 'object' && data !== null) {
        const innerHint = canonicalTokenString(data.inner_token ?? data.inner_sides ?? data.nsi);
        const containerHint = canonicalTokenString(data.container_token ?? data.container_sides ?? data.nsc);
        let problemHint: string | null = typeof data.problem_id === 'string' && data.problem_id.trim()
          ? data.problem_id.trim()
          : typeof data.problem === 'string' && data.problem.trim()
            ? data.problem.trim()
            : null;
        const sourceNoteHint = typeof data.source_note === 'string' && data.source_note.trim() ? data.source_note.trim() : null;
        const rawS = Number.isFinite(Number(data.S)) && Number(data.S) > 0 ? Number(data.S) : null;
        const rawMetric = Number.isFinite(Number(data.final_metric)) && Number(data.final_metric) > 0
          ? Number(data.final_metric)
          : Number.isFinite(Number(data.s)) && Number(data.s) > 0
            ? Number(data.s)
            : null;

        if (Array.isArray(data.values)) {
          if (data.values.length < 3 || data.values.length % 3 !== 0) {
            throw new Error(`Expected 'values' length divisible by 3, got ${data.values.length}.`);
          }
          const triples: number[][] = [];
          for (let i = 0; i < data.values.length; i += 3) {
            const x = Number(data.values[i]);
            const y = Number(data.values[i + 1]);
            const a = Number(data.values[i + 2]);
            if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(a)) {
              throw new Error('All coordinates in values array must be finite numbers.');
            }
            triples.push([x, y, a]);
          }
          if (!problemHint && innerHint && containerHint) {
            problemHint = `${triples.length}_${innerHint}_in_${containerHint}`;
          }
          const computedMetric = rawMetric ?? (rawS && innerHint && containerHint
            ? computeMetricFromContainerS(rawS, innerHint, containerHint)
            : null);
          const fin = finalizeCoordinates(triples, options, computedMetric, rawS, innerHint, containerHint);
          return {
            ok: true,
            format: 'values_json',
            n: triples.length,
            values: fin.values,
            metricS: fin.metricS,
            containerS: fin.containerS,
            problemHint,
            innerTokenHint: innerHint,
            containerTokenHint: containerHint,
            sourceNoteHint,
            warnings: fin.warnings,
          };
        }

        if (Array.isArray(data.positions)) {
          if (data.positions.length === 0) {
            throw new Error("'positions' array is empty.");
          }
          const triples: number[][] = data.positions.map((p: Record<string, unknown>) => {
            const x = Number(p.cx ?? p.x);
            const y = Number(p.cy ?? p.y);
            const a = Number(p.a ?? p.angle ?? p.theta ?? 0);
            if (!Number.isFinite(x) || !Number.isFinite(y) || !Number.isFinite(a)) {
              throw new Error("Each entry in 'positions' must include finite cx/x and cy/y.");
            }
            return [x, y, a];
          });
          if (!problemHint && innerHint && containerHint) {
            problemHint = `${triples.length}_${innerHint}_in_${containerHint}`;
          }
          const computedMetric = rawMetric ?? (rawS && innerHint && containerHint
            ? computeMetricFromContainerS(rawS, innerHint, containerHint)
            : null);
          const fin = finalizeCoordinates(triples, options, computedMetric, rawS, innerHint, containerHint);
          return {
            ok: true,
            format: 'positions_json',
            n: triples.length,
            values: fin.values,
            metricS: fin.metricS,
            containerS: fin.containerS,
            problemHint,
            innerTokenHint: innerHint,
            containerTokenHint: containerHint,
            sourceNoteHint,
            warnings: fin.warnings,
          };
        }
      }
      throw new Error('JSON must contain values[], positions[], or a coordinate array.');
    } catch (err) {
      return {
        ok: false,
        n: 0,
        values: [],
        metricS: null,
        containerS: null,
        problemHint: null,
        innerTokenHint: null,
        containerTokenHint: null,
        sourceNoteHint: null,
        warnings: [],
        error: err instanceof Error ? err.message : String(err),
      };
    }
  }

  // Plain-text / CSV / TSV / whitespace coordinate table parser
  let problemHint: string | null = null;
  let rawMetric: number | null = null;
  let rawContainerS: number | null = null;
  let sourceNoteHint: string | null = null;
  const numericRows: number[][] = [];

  for (const rawLine of trimmed.split(/\r?\n/)) {
    const line = rawLine.trim();
    if (!line) continue;

    if (line.startsWith('#') || line.startsWith('//')) {
      const body = line.replace(/^[#/]+\s*/, '');
      const probMatch = body.match(/^(?:problem|problem_id)\s*[:=]\s*([a-zA-Z0-9_-]+)/i);
      if (probMatch) problemHint = probMatch[1];
      const metricMatch = body.match(/^(?:s|final_metric|metric)\s*[:=]\s*([0-9.eE+-]+)/i);
      if (metricMatch) {
        const val = Number(metricMatch[1]);
        if (Number.isFinite(val) && val > 0) rawMetric = val;
      }
      const scaleMatch = body.match(/^(?:container_s|scale)\s*[:=]\s*([0-9.eE+-]+)/i);
      if (scaleMatch) {
        const val = Number(scaleMatch[1]);
        if (Number.isFinite(val) && val > 0) rawContainerS = val;
      }
      const sourceMatch = body.match(/^(?:source|credit|author)\s*[:=]\s*(.+)$/i);
      if (sourceMatch) sourceNoteHint = sourceMatch[1].trim();
      continue;
    }

    // Strip inline comments
    const dataPart = line.split('#')[0].trim();
    if (!dataPart) continue;
    const tokens = dataPart.split(/[\s,;]+/).filter(Boolean);
    const nums = tokens.map(Number);
    if (nums.some((v) => !Number.isFinite(v))) {
      // Allow single non-numeric CSV header row
      if (numericRows.length === 0) continue;
      return {
        ok: false,
        n: 0,
        values: [],
        metricS: null,
        containerS: null,
        problemHint,
        innerTokenHint: null,
        containerTokenHint: null,
        sourceNoteHint,
        warnings: [],
        error: `Non-numeric coordinate row: "${line.slice(0, 60)}"`,
      };
    }
    if (nums.length < 2 || nums.length > 4) {
      return {
        ok: false,
        n: 0,
        values: [],
        metricS: null,
        containerS: null,
        problemHint,
        innerTokenHint: null,
        containerTokenHint: null,
        sourceNoteHint,
        warnings: [],
        error: `Expected 2, 3, or 4 columns per row (got ${nums.length}): "${line.slice(0, 60)}"`,
      };
    }
    numericRows.push(nums);
  }

  if (numericRows.length === 0) {
    return {
      ok: false,
      n: 0,
      values: [],
      metricS: null,
      containerS: null,
      problemHint,
      innerTokenHint: null,
      containerTokenHint: null,
      sourceNoteHint,
      warnings: [],
      error: 'No numeric coordinate rows found.',
    };
  }

  const colCount = numericRows[0].length;
  if (numericRows.some((r) => r.length !== colCount)) {
    return {
      ok: false,
      n: 0,
      values: [],
      metricS: null,
      containerS: null,
      problemHint,
      innerTokenHint: null,
      containerTokenHint: null,
      sourceNoteHint,
      warnings: [],
      error: 'Inconsistent column count across coordinate rows.',
    };
  }

  let triples: number[][];
  if (colCount === 2) {
    triples = numericRows.map((r) => [r[0], r[1], 0]);
  } else if (colCount === 4) {
    triples = numericRows.map((r) => [r[1], r[2], r[3]]);
  } else if (isSequentialIndexColumn(numericRows)) {
    // 3 columns with leading sequential integer index -> Packomania / i x y
    triples = numericRows.map((r) => [r[1], r[2], 0]);
  } else {
    triples = numericRows.map((r) => [r[0], r[1], r[2]]);
  }

  const fin = finalizeCoordinates(triples, options, rawMetric, rawContainerS, null, null);
  return {
    ok: true,
    format: 'table_text',
    n: triples.length,
    values: fin.values,
    metricS: fin.metricS,
    containerS: fin.containerS,
    problemHint,
    innerTokenHint: null,
    containerTokenHint: null,
    sourceNoteHint,
    warnings: fin.warnings,
  };
}

export function formatCoordinatesTable(values: number[], n: number): string {
  const lines: string[] = [];
  for (let i = 0; i < n; i++) {
    const cx = (values[i * 3] ?? 0).toFixed(12);
    const cy = (values[i * 3 + 1] ?? 0).toFixed(12);
    const a = (values[i * 3 + 2] ?? 0).toFixed(12);
    lines.push(`${cx} ${cy} ${a}`);
  }
  return lines.join('\n');
}
