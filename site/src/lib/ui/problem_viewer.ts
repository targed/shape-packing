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
  return (
    cachedStaticProblems[problemId] ||
    cachedStaticProblems[problemId.toUpperCase()] ||
    null
  );
}

function showUnavailableState(message: string): void {
  setText('pv-subtitle', 'Unable to load problem metadata');
  const stage = document.getElementById('pv-svg-stage');
  if (stage) {
    const box = document.createElement('div');
    box.className = 'text-xs font-mono text-slate-400 text-center p-6';
    box.textContent = message;
    stage.replaceChildren(box);
  }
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
  setText('pv-status', prob.status || 'unattempted');
  setText('pv-tier', prob.tier || 'benchmark');
  setText('pv-attempts', (prob.total_attempts ?? 0).toLocaleString());
  setText('pv-best-s', typeof prob.best_s === 'number' ? prob.best_s.toFixed(6) : '--');
  setText('pv-ref-s', typeof prob.reference_s === 'number' ? prob.reference_s.toFixed(6) : '--');

  const deltaEl = document.getElementById('pv-delta');
  if (deltaEl) {
    if (typeof prob.best_s === 'number' && typeof prob.reference_s === 'number') {
      const diff = prob.best_s - prob.reference_s;
      deltaEl.textContent = diff <= 0 ? diff.toFixed(6) : `+${diff.toFixed(6)}`;
      deltaEl.className = diff < -1e-6 ? 'font-mono text-sm font-bold text-verify-light' : 'font-mono text-sm font-semibold text-slate-300';
    } else {
      deltaEl.textContent = '--';
      deltaEl.className = 'font-mono text-sm font-semibold text-slate-400';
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
    setupPackingExportButtons();
  } else if (stage) {
    stage.innerHTML =
      '<div class="text-xs font-mono text-slate-400 text-center p-6">No verified coordinate geometry stored yet for this problem.</div>';
    setText('pv-span', '--');
    if (exportSvgBtn) exportSvgBtn.disabled = true;
    if (exportJsonBtn) exportJsonBtn.disabled = true;
  }
}

export async function initProblemViewer(): Promise<void> {
  const params = new URLSearchParams(window.location.search);
  const problemId = (params.get('id') || '').trim();
  const statusBanner = document.getElementById('pv-fetch-status');
  const retryBtn = document.getElementById('pv-retry');

  if (retryBtn && !retryListenerBound) {
    retryListenerBound = true;
    retryBtn.addEventListener('click', () => {
      void initProblemViewer();
    });
  }
  retryBtn?.classList.add('hidden');

  if (!problemId) {
    setText('pv-title', 'No Problem Selected');
    setText('pv-subtitle', 'Pass ?id=<problem_id> in the URL (for example ?id=21_DOMINO_in_6)');
    if (statusBanner) statusBanner.textContent = 'Waiting for ?id= parameter';
    return;
  }

  setText('pv-title', problemId);
  if (statusBanner) statusBanner.textContent = 'Loading from coordinator...';

  const baseUrl = getDefaultCoordinatorUrl();
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 12000);
    const res = await fetch(`${baseUrl}/api/v1/problems/${encodeURIComponent(problemId)}`, {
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
      showUnavailableState(`Coordinator returned HTTP ${res.status} and no offline snapshot was found for ${problemId}.`);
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
    showUnavailableState(`Coordinator unreachable (${msg}) and no offline snapshot was found for ${problemId}.`);
  }
}

initProblemViewer();
