// site/src/lib/ui/problem_viewer.ts
import { getDefaultCoordinatorUrl } from '../api';
import {
  inverseFriedmanMetric,
  parseShapeToken,
  renderSolutionSvgHtml,
} from '../visualization/render_packing';
import { setupPackingExportButtons } from '../visualization/packing_export';

export interface ProblemDetail {
  id: string;
  inner_token: string;
  container_token: string;
  n: number;
  best_s: number | null;
  reference_s: number | null;
  status: string;
  benchmark_type?: string | null;
  comparison_status?: string | null;
  tier?: string;
  total_attempts?: number;
  closeness_pct?: number | null;
  density?: number | null;
  lower_bound_s?: number | null;
  source_note?: string | null;
  source_url?: string | null;
  worker_username?: string | null;
  verified_at?: string | null;
  coordinates?: number[] | null;
}

const SVG_NS = 'http://www.w3.org/2000/svg';

function getBasePath(): string {
  const root = document.getElementById('problem-viewer-root');
  return root?.getAttribute('data-base') || '';
}

function toFamilySlug(innerToken: string, containerToken: string): string {
  const inner = String(parseShapeToken(innerToken));
  const container = String(parseShapeToken(containerToken));
  return `${inner}_in_${container}`;
}

function setText(id: string, value: string): void {
  const el = document.getElementById(id);
  if (el) el.textContent = value;
}

export function isSafeHttpUrl(url: string | null | undefined): boolean {
  if (!url) return false;
  return url.startsWith('https://') || url.startsWith('http://');
}

function renderSvgSafely(container: HTMLElement, svgHtml: string): boolean {
  if (typeof DOMParser !== 'undefined') {
    const doc = new DOMParser().parseFromString(svgHtml, 'image/svg+xml');
    const root = doc.documentElement;
    if (root && root.nodeName.toLowerCase() === 'svg') {
      container.replaceChildren(document.importNode(root, true));
      return true;
    }
  }
  const fallback = document.createElementNS(SVG_NS, 'svg');
  fallback.setAttribute('width', '20');
  fallback.setAttribute('height', '20');
  container.replaceChildren(fallback);
  return false;
}

let cachedStaticProblems: Record<string, ProblemDetail> | null = null;
let retryListenerBound = false;
let pickerListenerBound = false;

export function normalizeProblemId(rawId: string): string {
  const trimmed = rawId.trim();
  if (!trimmed) return '';
  const nFirst = trimmed.match(/^(\d+)_(.+?)_in_(.+)$/i);
  if (nFirst) {
    const inner = String(parseShapeToken(nFirst[2])).toUpperCase();
    const container = String(parseShapeToken(nFirst[3])).toUpperCase();
    return `${nFirst[1]}_${inner}_in_${container}`;
  }
  const familyFirst = trimmed.match(/^(.+?)_in_(.+?)_(\d+)$/i);
  if (familyFirst) {
    const inner = String(parseShapeToken(familyFirst[1])).toUpperCase();
    const container = String(parseShapeToken(familyFirst[2])).toUpperCase();
    return `${familyFirst[3]}_${inner}_in_${container}`;
  }
  return trimmed;
}

export function formatBenchmarkType(status: string | null | undefined): string {
  const s = String(status || '').trim().toLowerCase();
  if (s === 'proved_optimal') return 'Proved Optimal';
  if (s === 'best_known') return 'Published Ref';
  if (s === 'trivial') return 'Trivial';
  if (s === 'frontier') return 'Frontier';
  if (s === 'unsupported') return 'Unsupported';
  return 'No Published Ref';
}

export function formatComparisonStatus(status: string | null | undefined): string {
  const s = String(status || '').trim().toLowerCase();
  if (s === 'new_best') return 'Tighter Bound';
  if (s === 'proved_optimal') return 'Proved Optimal';
  if (s === 'matches_best_known') return 'Matches Ref';
  if (s === 'best_known') return 'Published Ref';
  if (s === 'worse_than_best_known') return 'Searched';
  if (s === 'metric_inversion_skipped') return 'Needs Re-verify';
  if (s === 'first_solve' || s === 'no_best_known' || s === 'frontier_best') return 'First Solve';
  if (s === 'frontier') return 'Frontier';
  if (s === 'trivial') return 'Trivial';
  if (s === 'unattempted') return 'Not Searched';
  return s ? s.replace(/_/g, ' ') : 'Not Searched';
}

