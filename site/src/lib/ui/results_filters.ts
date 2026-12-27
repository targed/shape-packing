import { getDefaultCoordinatorUrl, DEFAULT_FETCH_TIMEOUT_MS } from '../api';
import { generateShapeBadgeSvg } from '../visualization/shape_badge';
import { inverseFriedmanMetric, parseShapeToken } from '../visualization/render_packing';

export const RECORD_MIN_IMPROVEMENT = 1e-5;
const CIRCLE_IN_8_INVERSION_PRODUCT = 2 * Math.sin(Math.PI / 8);
const ANOMALY_PRODUCT_TOL = 1e-3;

export interface CompactProblem {
  id: string;
  problem_family: string;
  family_name?: string;
  N: number;
  inner_token: string;
  container_token: string;
  known_value: number | null;
  our_best_metric: number | null;
  our_best_s: number | null;
  diff: number | null;
  closeness_pct: number | null;
  status: string;
  benchmark_type?: string;
  attempted: boolean;
  comparison_status: string;
  first_solve?: boolean;
  tier: string;
  priority_rank: number | null;
  has_coords?: boolean;
  has_solution: boolean;
  source_url: string | null;
  source_note: string | null;
  verification_tier?: string | null;
  lean_badge?: string | null;
}

export interface LiveProblemUpdate {
  id: string;
  canonical_id?: string;
  inner_token?: string;
  container_token?: string;
  n?: number;
  best_s?: number | null;
  reference_s?: number | null;
  status?: string | null;
  tier?: string | null;
  total_attempts?: number | null;
  has_coords?: boolean;
}

export interface LiveResultsPayload {
  summary?: {
    total_problems?: number;
    total_attempted?: number;
    tighter_bounds?: number;
    matches_best_known?: number;
    first_solves?: number;
    with_coords?: number;
    proved_optimal?: number;
    verified_solutions?: number;
    records_broken?: number;
  };
  priority_targets?: LiveProblemUpdate[];
  updates?: LiveProblemUpdate[];
}

type SortKey = 'N' | 'known' | 'best' | 'diff';
type SortDir = 'ascending' | 'descending' | 'none';

const SVG_NS = 'http://www.w3.org/2000/svg';
const VALID_TABS = new Set(['all', 'NEW_BEST', 'proved_optimal', 'priority', 'frontier']);
const VALID_SORTS = new Set<SortKey>(['N', 'known', 'best', 'diff']);
const VALID_DIRS = new Set<SortDir>(['ascending', 'descending']);
const VALID_SIZES = new Set(['25', '50', '100', '250']);

export function canonicalId(n: number, innerToken: unknown, containerToken: unknown): string {
  return `${n}_${String(parseShapeToken(innerToken)).toUpperCase()}_in_${String(parseShapeToken(containerToken)).toUpperCase()}`;
}

export function isUnbackedCircleIn8Inversion(
  innerToken: unknown,
  containerToken: unknown,
  bestS: number | null,
  refS: number | null,
  hasCoords: boolean
): boolean {
  if (hasCoords) return false;
  if (bestS === null || refS === null || !Number.isFinite(bestS) || !Number.isFinite(refS)) {
    return false;
  }
  const innerNorm = String(parseShapeToken(innerToken)).toUpperCase();
  const containerNorm = String(parseShapeToken(containerToken)).toUpperCase();
  if (innerNorm !== 'CIRCLE' || containerNorm !== '8') return false;
  return Math.abs(bestS * refS - CIRCLE_IN_8_INVERSION_PRODUCT) < ANOMALY_PRODUCT_TOL;
}

export function formatBenchmarkType(status: string): { label: string; className: string } {
  const s = String(status || '').trim().toLowerCase();
  if (s === 'proved_optimal') {
    return {
      label: 'Proved Optimal',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-verify/10 text-verify border border-verify/30',
    };
  }
  if (s === 'best_known') {
    return {
      label: 'Published Ref',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-blueprint/10 text-blueprint border border-blueprint/30',
    };
  }
  if (s === 'trivial') {
    return {
      label: 'Trivial',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-surface-elevated text-ink-muted border border-hairline',
    };
  }
  if (s === 'frontier') {
    return {
      label: 'Frontier',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-frontier/10 text-frontier border border-frontier/30',
    };
  }
  if (s === 'unsupported') {
    return {
      label: 'Unsupported',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-surface-elevated text-ink-muted border border-hairline',
    };
  }
  return {
    label: 'No Published Ref',
    className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium bg-canvas text-ink-muted border border-hairline',
  };
}

export function isFirstSolveProblem(p: Pick<CompactProblem, 'comparison_status' | 'attempted' | 'our_best_metric' | 'first_solve'>): boolean {
  if (p.comparison_status === 'first_solve' || p.first_solve === true) return true;
  return (
    (p.comparison_status === 'no_best_known' || p.comparison_status === 'frontier_best') &&
    Boolean(p.attempted) &&
    typeof p.our_best_metric === 'number' &&
    Number.isFinite(p.our_best_metric)
  );
}

export function formatSolverResult(
  comparisonStatus: string,
  attempted: boolean,
  hasBest: boolean = false
): { label: string; className: string } {
  const c = String(comparisonStatus || '').trim();
  if (c === 'NEW_BEST') {
    return {
      label: 'Tighter Bound',
      className: 'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-bold bg-cadmium/15 text-cadmium border border-cadmium/40',
    };
  }
  if (c === 'matches_best_known') {
    return {
      label: 'Matches Ref',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-verify/10 text-verify border border-verify/30',
    };
  }
  if (c === 'first_solve' || ((c === 'no_best_known' || c === 'frontier_best') && attempted && hasBest)) {
    return {
      label: 'First Solve',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-blueprint/10 text-blueprint border border-blueprint/30',
    };
  }
  if (c === 'metric_inversion_skipped') {
    return {
      label: 'Needs Re-verify',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium bg-surface-elevated text-ink-muted border border-hairline',
    };
  }
  if (c === 'worse_than_best_known' || (attempted && c !== 'unattempted')) {
    return {
      label: 'Searched',
      className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium bg-surface-elevated text-ink-secondary border border-hairline',
    };
  }
  return {
    label: 'Not Searched',
    className: 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium bg-canvas text-ink-muted border border-hairline',
  };
}

