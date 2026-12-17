// site/src/lib/ui/problem_viewer.ts
import { getDefaultCoordinatorUrl } from '../api';
import {
  inverseFriedmanMetric,
  parseShapeToken,
  renderSolutionSvgHtml,
} from '../visualization/render_packing';
import { setupPackingExportButtons } from '../visualization/packing_export';

interface ProblemDetail {
  id: string;
  inner_token: string;
  container_token: string;
  n: number;
  best_s: number | null;
  reference_s: number | null;
  status: string;
  tier?: string;
  total_attempts?: number;
  coordinates?: number[] | null;
}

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

function formatProblemStatus(status: string): string {
  const s = String(status || '').trim().toLowerCase();
  if (s === 'new_best') return 'NEW BEST';
  if (s === 'proved_optimal') return 'Proved Optimal';
  if (s === 'matches_best_known') return 'Matches Record';
  if (s === 'best_known') return 'Best Known';
  if (s === 'worse_than_best_known') return 'Attempted';
  if (s === 'no_best_known' || s === 'frontier_best') return 'Solved';
  if (s === 'frontier') return 'Frontier';
  if (s === 'trivial') return 'Trivial';
  if (s === 'unattempted') return 'Unattempted';
  return s ? s.replace(/_/g, ' ') : 'Unattempted';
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

  setText('pv-title', `${prob.id}`);
  setText('pv-subtitle', `${prob.n} x ${prob.inner_token} in ${prob.container_token}`);
  setText('pv-n', String(prob.n));
  setText('pv-status', formatProblemStatus(prob.status || 'unattempted'));
  setText('pv-tier', prob.tier || 'benchmark');
  setText('pv-attempts', (prob.total_attempts ?? 0).toLocaleString());
  setText('pv-best-s', typeof prob.best_s === 'number' ? prob.best_s.toFixed(6) : '--');
  setText('pv-ref-s', typeof prob.reference_s === 'number' ? prob.reference_s.toFixed(6) : '--');

  const deltaEl = document.getElementById('pv-delta');
  if (deltaEl) {
    if (typeof prob.best_s === 'number' && typeof prob.reference_s === 'number') {
      const diff = prob.best_s - prob.reference_s;
      deltaEl.textContent = diff <= 0 ? diff.toFixed(6) : `+${diff.toFixed(6)}`;
      deltaEl.className = diff < -1e-6 ? 'font-mono text-sm font-bold text-verify' : 'font-mono text-sm font-semibold text-ink-secondary';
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
    contributeLink.href = `${base}/contribute?family=${encodeURIComponent(slug)}`;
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
    if (stage && rendered) {
      stage.innerHTML = rendered.svgHtml;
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
      const rows = [`# ${prob.id} s=${prob.best_s.toFixed(5)}+ (${prob.best_s.toFixed(12)})`];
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
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 12000);
    const res = await fetch(`${baseUrl}/api/v1/problems/${encodeURIComponent(canonicalId)}`, {
      signal: controller.signal,
    });
    window.clearTimeout(timer);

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
  }
}

initProblemViewer();