function setStageMessage(message: string): void {
  const stage = document.getElementById('pv-svg-stage');
  if (!stage) return;
  const box = document.createElement('div');
  box.className = 'text-xs font-mono text-ink-muted text-center p-6';
  box.textContent = message;
  stage.replaceChildren(box);
}

async function lookupStaticProblem(problemId: string): Promise<ProblemDetail | null> {
  if (!cachedStaticProblems) {
    try {
      const res = await fetch(`${getBasePath()}/static-problems.json`);
      if (res.ok) {
        cachedStaticProblems = (await res.json()) as Record<string, ProblemDetail>;
      } else {
        cachedStaticProblems = {};
      }
    } catch {
      cachedStaticProblems = {};
    }
  }
  const canonicalId = normalizeProblemId(problemId);
  return (
    cachedStaticProblems[problemId] ||
    cachedStaticProblems[canonicalId] ||
    cachedStaticProblems[problemId.toUpperCase()] ||
    null
  );
}

function showUnavailableState(message: string): void {
  setText('pv-subtitle', 'Unable to load problem metadata');
  setStageMessage(message);
  const retryBtn = document.getElementById('pv-retry');
  if (retryBtn) {
    retryBtn.classList.remove('hidden');
  }
}

function renderProblemDetail(prob: ProblemDetail): void {
  const base = getBasePath();
  const slug = toFamilySlug(prob.inner_token, prob.container_token);
  const benchmarkType = prob.benchmark_type || prob.status || 'unattempted';
  const isOptimal = String(benchmarkType).trim().toLowerCase() === 'proved_optimal';
  const solverStatus = prob.comparison_status || prob.status || 'unattempted';

  setText('pv-title', `${prob.id}`);
  setText('pv-subtitle', `${prob.n} x ${prob.inner_token} in ${prob.container_token}`);
  setText('pv-n', String(prob.n));
  setText('pv-benchmark-type', formatBenchmarkType(benchmarkType));
  setText('pv-status', formatComparisonStatus(solverStatus));
  setText('pv-tier', prob.tier || 'benchmark');
  setText('pv-attempts', (prob.total_attempts ?? 0).toLocaleString());
  setText('pv-best-s', typeof prob.best_s === 'number' ? prob.best_s.toFixed(6) : '--');
  setText('pv-ref-s', typeof prob.reference_s === 'number' ? prob.reference_s.toFixed(6) : '--');

  const computedCloseness =
    typeof prob.closeness_pct === 'number' && Number.isFinite(prob.closeness_pct)
      ? prob.closeness_pct
      : typeof prob.best_s === 'number' && typeof prob.reference_s === 'number' && prob.best_s > 0
        ? (prob.reference_s / prob.best_s) * 100.0
        : null;
  setText('pv-closeness', computedCloseness !== null ? `${computedCloseness.toFixed(2)}%` : '--');
  setText('pv-density', typeof prob.density === 'number' && Number.isFinite(prob.density) ? `${(prob.density * 100).toFixed(2)}%` : '--');
  setText('pv-lower-bound', typeof prob.lower_bound_s === 'number' && Number.isFinite(prob.lower_bound_s) ? prob.lower_bound_s.toFixed(6) : '--');
  setText('pv-worker', prob.worker_username ? String(prob.worker_username) : '--');
  setText('pv-verified-at', prob.verified_at ? String(prob.verified_at) : '--');

  const sourceRow = document.getElementById('pv-source-row');
  const sourceNoteEl = document.getElementById('pv-source-note');
  const sourceUrlEl = document.getElementById('pv-source-url') as HTMLAnchorElement | null;
  const hasNote = Boolean(prob.source_note && String(prob.source_note).trim());
  const hasSafeUrl = isSafeHttpUrl(prob.source_url);
  if (sourceRow) {
    sourceRow.classList.toggle('hidden', !hasNote && !hasSafeUrl);
  }
  if (sourceNoteEl) {
    sourceNoteEl.textContent = hasNote ? String(prob.source_note).trim() : '';
    sourceNoteEl.classList.toggle('hidden', !hasNote);
  }
  if (sourceUrlEl) {
    if (hasSafeUrl) {
      sourceUrlEl.href = String(prob.source_url);
      sourceUrlEl.classList.remove('hidden');
    } else {
      sourceUrlEl.href = '#';
      sourceUrlEl.classList.add('hidden');
    }
  }

  const deltaEl = document.getElementById('pv-delta');
  if (deltaEl) {
    if (typeof prob.best_s === 'number' && typeof prob.reference_s === 'number') {
      const diff = prob.best_s - prob.reference_s;
      deltaEl.textContent = diff <= 0 ? diff.toFixed(6) : `+${diff.toFixed(6)}`;
      deltaEl.className = diff < -1e-5 ? 'font-mono text-sm font-bold text-verify' : 'font-mono text-sm font-semibold text-ink-secondary';
    } else {
      deltaEl.textContent = '--';
      deltaEl.className = 'font-mono text-sm font-semibold text-ink-muted';
    }
  }

  const famLink = document.getElementById('pv-family-link') as HTMLAnchorElement | null;
  if (famLink) {
    famLink.href = `${base}/family/${encodeURIComponent(slug)}`;
    famLink.textContent = slug;
  }

  const contributeLink = document.getElementById('pv-contribute-link') as HTMLAnchorElement | null;
  if (contributeLink) {
    contributeLink.href = `${base}/contribute?family=${encodeURIComponent(slug)}&n=${encodeURIComponent(String(prob.n))}`;
  }

  const submitLink = document.getElementById('pv-submit-link') as HTMLAnchorElement | null;
  if (submitLink) {
    submitLink.href = `${base}/submit?family=${encodeURIComponent(slug)}&n=${encodeURIComponent(String(prob.n))}`;
  }

  const stage = document.getElementById('pv-svg-stage');
  const exportSvgBtn = document.getElementById('pv-export-svg') as HTMLButtonElement | null;
  const exportJsonBtn = document.getElementById('pv-export-json') as HTMLButtonElement | null;
  const copyTableBtn = document.getElementById('pv-copy-table') as HTMLButtonElement | null;

  if (Array.isArray(prob.coordinates) && prob.coordinates.length >= prob.n * 2 && typeof prob.best_s === 'number') {
    const solverS = inverseFriedmanMetric(prob.best_s, prob.inner_token, prob.container_token);
    const solPayload = {
      N: prob.n,
      inner_token: prob.inner_token,
      container_token: prob.container_token,
      S: solverS,
      final_metric: prob.best_s,
      values: prob.coordinates,
    };
    const rendered = renderSolutionSvgHtml(solPayload);
    if (!rendered) {
      if (stage) {
        setStageMessage('Unable to render packing geometry for this instance.');
      }
      setText('pv-span', '--');
      if (exportSvgBtn) exportSvgBtn.disabled = true;
      if (exportJsonBtn) exportJsonBtn.disabled = true;
      if (copyTableBtn) copyTableBtn.disabled = true;
      return;
    }

    if (stage) {
      renderSvgSafely(stage, rendered.svgHtml);
      setText('pv-span', `${rendered.spanX.toFixed(4)} x ${rendered.spanY.toFixed(4)}`);
    }
    if (exportSvgBtn) {
      exportSvgBtn.disabled = false;
      exportSvgBtn.setAttribute('data-filename', `${prob.id}.svg`);
    }
    if (exportJsonBtn) {
      exportJsonBtn.disabled = false;
      exportJsonBtn.setAttribute('data-filename', `${prob.id}.json`);
      exportJsonBtn.setAttribute('data-json', JSON.stringify({ problem_id: prob.id, ...solPayload }, null, 2));
    }
    if (copyTableBtn) {
      copyTableBtn.disabled = false;
      const metricSuffix = isOptimal ? '' : '+';
      const rows = [`# ${prob.id} s=${prob.best_s.toFixed(5)}${metricSuffix} (${prob.best_s.toFixed(12)})`];
      const step = prob.coordinates.length >= prob.n * 3 ? 3 : 2;
      for (let i = 0; i < prob.n; i++) {
        const x = prob.coordinates[i * step] ?? 0;
        const y = prob.coordinates[i * step + 1] ?? 0;
        const a = step === 3 ? (prob.coordinates[i * step + 2] ?? 0) : 0;
        rows.push(`${x.toFixed(12)} ${y.toFixed(12)} ${a.toFixed(12)}`);
      }
      const tableText = rows.join('\n');
      copyTableBtn.onclick = async () => {
        try {
          await navigator.clipboard.writeText(tableText);
          copyTableBtn.textContent = 'Copied';
          window.setTimeout(() => {
            copyTableBtn.textContent = 'Copy Table';
          }, 1500);
        } catch {
          copyTableBtn.textContent = 'Copy Failed';
          window.setTimeout(() => {
            copyTableBtn.textContent = 'Copy Table';
          }, 1500);
        }
      };
    }
    setupPackingExportButtons();
  } else if (stage) {
    setStageMessage('No verified coordinate geometry stored yet for this problem.');
    setText('pv-span', '--');
    if (exportSvgBtn) exportSvgBtn.disabled = true;
    if (exportJsonBtn) exportJsonBtn.disabled = true;
    if (copyTableBtn) copyTableBtn.disabled = true;
  }
}