function appendSafeBadgeSvg(container: HTMLElement, innerToken: string, containerToken: string, isCadmium: boolean): void {
  const svgHtml = generateShapeBadgeSvg(innerToken, containerToken, isCadmium);
  if (typeof DOMParser !== 'undefined') {
    const doc = new DOMParser().parseFromString(svgHtml, 'image/svg+xml');
    const root = doc.documentElement;
    if (root && root.nodeName.toLowerCase() === 'svg') {
      container.replaceChildren(document.importNode(root, true));
      return;
    }
  }
  const fallback = document.createElementNS(SVG_NS, 'svg');
  fallback.setAttribute('width', '20');
  fallback.setAttribute('height', '20');
  container.replaceChildren(fallback);
}

function createChevronSvg(): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'w-3.5 h-3.5 opacity-0 group-hover:opacity-100 transition-opacity text-blueprint');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('stroke', 'currentColor');
  const path = document.createElementNS(SVG_NS, 'path');
  path.setAttribute('stroke-linecap', 'round');
  path.setAttribute('stroke-linejoin', 'round');
  path.setAttribute('stroke-width', '2');
  path.setAttribute('d', 'M9 5l7 7-7 7');
  svg.appendChild(path);
  return svg;
}

function createEyeSvg(): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'w-3 h-3 text-blueprint');
  svg.setAttribute('fill', 'none');
  svg.setAttribute('viewBox', '0 0 24 24');
  svg.setAttribute('stroke', 'currentColor');
  const p1 = document.createElementNS(SVG_NS, 'path');
  p1.setAttribute('stroke-linecap', 'round');
  p1.setAttribute('stroke-linejoin', 'round');
  p1.setAttribute('stroke-width', '2');
  p1.setAttribute('d', 'M15 12a3 3 0 11-6 0 3 3 0 016 0z');
  const p2 = document.createElementNS(SVG_NS, 'path');
  p2.setAttribute('stroke-linecap', 'round');
  p2.setAttribute('stroke-linejoin', 'round');
  p2.setAttribute('stroke-width', '2');
  p2.setAttribute('d', 'M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z');
  svg.append(p1, p2);
  return svg;
}

export function isSafeHttpUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  return url.startsWith('https://') || url.startsWith('http://');
}

function buildCompactRow(p: CompactProblem, base: string): HTMLTableRowElement {
  const isCadmium = p.comparison_status === 'NEW_BEST';
  const problemId = p.id || canonicalId(p.N, p.inner_token, p.container_token);
  const hasCoords = p.has_coords === true;

  const tr = document.createElement('tr');
  tr.className = `hover:bg-surface-hover/50 transition-colors group${isCadmium ? ' bg-cadmium/5' : ''}`;
  tr.setAttribute('data-problem-id', problemId);
  tr.setAttribute('data-family', p.problem_family);
  tr.setAttribute('data-status', p.status);
  tr.setAttribute('data-tier', p.tier || 'benchmark');
  tr.setAttribute('data-attempted', p.attempted ? 'yes' : 'no');
  tr.setAttribute('data-comparison', p.comparison_status);
  tr.setAttribute('data-has-coords', hasCoords ? 'yes' : 'no');
  tr.setAttribute('data-priority', p.priority_rank && p.priority_rank <= 25 ? 'yes' : 'no');

  // Col 1: Family with Mini SVG Shape Badge
  const tdFam = document.createElement('td');
  tdFam.className = 'px-4 py-3 font-sans font-medium text-ink';
  const famWrap = document.createElement('div');
  famWrap.className = 'flex items-center gap-2.5';
  const badgeWrap = document.createElement('div');
  badgeWrap.className = 'w-5 h-5 shrink-0 flex items-center justify-center';
  appendSafeBadgeSvg(badgeWrap, p.inner_token, p.container_token, isCadmium);
  const famLink = document.createElement('a');
  famLink.href = `${base}/family/${encodeURIComponent(p.problem_family)}`;
  famLink.className = 'hover:text-blueprint transition-colors inline-flex items-center min-h-[24px] gap-1 font-medium text-ink';
  const famSpan = document.createElement('span');
  famSpan.textContent = p.problem_family;
  famLink.append(famSpan, createChevronSvg());
  famWrap.append(badgeWrap, famLink);
  tdFam.appendChild(famWrap);

  // Col 2: N
  const tdN = document.createElement('td');
  tdN.className = 'px-3 py-3 text-center font-mono font-semibold text-ink tabular-nums';
  const nLink = document.createElement('a');
  nLink.href = `${base}/problem?id=${encodeURIComponent(problemId)}`;
  nLink.className = 'inline-flex items-center min-h-[24px] hover:text-blueprint underline underline-offset-2 decoration-hairline hover:decoration-blueprint';
  nLink.title = 'Inspect problem geometry and live status';
  nLink.textContent = String(p.N);
  tdN.appendChild(nLink);

  // Col 3: Benchmark Type
  const tdStatus = document.createElement('td');
  tdStatus.className = 'px-4 py-3 text-center font-sans';
  const benchBadgeInfo = formatBenchmarkType(p.status);
  const statusBadge = document.createElement('span');
  statusBadge.className = benchBadgeInfo.className;
  statusBadge.textContent = benchBadgeInfo.label;
  tdStatus.appendChild(statusBadge);

  // Col 4: Previous Best
  const tdKnown = document.createElement('td');
  tdKnown.className = 'px-4 py-3 text-right font-mono text-ink-secondary tabular-nums';
  if (p.known_value !== null && p.known_value !== undefined) {
    const knownSpan = document.createElement('span');
    knownSpan.textContent = p.known_value.toFixed(5);
    tdKnown.appendChild(knownSpan);
  } else {
    const dashSpan = document.createElement('span');
    dashSpan.className = 'text-ink-muted font-mono';
    dashSpan.textContent = '-';
    tdKnown.appendChild(dashSpan);
  }

  // Col 5: Verified Best
  const tdBest = document.createElement('td');
  tdBest.className = 'px-4 py-3 text-right font-mono tabular-nums';
  tdBest.setAttribute('data-live-cell', 'best_s');
  if (p.our_best_metric !== null && p.our_best_metric !== undefined) {
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-end';
    const metricSpan = document.createElement('span');
    metricSpan.className =
      p.comparison_status === 'NEW_BEST'
        ? 'text-cadmium font-bold'
        : p.comparison_status === 'matches_best_known'
          ? 'text-verify font-semibold'
          : 'text-blueprint';
    metricSpan.textContent = `s = ${p.our_best_metric.toFixed(5)}`;
    wrap.appendChild(metricSpan);
    if (p.our_best_s) {
      const sSpan = document.createElement('span');
      sSpan.className = 'text-[10px] text-ink-muted font-normal';
      sSpan.textContent = `S = ${p.our_best_s.toFixed(4)}`;
      wrap.appendChild(sSpan);
    }
    tdBest.appendChild(wrap);
  } else {
    const dashSpan = document.createElement('span');
    dashSpan.className = 'text-ink-muted font-mono';
    dashSpan.textContent = '-';
    tdBest.appendChild(dashSpan);
  }

  // Col 6: Solver Result & Gap
  const tdComp = document.createElement('td');
  tdComp.className = 'px-4 py-3 text-center font-sans';
  tdComp.setAttribute('data-live-cell', 'status');
  const hasBest = typeof p.our_best_metric === 'number' && Number.isFinite(p.our_best_metric);
  const solverInfo = formatSolverResult(p.comparison_status, p.attempted, hasBest);
  if (p.comparison_status === 'NEW_BEST') {
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-center gap-0.5';
    const badge = document.createElement('span');
    badge.className = solverInfo.className;
    badge.textContent = solverInfo.label;
    const diffSpan = document.createElement('span');
    diffSpan.className = 'text-[10px] font-mono text-cadmium tabular-nums';
    diffSpan.textContent = p.diff !== null ? p.diff.toFixed(5) : '';
    wrap.append(badge, diffSpan);
    tdComp.appendChild(wrap);
  } else if (p.comparison_status === 'matches_best_known') {
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-center gap-0.5';
    const badge = document.createElement('span');
    badge.className = solverInfo.className;
    badge.textContent = solverInfo.label;
    const sub = document.createElement('span');
    sub.className = 'text-[10px] font-mono text-ink-muted tabular-nums';
    sub.textContent = '100.0% match';
    wrap.append(badge, sub);
    tdComp.appendChild(wrap);
  } else if (p.comparison_status === 'worse_than_best_known') {
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-center gap-0.5';
    const badge = document.createElement('span');
    badge.className = solverInfo.className;
    badge.textContent = solverInfo.label;
    const sub = document.createElement('span');
    sub.className = 'text-[10px] font-mono text-blueprint tabular-nums';
    const diffPart = p.diff !== null ? `+${p.diff.toFixed(5)}` : '';
    const pctPart = p.closeness_pct ? `(${p.closeness_pct.toFixed(1)}%)` : '';
    sub.textContent = `${diffPart} ${pctPart}`.trim();
    wrap.append(badge, sub);
    tdComp.appendChild(wrap);
  } else {
    const badge = document.createElement('span');
    badge.className = solverInfo.className;
    badge.textContent = solverInfo.label;
    tdComp.appendChild(badge);
  }
  if (p.verification_tier) {
    const tierBadge = document.createElement('span');
    tierBadge.className = 'mt-0.5 inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-mono bg-verify/10 text-verify border border-verify/30';
    tierBadge.textContent = String(p.verification_tier);
    tdComp.appendChild(tierBadge);
  }
  if (p.lean_badge) {
    const leanLink = document.createElement('a');
    const cleanBase = base.replace(/\/$/, '');
    leanLink.href = `${cleanBase}/agents#lean-proofs`;
    leanLink.className = p.lean_badge === 'Lean Optimal'
      ? 'mt-0.5 inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-mono border hover:underline bg-frontier/10 text-frontier border-frontier/30'
      : 'mt-0.5 inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-mono border hover:underline bg-verify/10 text-verify border-verify/30';
    leanLink.textContent = String(p.lean_badge);
    tdComp.appendChild(leanLink);
  }

  // Col 7: Visual Plate / Source Link
  const tdActions = document.createElement('td');
  tdActions.className = 'px-4 py-3 text-right font-sans';
  const actionWrap = document.createElement('div');
  actionWrap.className = 'flex items-center justify-end gap-2';

  if (hasCoords) {
    const plateBtn = document.createElement('button');
    plateBtn.type = 'button';
    plateBtn.className =
      'solution-popover-trigger compact-btn min-h-[28px] inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[10px] font-mono font-medium text-blueprint bg-blueprint/10 border border-blueprint/30 hover:bg-blueprint/20 hover:border-blueprint/50 transition-colors cursor-pointer [&>*]:pointer-events-none';
    plateBtn.setAttribute('data-problem-id', problemId);
    plateBtn.setAttribute('data-has-solution', 'yes');
    plateBtn.setAttribute('data-family', p.problem_family);
    plateBtn.setAttribute('data-n', String(p.N));
    plateBtn.setAttribute('data-status', p.status);
    plateBtn.setAttribute('data-comparison', p.comparison_status);
    plateBtn.setAttribute('data-metric', p.our_best_metric !== null && p.our_best_metric !== undefined ? String(p.our_best_metric) : '');
    plateBtn.setAttribute('aria-label', `Preview solution plate for ${p.problem_family} N=${p.N}`);
    const plateLabel = document.createElement('span');
    plateLabel.textContent = 'Plate';
    plateBtn.append(createEyeSvg(), plateLabel);
    actionWrap.appendChild(plateBtn);
  }

  const inspectLink = document.createElement('a');
  inspectLink.href = `${base}/problem?id=${encodeURIComponent(problemId)}`;
  inspectLink.className =
    'compact-btn min-h-[28px] inline-flex items-center px-2.5 py-1 rounded-md text-[10px] font-mono font-medium text-ink-secondary bg-surface-elevated border border-hairline hover:bg-surface-hover hover:text-ink transition-colors';
  inspectLink.title = `Inspect ${p.problem_family} N=${p.N}`;
  inspectLink.textContent = 'Inspect';
  actionWrap.appendChild(inspectLink);

  if (isSafeHttpUrl(p.source_url)) {
    const refLink = document.createElement('a');
    refLink.href = p.source_url as string;
    refLink.target = '_blank';
    refLink.rel = 'noopener noreferrer';
    refLink.title = p.source_note || 'Reference Page';
    refLink.className = 'compact-btn inline-flex items-center min-h-[28px] px-2.5 py-1 text-xs text-ink-muted hover:text-ink transition-colors underline underline-offset-2 font-sans';
    refLink.textContent = 'Ref \u2192';
    actionWrap.appendChild(refLink);
  } else {
    const dash = document.createElement('span');
    dash.className = 'text-ink-muted font-mono';
    dash.textContent = '-';
    actionWrap.appendChild(dash);
  }

  tdActions.appendChild(actionWrap);
  tr.append(tdFam, tdN, tdStatus, tdKnown, tdBest, tdComp, tdActions);
  return tr;
}