export async function initProblemViewer(): Promise<void> {
  const params = new URLSearchParams(window.location.search);
  const problemId = (params.get('id') || '').trim();
  const statusBanner = document.getElementById('pv-fetch-status');
  const retryBtn = document.getElementById('pv-retry');
  const pickerEl = document.getElementById('pv-picker');
  const pickerForm = document.getElementById('pv-picker-form') as HTMLFormElement | null;
  const pickerInput = document.getElementById('pv-id-input') as HTMLInputElement | null;

  if (retryBtn && !retryListenerBound) {
    retryListenerBound = true;
    retryBtn.addEventListener('click', () => {
      void initProblemViewer();
    });
  }
  if (pickerForm && !pickerListenerBound) {
    pickerListenerBound = true;
    pickerForm.addEventListener('submit', () => {
      if (pickerInput) {
        pickerInput.value = pickerInput.value.trim();
      }
    });
  }
  retryBtn?.classList.add('hidden');

  if (!problemId) {
    pickerEl?.classList.remove('hidden');
    setText('pv-title', 'Select a Problem');
    setText('pv-subtitle', 'Enter a problem ID below or choose one of the featured benchmark instances.');
    if (statusBanner) statusBanner.textContent = 'Waiting for ?id= parameter';
    setStageMessage('Select a problem above to inspect its verified packing geometry.');
    return;
  }

  pickerEl?.classList.add('hidden');
  const canonicalId = normalizeProblemId(problemId);
  if (pickerInput) pickerInput.value = problemId;
  setText('pv-title', canonicalId);
  if (statusBanner) statusBanner.textContent = 'Loading from coordinator...';

  const baseUrl = getDefaultCoordinatorUrl();
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 12000);
  try {
    const res = await fetch(`${baseUrl}/api/v1/problems/${encodeURIComponent(canonicalId)}`, {
      signal: controller.signal,
    });

    if (!res.ok) {
      const staticProb = await lookupStaticProblem(problemId);
      if (staticProb) {
        renderProblemDetail(staticProb);
        if (statusBanner) statusBanner.textContent = 'Offline snapshot (coordinator unreachable)';
        return;
      }
      if (statusBanner) statusBanner.textContent = `Coordinator returned HTTP ${res.status}`;
      showUnavailableState(`Coordinator returned HTTP ${res.status} and no offline snapshot was found for ${canonicalId}.`);
      return;
    }
    const prob = (await res.json()) as ProblemDetail;
    renderProblemDetail(prob);
    if (statusBanner) statusBanner.textContent = 'Live coordinator data';
  } catch (err: unknown) {
    const staticProb = await lookupStaticProblem(problemId);
    if (staticProb) {
      renderProblemDetail(staticProb);
      if (statusBanner) statusBanner.textContent = 'Offline snapshot (coordinator unreachable)';
      return;
    }
    const msg = err instanceof Error ? err.message : String(err);
    if (statusBanner) statusBanner.textContent = `Coordinator unreachable (${msg})`;
    showUnavailableState(`Coordinator unreachable (${msg}) and no offline snapshot was found for ${canonicalId}.`);
  } finally {
    window.clearTimeout(timer);
  }
}

if (typeof window !== 'undefined' && typeof document !== 'undefined' && document.getElementById('problem-viewer-root')) {
  void initProblemViewer();
}