function getSortValue(p: CompactProblem, key: SortKey): number | null {
  if (key === 'N') return typeof p.N === 'number' ? p.N : null;
  if (key === 'known') return typeof p.known_value === 'number' ? p.known_value : null;
  if (key === 'best') return typeof p.our_best_metric === 'number' ? p.our_best_metric : null;
  if (key === 'diff') return typeof p.diff === 'number' ? p.diff : null;
  return null;
}

export function mergeLiveUpdates(data: CompactProblem[], live: LiveResultsPayload): void {
  const updatesById = new Map<string, LiveProblemUpdate>();
  for (const u of live.updates || []) {
    if (u.id) updatesById.set(String(u.id).toUpperCase(), u);
    if (u.canonical_id) updatesById.set(String(u.canonical_id).toUpperCase(), u);
    if (u.inner_token && u.container_token && typeof u.n === 'number') {
      updatesById.set(canonicalId(u.n, u.inner_token, u.container_token), u);
    }
  }

  const hasNonEmptyPriorityTargets = Array.isArray(live.priority_targets) && live.priority_targets.length > 0;
  const priorityRankById = new Map<string, number>();
  if (hasNonEmptyPriorityTargets) {
    live.priority_targets!.forEach((pt, idx) => {
      const rank = idx + 1;
      if (pt.id) priorityRankById.set(String(pt.id).toUpperCase(), rank);
      if (pt.canonical_id) priorityRankById.set(String(pt.canonical_id).toUpperCase(), rank);
      if (pt.inner_token && pt.container_token && typeof pt.n === 'number') {
        priorityRankById.set(canonicalId(pt.n, pt.inner_token, pt.container_token), rank);
      }
    });
  }

  for (const p of data) {
    const key = (p.id || canonicalId(p.N, p.inner_token, p.container_token)).toUpperCase();
    if (hasNonEmptyPriorityTargets) {
      p.priority_rank = priorityRankById.get(key) ?? null;
    }

    const u = updatesById.get(key);
    if (!u) continue;

    if (typeof u.status === 'string' && u.status.trim()) {
      p.status = u.status.trim();
      p.benchmark_type = p.status;
    }
    if (typeof u.reference_s === 'number' && Number.isFinite(u.reference_s)) {
      p.known_value = u.reference_s;
    }

    const bestS = typeof u.best_s === 'number' && Number.isFinite(u.best_s) ? u.best_s : null;
    const refS = typeof p.known_value === 'number' && Number.isFinite(p.known_value) ? p.known_value : null;
    const hasCoords = typeof u.has_coords === 'boolean' ? u.has_coords : Boolean(p.has_coords);

    p.our_best_metric = bestS;
    p.our_best_s = bestS !== null ? inverseFriedmanMetric(bestS, p.inner_token, p.container_token) : null;
    p.attempted = Boolean(p.attempted || (typeof u.total_attempts === 'number' && u.total_attempts > 0) || bestS !== null);
    p.has_coords = hasCoords;
    p.has_solution = hasCoords;

    if (isUnbackedCircleIn8Inversion(p.inner_token, p.container_token, bestS, refS, hasCoords)) {
      p.comparison_status = 'metric_inversion_skipped';
      p.first_solve = false;
      p.diff = null;
      p.closeness_pct = null;
    } else if (bestS !== null && refS !== null) {
      p.first_solve = false;
      if (bestS < refS - RECORD_MIN_IMPROVEMENT) {
        p.comparison_status = 'NEW_BEST';
        p.diff = bestS - refS;
        p.closeness_pct = bestS > 0 ? (refS / bestS) * 100.0 : null;
      } else if (Math.abs(bestS - refS) < 1e-4) {
        p.comparison_status = 'matches_best_known';
        p.diff = 0;
        p.closeness_pct = 100.0;
      } else {
        p.comparison_status = 'worse_than_best_known';
        p.diff = bestS - refS;
        p.closeness_pct = bestS > 0 ? (refS / bestS) * 100.0 : 0.0;
      }
    } else if (bestS !== null) {
      p.diff = null;
      p.closeness_pct = null;
      p.comparison_status = 'first_solve';
      p.first_solve = true;
    } else {
      p.diff = null;
      p.closeness_pct = null;
      p.comparison_status = 'unattempted';
      p.first_solve = false;
    }
  }
}

async function fetchLiveResults(): Promise<LiveResultsPayload | null> {
  const url = `${getDefaultCoordinatorUrl()}/api/v1/results/live`;
  const controller = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timeoutId = controller ? window.setTimeout(() => controller.abort(), DEFAULT_FETCH_TIMEOUT_MS) : null;
  try {
    const res = await fetch(url, { signal: controller ? controller.signal : undefined });
    if (!res.ok) return null;
    return (await res.json()) as LiveResultsPayload;
  } catch {
    return null;
  } finally {
    if (timeoutId !== null) window.clearTimeout(timeoutId);
  }
}

export function initResultsFilters(): void {
  const familyFilter = document.getElementById('family-filter') as HTMLSelectElement | null;
  const attemptedFilter = document.getElementById('attempted-filter') as HTMLSelectElement | null;
  const statusFilter = document.getElementById('status-filter') as HTMLSelectElement | null;
  const searchInput = document.getElementById('search-input') as HTMLInputElement | null;
  const resetButton = document.getElementById('reset-filters') as HTMLButtonElement | null;
  const emptyResetButton = document.getElementById('empty-reset-filters') as HTMLButtonElement | null;
  const emptyStateRow = document.getElementById('results-empty-state') as HTMLTableRowElement | null;
  const indexErrorBanner = document.getElementById('results-index-error');
  const visibleCountDisplay = document.getElementById('visible-count');
  const totalCountDisplay = document.getElementById('total-problem-count');
  const liveStatusEl = document.getElementById('results-live-status');
  const summaryNewBestsEl = document.getElementById('results-summary-new-bests');
  const summaryFirstSolvesEl = document.getElementById('results-summary-first-solves');
  const summaryMatchesEl = document.getElementById('results-summary-matches');
  const summaryWithCoordsEl = document.getElementById('results-summary-with-coords');
  const summaryAttemptedEl = document.getElementById('results-summary-attempted');
  const tabCountAllEl = document.getElementById('tab-count-all');
  const tabCountNewBestEl = document.getElementById('tab-count-new-best');
  const tabCountOptimalEl = document.getElementById('tab-count-optimal');
  const tabCountPriorityEl = document.getElementById('tab-count-priority');
  const tabCountFrontierEl = document.getElementById('tab-count-frontier');

  // Dropdown option labels
  const optAttemptedYes = document.getElementById('opt-attempted-yes');
  const optAttemptedFirstSolve = document.getElementById('opt-attempted-first-solve');
  const optAttemptedMatches = document.getElementById('opt-attempted-matches');
  const optAttemptedWithCoords = document.getElementById('opt-attempted-with-coords');
  const optAttemptedWorse = document.getElementById('opt-attempted-worse');
  const optAttemptedNo = document.getElementById('opt-attempted-no');
  const optStatusBestKnown = document.getElementById('opt-status-best-known');
  const optStatusTrivial = document.getElementById('opt-status-trivial');
  const optStatusUnattempted = document.getElementById('opt-status-unattempted');
  const optStatusFrontier = document.getElementById('opt-status-frontier');
  const optStatusUnsupported = document.getElementById('opt-status-unsupported');

  const container = document.getElementById('results-table-container');
  const tabs = document.querySelectorAll<HTMLElement>('.quick-filter-tab');
  const pageSizeSelect = document.getElementById('page-size-select') as HTMLSelectElement | null;
  const prevBtn = document.getElementById('pagination-prev') as HTMLButtonElement | null;
  const nextBtn = document.getElementById('pagination-next') as HTMLButtonElement | null;
  const pageInfo = document.getElementById('pagination-page-info');
  const rangeInfo = document.getElementById('pagination-range');
  const tableEl = container?.querySelector('table');
  const tbodyEl = container?.querySelector('tbody');
  const basePath = tableEl?.getAttribute('data-base') || '';
  const indexUrl = tableEl?.getAttribute('data-index-url') || (basePath ? `${basePath}/results-index.json` : '/results-index.json');
  const sortButtons = Array.from(document.querySelectorAll<HTMLButtonElement>('.sort-col-btn'));

  let compactData: CompactProblem[] | null = null;
  let indexLoadFailed = false;
  let activeTab = 'all';
  let currentPage = 1;
  let sortKey: SortKey | null = null;
  let sortDir: SortDir = 'none';
  let searchDebounceTimer: number | null = null;

  function syncUrlState(): void {
    if (typeof window === 'undefined' || typeof window.history?.replaceState !== 'function') return;
    const params = new URLSearchParams(window.location.search);

    const setOrDelete = (key: string, val: string, defaultVal = '') => {
      if (!val || val === defaultVal) {
        params.delete(key);
      } else {
        params.set(key, val);
      }
    };

    setOrDelete('tab', activeTab, 'all');
    setOrDelete('family', (familyFilter?.value || '').trim());
    setOrDelete('attempted', (attemptedFilter?.value || '').trim());
    setOrDelete('status', (statusFilter?.value || '').trim());
    setOrDelete('q', (searchInput?.value || '').trim());
    if (sortKey && sortDir !== 'none') {
      params.set('sort', sortKey);
      params.set('dir', sortDir);
    } else {
      params.delete('sort');
      params.delete('dir');
    }
    setOrDelete('page', String(currentPage), '1');
    setOrDelete('size', pageSizeSelect?.value || '50', '50');

    const qs = params.toString();
    const nextUrl = `${window.location.pathname}${qs ? `?${qs}` : ''}${window.location.hash}`;
    const currentUrl = `${window.location.pathname}${window.location.search}${window.location.hash}`;
    if (nextUrl !== currentUrl) {
      window.history.replaceState(null, '', nextUrl);
    }
  }

  function refreshCountsUi(data: CompactProblem[]): void {
    const total = data.length;
    const newBests = data.filter((p) => p.comparison_status === 'NEW_BEST').length;
    const firstSolves = data.filter((p) => isFirstSolveProblem(p)).length;
    const matches = data.filter((p) => p.comparison_status === 'matches_best_known').length;
    const withCoords = data.filter((p) => p.has_coords === true).length;
    const worse = data.filter((p) => p.comparison_status === 'worse_than_best_known').length;
    const attempted = data.filter((p) => p.attempted).length;
    const notSearched = total - attempted;
    const optimal = data.filter((p) => (p.status || '').toLowerCase() === 'proved_optimal').length;
    const bestKnown = data.filter((p) => (p.status || '').toLowerCase() === 'best_known').length;
    const trivial = data.filter((p) => (p.status || '').toLowerCase() === 'trivial').length;
    const noPublishedRef = data.filter((p) => (p.status || '').toLowerCase() === 'unattempted').length;
    const frontierStatus = data.filter((p) => (p.status || '').toLowerCase() === 'frontier').length;
    const unsupportedStatus = data.filter((p) => (p.status || '').toLowerCase() === 'unsupported').length;
    const priority = data.filter((p) => Boolean(p.priority_rank && p.priority_rank <= 25)).length;
    const frontier = data.filter((p) => (p.tier || '').toLowerCase() === 'frontier').length;

    if (totalCountDisplay) totalCountDisplay.textContent = total.toLocaleString();
    if (summaryNewBestsEl) summaryNewBestsEl.textContent = `${newBests.toLocaleString()} Tighter Bounds`;
    if (summaryFirstSolvesEl) summaryFirstSolvesEl.textContent = `${firstSolves.toLocaleString()} First Solves`;
    if (summaryMatchesEl) summaryMatchesEl.textContent = `${matches.toLocaleString()} Matches Ref`;
    if (summaryWithCoordsEl) summaryWithCoordsEl.textContent = `${withCoords.toLocaleString()} With Coords`;
    if (summaryAttemptedEl) summaryAttemptedEl.textContent = `${attempted.toLocaleString()} Attempted`;

    if (tabCountAllEl) tabCountAllEl.textContent = total.toLocaleString();
    if (tabCountNewBestEl) tabCountNewBestEl.textContent = newBests.toLocaleString();
    if (tabCountOptimalEl) tabCountOptimalEl.textContent = optimal.toLocaleString();
    if (tabCountPriorityEl) tabCountPriorityEl.textContent = priority.toLocaleString();
    if (tabCountFrontierEl) tabCountFrontierEl.textContent = frontier.toLocaleString();

    if (optAttemptedYes) optAttemptedYes.textContent = `Attempted Only (${attempted.toLocaleString()})`;
    if (optAttemptedFirstSolve) optAttemptedFirstSolve.textContent = `First Solves (${firstSolves.toLocaleString()})`;
    if (optAttemptedMatches) optAttemptedMatches.textContent = `Matches Ref (${matches.toLocaleString()})`;
    if (optAttemptedWithCoords) optAttemptedWithCoords.textContent = `With Coords (${withCoords.toLocaleString()})`;
    if (optAttemptedWorse) optAttemptedWorse.textContent = `Searched With Gap (${worse.toLocaleString()})`;
    if (optAttemptedNo) optAttemptedNo.textContent = `Not Searched (${notSearched.toLocaleString()})`;

    if (optStatusBestKnown) optStatusBestKnown.textContent = `Published Ref (${bestKnown.toLocaleString()})`;
    if (optStatusTrivial) optStatusTrivial.textContent = `Trivial (${trivial.toLocaleString()})`;
    if (optStatusUnattempted) optStatusUnattempted.textContent = `No Published Ref (${noPublishedRef.toLocaleString()})`;
    if (optStatusFrontier) optStatusFrontier.textContent = `Frontier (${frontierStatus.toLocaleString()})`;
    if (optStatusUnsupported) optStatusUnsupported.textContent = `Unsupported (${unsupportedStatus.toLocaleString()})`;
  }

  function updateSortHeaders(): void {
    sortButtons.forEach((btn) => {
      const key = btn.getAttribute('data-sort-key') as SortKey | null;
      const th = btn.closest('th');
      const indicator = btn.querySelector('.sort-indicator');
      if (key && key === sortKey && sortDir !== 'none') {
        th?.setAttribute('aria-sort', sortDir);
        if (indicator) {
          indicator.textContent = sortDir === 'ascending' ? '\u2191' : '\u2193';
        }
      } else {
        th?.setAttribute('aria-sort', 'none');
        if (indicator) {
          indicator.textContent = '';
        }
      }
    });
  }

  function updatePaginationUi(totalMatched: number, pageSize: number, startIdx: number, endIdx: number): void {
    const totalPages = Math.max(1, Math.ceil(totalMatched / pageSize));
    if (emptyStateRow) {
      emptyStateRow.classList.toggle('hidden', totalMatched > 0);
    }
    if (visibleCountDisplay) {
      visibleCountDisplay.textContent = totalMatched.toLocaleString();
    }
    if (rangeInfo) {
      if (totalMatched === 0) {
        rangeInfo.textContent = 'Showing 0 of 0';
      } else {
        const shownEnd = Math.min(endIdx, totalMatched);
        rangeInfo.textContent = `Showing ${(startIdx + 1).toLocaleString()}-${shownEnd.toLocaleString()} of ${totalMatched.toLocaleString()}`;
      }
    }
    if (pageInfo) {
      pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;
    }
    if (prevBtn) prevBtn.disabled = currentPage <= 1;
    if (nextBtn) nextBtn.disabled = currentPage >= totalPages;
  }

  function applyCompactFilters(resetPage: boolean): void {
    if (!compactData || !tbodyEl) return;
    if (resetPage) currentPage = 1;

    const fam = (familyFilter?.value || '').toLowerCase().trim();
    const att = (attemptedFilter?.value || '').trim();
    const stat = (statusFilter?.value || '').toLowerCase().trim();
    const query = (searchInput?.value || '').toLowerCase().trim();
    const pageSize = Math.max(1, parseInt(pageSizeSelect?.value || '50', 10) || 50);

    const matched = compactData.filter((p) => {
      const rowFam = p.problem_family.toLowerCase();
      const rowAtt = p.attempted ? 'yes' : 'no';
      const rowComp = p.comparison_status || '';
      const rowStat = (p.status || '').toLowerCase();
      const rowTier = (p.tier || 'benchmark').toLowerCase();
      const isPriority = Boolean(p.priority_rank && p.priority_rank <= 25);

      let matchesTab = true;
      if (activeTab === 'NEW_BEST') matchesTab = rowComp === 'NEW_BEST';
      else if (activeTab === 'proved_optimal') matchesTab = rowStat === 'proved_optimal';
      else if (activeTab === 'priority') matchesTab = isPriority;
      else if (activeTab === 'frontier') matchesTab = rowTier === 'frontier';

      const matchesFam = !fam || rowFam === fam;

      let matchesAtt = true;
      if (att === 'yes') matchesAtt = rowAtt === 'yes';
      else if (att === 'no') matchesAtt = rowAtt === 'no';
      else if (att === 'first_solve') matchesAtt = isFirstSolveProblem(p);
      else if (att === 'with_coords') matchesAtt = p.has_coords === true;
      else if (att === 'matches_best_known') matchesAtt = rowComp === 'matches_best_known';
      else if (att === 'worse_than_best_known') matchesAtt = rowComp === 'worse_than_best_known';

      const matchesStat = !stat || rowStat === stat;
      if (!matchesTab || !matchesFam || !matchesAtt || !matchesStat) return false;

      if (!query) return true;
      const searchStr = `${p.id || ''} ${p.problem_family} ${p.family_name || ''} N=${p.N} ${p.status} ${p.tier || 'benchmark'} ${p.comparison_status} ${p.source_note || ''} ${p.known_value ?? ''} ${p.our_best_metric ?? ''}`.toLowerCase();
      return searchStr.includes(query);
    });

    if (sortKey && sortDir !== 'none') {
      const activeKey = sortKey;
      const dirMult = sortDir === 'ascending' ? 1 : -1;
      matched.sort((a, b) => {
        const va = getSortValue(a, activeKey);
        const vb = getSortValue(b, activeKey);
        if (va === null && vb === null) return a.N - b.N;
        if (va === null) return 1;
        if (vb === null) return -1;
        if (va !== vb) return (va - vb) * dirMult;
        return a.N - b.N;
      });
    }

    const totalMatched = matched.length;
    const totalPages = Math.max(1, Math.ceil(totalMatched / pageSize));
    if (currentPage > totalPages) currentPage = totalPages;
    if (currentPage < 1) currentPage = 1;

    const startIdx = (currentPage - 1) * pageSize;
    const endIdx = startIdx + pageSize;
    const pageSlice = matched.slice(startIdx, endIdx);

    const existingRows = tbodyEl.querySelectorAll('tr[data-family]');
    existingRows.forEach((tr) => tr.remove());

    const frag = document.createDocumentFragment();
    for (const item of pageSlice) {
      frag.appendChild(buildCompactRow(item, basePath));
    }
    if (emptyStateRow && emptyStateRow.parentElement === tbodyEl) {
      tbodyEl.insertBefore(frag, emptyStateRow);
    } else {
      tbodyEl.appendChild(frag);
    }

    updatePaginationUi(totalMatched, pageSize, startIdx, endIdx);
  }

  function applyDomFilters(resetPage: boolean): void {
    if (resetPage) currentPage = 1;

    const fam = (familyFilter?.value || '').toLowerCase().trim();
    const att = (attemptedFilter?.value || '').trim();
    const stat = (statusFilter?.value || '').toLowerCase().trim();
    const query = (searchInput?.value || '').toLowerCase().trim();
    const pageSize = Math.max(1, parseInt(pageSizeSelect?.value || '50', 10) || 50);

    const rows = Array.from(container?.querySelectorAll<HTMLTableRowElement>('tbody tr[data-family]') || []);
    const matchedRows: HTMLTableRowElement[] = [];

    rows.forEach((tr) => {
      const rowFam = (tr.getAttribute('data-family') || '').toLowerCase();
      const rowAtt = tr.getAttribute('data-attempted') || 'no';
      const rowComp = tr.getAttribute('data-comparison') || '';
      const rowStat = (tr.getAttribute('data-status') || '').toLowerCase();
      const rowTier = (tr.getAttribute('data-tier') || 'benchmark').toLowerCase();
      const rowHasCoords = tr.getAttribute('data-has-coords') === 'yes';
      const rowPriority = tr.getAttribute('data-priority') || 'no';
      const rowSearch = (tr.getAttribute('data-search') || tr.innerText || '').toLowerCase();

      let matchesTab = true;
      if (activeTab === 'NEW_BEST') matchesTab = rowComp === 'NEW_BEST';
      else if (activeTab === 'proved_optimal') matchesTab = rowStat === 'proved_optimal';
      else if (activeTab === 'priority') matchesTab = rowPriority === 'yes';
      else if (activeTab === 'frontier') matchesTab = rowTier === 'frontier';

      const matchesFam = !fam || rowFam === fam;

      let matchesAtt = true;
      if (att === 'yes') matchesAtt = rowAtt === 'yes';
      else if (att === 'no') matchesAtt = rowAtt === 'no';
      else if (att === 'first_solve') {
        matchesAtt = rowComp === 'first_solve' || ((rowComp === 'no_best_known' || rowComp === 'frontier_best') && rowAtt === 'yes');
      } else if (att === 'with_coords') matchesAtt = rowHasCoords;
      else if (att === 'matches_best_known') matchesAtt = rowComp === 'matches_best_known';
      else if (att === 'worse_than_best_known') matchesAtt = rowComp === 'worse_than_best_known';

      const matchesStat = !stat || rowStat === stat;
      const matchesQuery = !query || rowSearch.includes(query);

      if (matchesTab && matchesFam && matchesAtt && matchesStat && matchesQuery) {
        matchedRows.push(tr);
      } else {
        tr.style.display = 'none';
      }
    });

    const totalMatched = matchedRows.length;
    const totalPages = Math.max(1, Math.ceil(totalMatched / pageSize));
    // Do NOT clamp restored ?page=N down to 1 while only 50 SSR rows are present before compactData loads
    if (indexLoadFailed) {
      if (currentPage > totalPages) currentPage = totalPages;
      if (currentPage < 1) currentPage = 1;
    }

    const startIdx = (currentPage - 1) * pageSize;
    const endIdx = startIdx + pageSize;

    matchedRows.forEach((tr, idx) => {
      tr.style.display = idx >= startIdx && idx < endIdx ? '' : 'none';
    });

    updatePaginationUi(totalMatched, pageSize, startIdx, endIdx);
  }

  function applyFilters(resetPage: boolean = true, syncUrl: boolean = true): void {
    if (compactData) {
      applyCompactFilters(resetPage);
    } else {
      applyDomFilters(resetPage);
    }
    if (syncUrl) {
      syncUrlState();
    }
  }

  function setActiveTab(tabKey: string, resetPage: boolean = true, syncUrl: boolean = true): void {
    activeTab = tabKey;
    tabs.forEach((tab) => {
      const isSelected = tab.getAttribute('data-tab') === tabKey;
      tab.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
      tab.className = 'quick-filter-tab px-3.5 py-2 rounded-lg text-xs font-medium border transition-colors flex items-center gap-2 cursor-pointer font-sans';

      if (isSelected) {
        if (tabKey === 'NEW_BEST') {
          tab.classList.add('bg-cadmium/10', 'border-cadmium', 'text-cadmium');
        } else if (tabKey === 'proved_optimal') {
          tab.classList.add('bg-verify/10', 'border-verify', 'text-verify');
        } else if (tabKey === 'priority') {
          tab.classList.add('bg-blueprint/10', 'border-blueprint', 'text-blueprint');
        } else if (tabKey === 'frontier') {
          tab.classList.add('bg-frontier/10', 'border-frontier', 'text-frontier');
        } else {
          tab.classList.add('bg-surface', 'border-ink/40', 'text-ink');
        }
      } else {
        tab.classList.add('bg-surface/50', 'border-hairline', 'text-ink-muted', 'hover:text-ink', 'hover:border-ink/40');
      }
    });

    applyFilters(resetPage, syncUrl);
  }

  sortButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      const key = btn.getAttribute('data-sort-key') as SortKey | null;
      if (!key) return;
      if (sortKey !== key) {
        sortKey = key;
        sortDir = 'ascending';
      } else if (sortDir === 'ascending') {
        sortDir = 'descending';
      } else {
        sortKey = null;
        sortDir = 'none';
      }
      updateSortHeaders();
      applyFilters(true);
    });
  });

  const tabList = Array.from(tabs);
  tabList.forEach((tab, idx) => {
    tab.addEventListener('click', () => {
      const tabKey = tab.getAttribute('data-tab') || 'all';
      setActiveTab(tabKey);
    });
    tab.addEventListener('keydown', (e) => {
      if (tabList.length === 0) return;
      let nextIdx: number | null = null;
      if (e.key === 'ArrowRight') nextIdx = (idx + 1) % tabList.length;
      else if (e.key === 'ArrowLeft') nextIdx = (idx - 1 + tabList.length) % tabList.length;
      else if (e.key === 'Home') nextIdx = 0;
      else if (e.key === 'End') nextIdx = tabList.length - 1;
      if (nextIdx !== null) {
        e.preventDefault();
        const targetTab = tabList[nextIdx];
        const tabKey = targetTab.getAttribute('data-tab') || 'all';
        setActiveTab(tabKey);
        targetTab.focus();
      }
    });
  });

  familyFilter?.addEventListener('change', () => applyFilters(true));
  attemptedFilter?.addEventListener('change', () => applyFilters(true));
  statusFilter?.addEventListener('change', () => applyFilters(true));
  searchInput?.addEventListener('input', () => {
    if (searchDebounceTimer !== null) {
      window.clearTimeout(searchDebounceTimer);
    }
    searchDebounceTimer = window.setTimeout(() => {
      searchDebounceTimer = null;
      applyFilters(true);
    }, 150);
  });
  pageSizeSelect?.addEventListener('change', () => applyFilters(true));
  prevBtn?.addEventListener('click', () => {
    if (currentPage > 1) {
      currentPage -= 1;
      applyFilters(false);
    }
  });
  nextBtn?.addEventListener('click', () => {
    currentPage += 1;
    applyFilters(false);
  });

  function resetAllFilters(): void {
    if (searchDebounceTimer !== null) {
      window.clearTimeout(searchDebounceTimer);
      searchDebounceTimer = null;
    }
    if (familyFilter) familyFilter.value = '';
    if (attemptedFilter) attemptedFilter.value = '';
    if (statusFilter) statusFilter.value = '';
    if (searchInput) searchInput.value = '';
    if (pageSizeSelect) pageSizeSelect.value = '50';
    sortKey = null;
    sortDir = 'none';
    updateSortHeaders();
    setActiveTab('all', true, true);
  }

  resetButton?.addEventListener('click', resetAllFilters);
  emptyResetButton?.addEventListener('click', resetAllFilters);

  // Restore URL state on init
  const urlParams = new URLSearchParams(window.location.search);
  const initialFam = urlParams.get('family') || '';
  if (familyFilter && initialFam) {
    familyFilter.value = initialFam;
  }
  const initialAttempted = urlParams.get('attempted') || '';
  if (attemptedFilter && initialAttempted) {
    attemptedFilter.value = initialAttempted;
  }
  const initialStatus = urlParams.get('status') || '';
  if (statusFilter && initialStatus) {
    statusFilter.value = initialStatus;
  }
  const initialQuery = urlParams.get('q') || '';
  if (searchInput && initialQuery) {
    searchInput.value = initialQuery;
  }
  const initialSize = urlParams.get('size') || '';
  if (pageSizeSelect && VALID_SIZES.has(initialSize)) {
    pageSizeSelect.value = initialSize;
  }
  const initialSort = urlParams.get('sort') as SortKey | null;
  const initialDir = urlParams.get('dir') as SortDir | null;
  if (initialSort && VALID_SORTS.has(initialSort) && initialDir && VALID_DIRS.has(initialDir)) {
    sortKey = initialSort;
    sortDir = initialDir;
    updateSortHeaders();
  }
  const initialPageRaw = parseInt(urlParams.get('page') || '1', 10);
  if (Number.isFinite(initialPageRaw) && initialPageRaw >= 1) {
    currentPage = initialPageRaw;
  }
  const initialTab = urlParams.get('tab') || 'all';
  const resolvedTab = VALID_TABS.has(initialTab) ? initialTab : 'all';
  setActiveTab(resolvedTab, false, false);

  // Parallel load of compact results-index.json + live coordinator deltas
  let pendingLivePayload: LiveResultsPayload | null = null;
  const indexPromise = fetch(indexUrl)
    .then(async (res) => {
      if (!res.ok) return null;
      return (await res.json()) as CompactProblem[];
    })
    .catch(() => null);
  const livePromise = fetchLiveResults();

  void indexPromise.then((loadedIndex) => {
    if (!Array.isArray(loadedIndex)) {
      indexLoadFailed = true;
      if (indexErrorBanner) {
        indexErrorBanner.classList.remove('hidden');
      }
      if (liveStatusEl) {
        liveStatusEl.textContent = 'Index failed to load';
        liveStatusEl.className = 'font-mono text-xs text-cadmium';
      }
      applyDomFilters(false);
      return;
    }
    compactData = loadedIndex.map((p) => ({
      ...p,
      has_coords: typeof p.has_coords === 'boolean' ? p.has_coords : Boolean(p.has_solution),
    }));
    if (pendingLivePayload) {
      mergeLiveUpdates(compactData, pendingLivePayload);
    }
    refreshCountsUi(compactData);
    applyFilters(false, false);
  });

  void livePromise.then((livePayload) => {
    if (!livePayload) {
      if (liveStatusEl && !indexLoadFailed) {
        liveStatusEl.textContent = 'Static snapshot (coordinator offline)';
        liveStatusEl.className = 'font-mono text-xs text-ink-muted';
      }
      return;
    }
    pendingLivePayload = livePayload;
    if (compactData) {
      mergeLiveUpdates(compactData, livePayload);
      refreshCountsUi(compactData);
      applyFilters(false, false);
    }
    if (liveStatusEl && !indexLoadFailed) {
      liveStatusEl.textContent = 'Live coordinator synced';
      liveStatusEl.className = 'font-mono text-xs text-verify';
    }
  });
}
