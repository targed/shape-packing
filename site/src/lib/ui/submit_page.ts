import {
  DEFAULT_COORDINATOR_URL,
  validateCoordinatorUrl,
} from '../api.ts';
import {
  generatePackingSvgElements,
  type SolutionData,
} from '../visualization/render_packing.ts';
import {
  canonicalTokenString,
  estimateMinimalEnclosingScale,
  formatCoordinatesTable,
  inferProblemFromFilename,
  parsePackingSubmission,
  type AngleUnit,
  type ScaleMode,
} from '../submission_parser.ts';

interface FamilyEntry {
  slug: string;
  name: string;
  inner: string;
  container: string;
  tier: string;
  maxN: number;
}

interface SnapshotEntry {
  best: number | null;
  hasSolution: boolean;
  status: string;
}

interface CatalogPayload {
  families: FamilyEntry[];
  snapshot: Record<string, [number | null, boolean, string]>;
}

interface LiveProblemState {
  problemId: string;
  bestS: number | null;
  referenceS: number | null;
  status: string;
  hasSolution: boolean;
  sourceNote: string | null;
  sourceUrl: string | null;
  isSnapshot?: boolean;
}

interface StagedItem {
  id: string;
  label: string;
  rawText: string;
  problemId: string;
  familySlug: string;
  innerToken: string;
  containerToken: string;
  n: number;
  values: number[];
  metricS: number | null;
  containerS: number | null;
  angleUnit: AngleUnit;
  scaleMode: ScaleMode;
  unitInnerScale: number | null;
  sourceNote: string;
  sourceUrl: string;
  warnings: string[];
  parseError: string | null;
  liveState: LiveProblemState | null;
  submitState: 'ready' | 'submitting' | 'accepted' | 'backfill' | 'duplicate' | 'rejected';
  submitMessage: string;
}

const SVG_NS = 'http://www.w3.org/2000/svg';
const RECORD_MIN_IMPROVEMENT = 1e-5;
const BACKFILL_TOLERANCE = 1e-4;

function isValidHttpUrl(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return true;
  try {
    const parsed = new URL(trimmed);
    if (parsed.username || parsed.password) return false;
    return parsed.protocol === 'http:' || parsed.protocol === 'https:';
  } catch {
    return false;
  }
}

function getOrCreateWorkerId(): string {
  let wid = window.localStorage.getItem('shape_packing_worker_id');
  if (!wid || !wid.trim()) {
    const suffix =
      typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
        ? crypto.randomUUID()
        : Math.random().toString(36).slice(2) + Date.now().toString(36);
    wid = 'web-' + suffix;
    window.localStorage.setItem('shape_packing_worker_id', wid);
  }
  return wid;
}

function loadWorkerSecrets(): Record<string, string> {
  try {
    const raw = window.localStorage.getItem('shape_packing_worker_secrets');
    if (!raw) return {};
    const parsed = JSON.parse(raw);
    return parsed && typeof parsed === 'object' ? parsed : {};
  } catch {
    return {};
  }
}

function saveWorkerSecrets(secrets: Record<string, string>): void {
  try {
    window.localStorage.setItem('shape_packing_worker_secrets', JSON.stringify(secrets));
  } catch {
    // Ignore storage quota errors
  }
}

function triggerDownload(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  document.body.removeChild(a);
  window.setTimeout(() => URL.revokeObjectURL(url), 1000);
}

function makeBadge(text: string, tone: 'neutral' | 'sky' | 'amber' | 'emerald' | 'rose'): HTMLSpanElement {
  const span = document.createElement('span');
  const toneMap: Record<string, string> = {
    neutral: 'bg-surface-elevated text-ink-secondary border-hairline',
    sky: 'bg-blueprint/10 text-blueprint border-blueprint/30',
    amber: 'bg-cadmium/15 text-cadmium border-cadmium/40',
    emerald: 'bg-verify/15 text-verify border-verify/40',
    rose: 'bg-rose-50 text-rose-700 border-rose-200',
  };
  span.className = `inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-mono font-semibold border ${toneMap[tone]}`;
  span.textContent = text;
  return span;
}

export async function initSubmitPage(): Promise<void> {
  const rootEl = document.getElementById('submit-page-root');
  const basePath = (rootEl?.getAttribute('data-base') || '').replace(/\/$/, '');
  const inlineAlert = document.getElementById('submit-inline-alert');
  const statusLog = document.getElementById('submit-status-log');

  function appendStatus(msg: string): void {
    if (!statusLog) return;
    const row = document.createElement('div');
    row.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
    statusLog.appendChild(row);
    statusLog.scrollTop = statusLog.scrollHeight;
  }

  function showInlineAlert(msg: string): void {
    if (!inlineAlert) return;
    inlineAlert.textContent = msg;
    inlineAlert.classList.remove('hidden');
  }

  function clearInlineAlert(): void {
    if (!inlineAlert) return;
    inlineAlert.textContent = '';
    inlineAlert.classList.add('hidden');
  }

  let catalog: CatalogPayload | null = null;
  const catalogUrl = `${basePath}/submit-catalog.json`;
  try {
    const res = await fetch(catalogUrl);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    catalog = (await res.json()) as CatalogPayload;
  } catch (err) {
    const msg = `Failed to load problem catalog (${err instanceof Error ? err.message : String(err)}).`;
    showInlineAlert(msg);
    appendStatus(msg);
    return;
  }
  if (!catalog || !Array.isArray(catalog.families)) {
    showInlineAlert('Problem catalog payload was empty or malformed.');
    return;
  }

  const familyBySlug = new Map<string, FamilyEntry>();
  const familyByTokens = new Map<string, FamilyEntry>();
  for (const fam of catalog.families) {
    familyBySlug.set(fam.slug, fam);
    familyByTokens.set(`${fam.inner}_in_${fam.container}`, fam);
  }

  const snapshotMap = new Map<string, SnapshotEntry>();
  for (const [pid, tuple] of Object.entries(catalog.snapshot || {})) {
    snapshotMap.set(pid, { best: tuple[0], hasSolution: Boolean(tuple[1]), status: tuple[2] });
  }

  // DOM references
  const usernameInput = document.getElementById('submit-username') as HTMLInputElement | null;
  const serverUrlInput = document.getElementById('submit-server-url') as HTMLInputElement | null;
  const workerIdBadge = document.getElementById('submit-worker-id-badge');
  const resetAuthBtn = document.getElementById('btn-reset-auth');
  const sourceNoteInput = document.getElementById('submit-source-note') as HTMLInputElement | null;
  const sourceUrlInput = document.getElementById('submit-source-url') as HTMLInputElement | null;
  const familyFilterInput = document.getElementById('submit-family-filter') as HTMLInputElement | null;
  const familySelect = document.getElementById('submit-family') as HTMLSelectElement | null;
  const nInput = document.getElementById('submit-n') as HTMLInputElement | null;
  const angleSelect = document.getElementById('submit-angle-unit') as HTMLSelectElement | null;
  const scaleSelect = document.getElementById('submit-scale-mode') as HTMLSelectElement | null;
  const unitRWrap = document.getElementById('submit-unit-r-wrap');
  const unitRInput = document.getElementById('submit-unit-r') as HTMLInputElement | null;
  const metricSInput = document.getElementById('submit-metric-s') as HTMLInputElement | null;
  const autoEstimateBtn = document.getElementById('btn-auto-estimate');
  const rawInput = document.getElementById('submit-raw-input') as HTMLTextAreaElement | null;
  const loadExampleBtn = document.getElementById('btn-load-example');
  const stageBtn = document.getElementById('btn-stage-pasted');
  const dropzone = document.getElementById('submit-dropzone');
  const fileInput = document.getElementById('submit-file-input') as HTMLInputElement | null;

  const previewSvgHost = document.getElementById('preview-svg-host');
  const previewTitle = document.getElementById('preview-title');
  const previewBadgeHost = document.getElementById('preview-badge-host');
  const previewMetrics = document.getElementById('preview-metrics');
  const previewWarnings = document.getElementById('preview-warnings');
  const submitSelectedBtn = document.getElementById('btn-submit-selected') as HTMLButtonElement | null;

  const queueBody = document.getElementById('submit-queue-body');
  const queueCount = document.getElementById('submit-queue-count');
  const submitAllBtn = document.getElementById('btn-submit-all') as HTMLButtonElement | null;
  const cancelBatchBtn = document.getElementById('btn-cancel-batch') as HTMLButtonElement | null;
  const batchProgressEl = document.getElementById('submit-batch-progress');
  const clearQueueBtn = document.getElementById('btn-clear-queue') as HTMLButtonElement | null;

  const receiptCard = document.getElementById('submit-receipt-card');
  const receiptSummary = document.getElementById('submit-receipt-summary');
  const dlSvgBtn = document.getElementById('btn-receipt-svg');
  const dlJsonBtn = document.getElementById('btn-receipt-json');
  const copyTableBtn = document.getElementById('btn-receipt-copy');

  const liveCache = new Map<string, LiveProblemState>();
  const stagedItems: StagedItem[] = [];
  let selectedId: string | null = null;
  let latestReceiptItem: StagedItem | null = null;
  let latestReceiptSvg: SVGSVGElement | null = null;
  let lastRenderedSvg: SVGSVGElement | null = null;
  let batchCancelled = false;
  let isBatchSubmitting = false;

  // Restore saved preferences
  if (usernameInput) {
    usernameInput.value = window.localStorage.getItem('shape_packing_username') || 'community_contributor';
  }
  if (serverUrlInput) {
    serverUrlInput.value =
      validateCoordinatorUrl(window.localStorage.getItem('shape_packing_coordinator_url'), { allowCustomHttps: true }) ||
      DEFAULT_COORDINATOR_URL;
  }
  if (workerIdBadge) {
    workerIdBadge.textContent = getOrCreateWorkerId();
  }

  function getSelectedFamily(): FamilyEntry {
    const slug = familySelect?.value || '';
    return familyBySlug.get(slug) || catalog!.families[0];
  }

  function populateFamilyOptions(filterText: string, preserveSlug?: string): void {
    if (!familySelect) return;
    const q = filterText.trim().toLowerCase();
    const current = preserveSlug || familySelect.value || catalog!.families[0]?.slug;
    const filtered = catalog!.families.filter(
      (f) =>
        !q ||
        f.slug.toLowerCase().includes(q) ||
        f.name.toLowerCase().includes(q) ||
        f.inner.toLowerCase().includes(q) ||
        f.container.toLowerCase().includes(q)
    );

    familySelect.replaceChildren();
    for (const fam of filtered) {
      const opt = document.createElement('option');
      opt.value = fam.slug;
      opt.textContent = `${fam.name} (${fam.slug})`;
      if (fam.slug === current) opt.selected = true;
      familySelect.appendChild(opt);
    }
    if (!familySelect.value && filtered.length > 0) {
      familySelect.value = filtered[0].slug;
    }
  }

  function getCoordinatorUrl(): string | null {
    const raw = serverUrlInput?.value.trim() || DEFAULT_COORDINATOR_URL;
    return validateCoordinatorUrl(raw, { allowCustomHttps: true });
  }

  async function fetchLiveProblemState(problemId: string): Promise<LiveProblemState | null> {
    if (liveCache.has(problemId)) return liveCache.get(problemId)!;

    const snap = snapshotMap.get(problemId);
    const baseUrl = getCoordinatorUrl();
    if (baseUrl) {
      try {
        const res = await fetch(`${baseUrl}/api/v1/problems/${encodeURIComponent(problemId)}`);
        if (res.ok) {
          const data = await res.json();
          const state: LiveProblemState = {
            problemId,
            bestS: data.best_s !== null && data.best_s !== undefined ? Number(data.best_s) : null,
            referenceS: data.reference_s !== null && data.reference_s !== undefined ? Number(data.reference_s) : null,
            status: String(data.status || 'unattempted'),
            hasSolution: Array.isArray(data.coordinates) && data.coordinates.length > 0,
            sourceNote: data.source_note ?? data.source_attribution ?? null,
            sourceUrl: data.source_url ?? null,
            isSnapshot: false,
          };
          liveCache.set(problemId, state);
          return state;
        }
      } catch {
        // Offline or network unreachable; fall back to snapshot
      }
    }

    if (snap) {
      return {
        problemId,
        bestS: snap.best,
        referenceS: snap.best,
        status: snap.status,
        hasSolution: snap.hasSolution,
        sourceNote: null,
        sourceUrl: null,
        isSnapshot: true,
      };
    }
    return null;
  }

  function buildSvgElement(sol: SolutionData): SVGSVGElement | null {
    const data = generatePackingSvgElements(sol);
    if (!data) return null;

    const svg = document.createElementNS(SVG_NS, 'svg');
    svg.setAttribute('viewBox', data.viewBox);
    svg.setAttribute('class', 'w-full h-full overflow-visible');

    // Origin crosshairs
    const crossG = document.createElementNS(SVG_NS, 'g');
    crossG.setAttribute('opacity', '0.35');
    for (const [x1, y1, x2, y2] of [
      [data.minX, 0, data.maxX, 0],
      [0, data.minY, 0, data.maxY],
    ]) {
      const line = document.createElementNS(SVG_NS, 'line');
      line.setAttribute('x1', String(x1));
      line.setAttribute('y1', String(y1));
      line.setAttribute('x2', String(x2));
      line.setAttribute('y2', String(y2));
      line.setAttribute('stroke', '#64748b');
      line.setAttribute('stroke-width', '0.02');
      line.setAttribute('stroke-dasharray', '0.1,0.1');
      crossG.appendChild(line);
    }
    svg.appendChild(crossG);

    // Container
    if (data.containerArcPath) {
      const p = document.createElementNS(SVG_NS, 'path');
      p.setAttribute('d', data.containerArcPath);
      p.setAttribute('fill', 'none');
      p.setAttribute('stroke', '#94a3b8');
      p.setAttribute('stroke-width', '0.045');
      p.setAttribute('stroke-dasharray', '0.12,0.12');
      svg.appendChild(p);
    } else if (data.isContainerCircle) {
      const c = document.createElementNS(SVG_NS, 'circle');
      c.setAttribute('cx', '0');
      c.setAttribute('cy', '0');
      c.setAttribute('r', data.S.toFixed(4));
      c.setAttribute('fill', 'none');
      c.setAttribute('stroke', '#94a3b8');
      c.setAttribute('stroke-width', '0.045');
      c.setAttribute('stroke-dasharray', '0.12,0.12');
      svg.appendChild(c);
    } else if (data.containerVertices) {
      const poly = document.createElementNS(SVG_NS, 'polygon');
      poly.setAttribute('points', data.containerVertices.map((pt) => `${pt.x.toFixed(4)},${pt.y.toFixed(4)}`).join(' '));
      poly.setAttribute('fill', 'none');
      poly.setAttribute('stroke', '#94a3b8');
      poly.setAttribute('stroke-width', '0.045');
      poly.setAttribute('stroke-dasharray', '0.12,0.12');
      svg.appendChild(poly);
    }

    // Inner shapes
    for (const s of data.shapes) {
      if (s.isCircle) {
        const c = document.createElementNS(SVG_NS, 'circle');
        c.setAttribute('cx', s.cx.toFixed(4));
        c.setAttribute('cy', s.cy.toFixed(4));
        c.setAttribute('r', '1');
        c.setAttribute('fill', s.color);
        c.setAttribute('fill-opacity', '0.28');
        c.setAttribute('stroke', s.color);
        c.setAttribute('stroke-width', '0.035');
        svg.appendChild(c);
      } else if (s.vertices) {
        const poly = document.createElementNS(SVG_NS, 'polygon');
        poly.setAttribute('points', s.vertices.map((pt) => `${pt.x.toFixed(4)},${pt.y.toFixed(4)}`).join(' '));
        poly.setAttribute('fill', s.color);
        poly.setAttribute('fill-opacity', '0.28');
        poly.setAttribute('stroke', s.color);
        poly.setAttribute('stroke-width', '0.035');
        svg.appendChild(poly);
      }
    }

    return svg;
  }

  function classifyItemOutcome(item: StagedItem): { text: string; tone: 'neutral' | 'sky' | 'amber' | 'emerald' | 'rose' } {
    if (item.parseError) return { text: 'Parse Error', tone: 'rose' };
    if (!item.metricS || item.metricS <= 0) return { text: 'Needs Metric s', tone: 'amber' };
    const st = item.liveState;
    if (st?.status === 'unsupported') return { text: 'Unsupported Shape', tone: 'rose' };
    if (st && st.bestS !== null) {
      if (item.metricS < st.bestS - RECORD_MIN_IMPROVEMENT) {
        return { text: `Improves by ${(st.bestS - item.metricS).toFixed(5)}`, tone: 'amber' };
      }
      if (Math.abs(item.metricS - st.bestS) <= BACKFILL_TOLERANCE && !st.hasSolution) {
        return { text: 'Geometry Backfill', tone: 'sky' };
      }
      if (Math.abs(item.metricS - st.bestS) <= BACKFILL_TOLERANCE && st.hasSolution) {
        return { text: 'Already Archived', tone: 'neutral' };
      }
      return { text: 'Higher than Active Best', tone: 'neutral' };
    }
    return { text: 'New Solution Ready', tone: 'emerald' };
  }

  function renderPreview(item: StagedItem | null): void {
    if (!previewSvgHost || !previewTitle || !previewBadgeHost || !previewMetrics || !previewWarnings) return;
    previewBadgeHost.replaceChildren();
    previewWarnings.replaceChildren();
    previewMetrics.replaceChildren();
    lastRenderedSvg = null;

    if (!item) {
      previewTitle.textContent = 'No packing selected';
      const empty = document.createElement('div');
      empty.className = 'text-xs font-mono text-ink-muted text-center px-4';
      empty.textContent = 'Paste coordinates or drop files on the left to inspect and verify geometry.';
      previewSvgHost.replaceChildren(empty);
      if (submitSelectedBtn) submitSelectedBtn.disabled = true;
      return;
    }

    previewTitle.textContent = `${item.problemId} (${item.label})`;
    const outcome = classifyItemOutcome(item);
    previewBadgeHost.appendChild(makeBadge(outcome.text, outcome.tone));

    if (item.parseError || item.values.length === 0) {
      const errBox = document.createElement('div');
      errBox.className = 'text-xs font-mono text-rose-700 text-center px-4';
      errBox.textContent = item.parseError || 'No coordinates available.';
      previewSvgHost.replaceChildren(errBox);
      if (submitSelectedBtn) submitSelectedBtn.disabled = true;
      return;
    }

    const est = estimateMinimalEnclosingScale(item.values, item.innerToken, item.containerToken);
    const effectiveMetric = item.metricS ?? est.metricS;
    const svgEl = buildSvgElement({
      N: item.n,
      S: item.containerS ?? est.S,
      final_metric: effectiveMetric,
      inner_token: item.innerToken,
      container_token: item.containerToken,
      values: item.values,
    });
    if (svgEl) {
      lastRenderedSvg = svgEl;
      previewSvgHost.replaceChildren(svgEl);
    }

    const geometryLabel = item.liveState?.isSnapshot ? 'Stored Geometry (offline snapshot)' : 'Stored Geometry';
    const geometryValue = item.liveState
      ? item.liveState.hasSolution
        ? (item.liveState.isSnapshot ? 'Present (snapshot)' : 'Present')
        : (item.liveState.isSnapshot ? 'Missing (snapshot)' : 'Missing (backfill open)')
      : 'Checking...';
    const rows: [string, string][] = [
      ['Canonical Problem', item.problemId],
      ['Shapes (N)', String(item.n)],
      ['Submitted Metric (s)', item.metricS !== null ? item.metricS.toFixed(8) : `Auto-estimated: ${est.metricS.toFixed(8)}`],
      ['Previous Best', item.liveState?.bestS !== null && item.liveState?.bestS !== undefined ? item.liveState.bestS.toFixed(8) : 'None yet'],
      [geometryLabel, geometryValue],
    ];

    for (const [k, v] of rows) {
      const row = document.createElement('div');
      row.className = 'flex items-center justify-between gap-2 text-xs font-mono py-1 border-b border-hairline/60 last:border-b-0';
      const kSpan = document.createElement('span');
      kSpan.className = 'text-ink-muted';
      kSpan.textContent = k;
      const vSpan = document.createElement('span');
      vSpan.className = 'text-ink font-semibold text-right';
      vSpan.textContent = v;
      row.append(kSpan, vSpan);
      previewMetrics.appendChild(row);
    }

    const warnList = [...item.warnings];
    if (est.flatEdgeViolation) {
      const rule = item.containerToken === 'SEMICIRCLE' ? 'y >= 0' : 'x >= 0 and y >= 0';
      warnList.push(
        `Boundary check warning: one or more shapes cross the flat cut-edge of ${item.containerToken} (${rule}).`
      );
    }
    if (item.metricS !== null && Math.abs(item.metricS - est.metricS) > 0.05 * est.metricS) {
      warnList.push(
        `Metric mismatch check: supplied s=${item.metricS.toFixed(5)} differs from estimated bounding s=${est.metricS.toFixed(5)}. Confirm scale or angle unit (deg/rad) before submitting.`
      );
    }
    for (const w of warnList) {
      const wp = document.createElement('div');
      wp.className = 'text-[11px] font-mono text-cadmium bg-cadmium/10 border border-cadmium/30 rounded-md px-2.5 py-1.5';
      wp.textContent = w;
      previewWarnings.appendChild(wp);
    }

    if (submitSelectedBtn) {
      submitSelectedBtn.disabled = Boolean(item.parseError || item.submitState === 'submitting');
    }
  }

  function renderQueue(): void {
    if (!queueBody) return;
    if (queueCount) queueCount.textContent = String(stagedItems.length);
    if (submitAllBtn) submitAllBtn.disabled = stagedItems.length === 0 || isBatchSubmitting;
    if (clearQueueBtn) clearQueueBtn.disabled = stagedItems.length === 0 || isBatchSubmitting;

    if (stagedItems.length === 0) {
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = 5;
      td.className = 'px-4 py-6 text-center text-xs font-mono text-ink-muted';
      td.textContent = 'Queue empty. Stage pasted coordinates or drop files above.';
      tr.appendChild(td);
      queueBody.replaceChildren(tr);
      renderPreview(null);
      return;
    }

    queueBody.replaceChildren();
    for (const item of stagedItems) {
      const tr = document.createElement('tr');
      const isSelected = item.id === selectedId;
      tr.className = `cursor-pointer transition-colors ${isSelected ? 'bg-blueprint/10' : 'hover:bg-surface-elevated/60'}`;
      tr.tabIndex = 0;
      tr.setAttribute('aria-selected', isSelected ? 'true' : 'false');
      const selectRow = () => {
        selectedId = item.id;
        syncFormFromItem(item);
        renderQueue();
        renderPreview(item);
      };
      tr.addEventListener('click', selectRow);
      tr.addEventListener('keydown', (e) => {
        if (e.key === 'Enter' || e.key === ' ') {
          if (e.target instanceof HTMLElement && e.target.closest('button')) return;
          e.preventDefault();
          selectRow();
        }
      });

      const tdProblem = document.createElement('td');
      tdProblem.className = 'px-3 py-2.5 font-mono text-xs text-ink font-semibold';
      tdProblem.textContent = item.problemId;

      const tdFile = document.createElement('td');
      tdFile.className = 'px-3 py-2.5 font-mono text-[11px] text-ink-muted truncate max-w-[140px]';
      tdFile.textContent = item.label;

      const tdMetric = document.createElement('td');
      tdMetric.className = 'px-3 py-2.5 font-mono text-xs text-right text-ink tabular-nums';
      tdMetric.textContent = item.metricS !== null ? item.metricS.toFixed(6) : 'Auto';

      const tdStatus = document.createElement('td');
      tdStatus.className = 'px-3 py-2.5 text-center';
      if (item.submitState === 'accepted') {
        tdStatus.appendChild(makeBadge('Verified New Best', 'amber'));
      } else if (item.submitState === 'backfill') {
        tdStatus.appendChild(makeBadge('Geometry Backfilled', 'emerald'));
      } else if (item.submitState === 'duplicate') {
        tdStatus.appendChild(makeBadge('Duplicate / Tied', 'neutral'));
      } else if (item.submitState === 'rejected') {
        tdStatus.appendChild(makeBadge('Rejected', 'rose'));
      } else if (item.submitState === 'submitting') {
        tdStatus.appendChild(makeBadge('Verifying...', 'sky'));
      } else {
        const outcome = classifyItemOutcome(item);
        tdStatus.appendChild(makeBadge(outcome.text, outcome.tone));
      }

      const tdAct = document.createElement('td');
      tdAct.className = 'px-3 py-2.5 text-right';
      const rmBtn = document.createElement('button');
      rmBtn.type = 'button';
      rmBtn.className = 'compact-btn min-h-[28px] px-2.5 py-1 rounded-md text-[10px] font-mono bg-surface-elevated hover:bg-rose-50 text-ink-secondary hover:text-rose-700 border border-hairline cursor-pointer';
      rmBtn.textContent = 'Remove';
      rmBtn.addEventListener('click', (e) => {
        e.stopPropagation();
        const idx = stagedItems.findIndex((x) => x.id === item.id);
        if (idx >= 0) stagedItems.splice(idx, 1);
        if (selectedId === item.id) {
          selectedId = stagedItems[0]?.id ?? null;
        }
        renderQueue();
      });
      tdAct.appendChild(rmBtn);

      tr.append(tdProblem, tdFile, tdMetric, tdStatus, tdAct);
      queueBody.appendChild(tr);
    }

    const active = stagedItems.find((x) => x.id === selectedId) || stagedItems[0] || null;
    if (active) {
      selectedId = active.id;
      renderPreview(active);
    }
  }

  function syncFormFromItem(item: StagedItem): void {
    const fam = familyBySlug.get(item.familySlug) || familyByTokens.get(`${item.innerToken}_in_${item.containerToken}`);
    if (fam && familySelect) {
      if (familyFilterInput) familyFilterInput.value = '';
      populateFamilyOptions('', fam.slug);
    }
    if (nInput && item.n > 0) nInput.value = String(item.n);
    if (metricSInput) metricSInput.value = item.metricS !== null ? String(item.metricS) : '';
    if (angleSelect) angleSelect.value = item.angleUnit;
    if (scaleSelect) {
      scaleSelect.value = item.scaleMode;
      if (unitRWrap) unitRWrap.classList.toggle('hidden', item.scaleMode !== 'unit_container');
    }
    if (unitRInput && item.unitInnerScale) unitRInput.value = String(item.unitInnerScale);
    if (sourceNoteInput && item.sourceNote) sourceNoteInput.value = item.sourceNote;
    if (sourceUrlInput && item.sourceUrl) sourceUrlInput.value = item.sourceUrl;
  }

  function buildItemFromSource(rawText: string, label: string, useFormProblem = false): StagedItem {
    const angleUnit = (angleSelect?.value === 'deg' ? 'deg' : 'rad') as AngleUnit;
    const scaleMode = (scaleSelect?.value === 'unit_container' ? 'unit_container' : 'native') as ScaleMode;
    const unitInnerScale = unitRInput?.value ? Number(unitRInput.value) : null;
    const selectedFam = getSelectedFamily();
    const formN = Math.max(1, parseInt(nInput?.value || '1', 10) || 1);

    const hint = inferProblemFromFilename(label);
    const parsed = parsePackingSubmission(rawText, {
      angleUnit,
      scaleMode,
      unitInnerScale,
      innerToken: selectedFam.inner,
      containerToken: selectedFam.container,
    });

    let fam = selectedFam;
    let n = parsed.ok && parsed.n > 0 ? parsed.n : formN;
    if (!useFormProblem) {
      if (parsed.innerTokenHint && parsed.containerTokenHint) {
        fam = familyByTokens.get(`${parsed.innerTokenHint}_in_${parsed.containerTokenHint}`) || fam;
      } else if (hint.familySlug) {
        fam = familyByTokens.get(hint.familySlug) || fam;
      } else if (parsed.problemHint) {
        const m = parsed.problemHint.match(/^(\d+)_([a-zA-Z0-9-]+)_in_([a-zA-Z0-9-]+)$/);
        if (m) {
          const iTok = canonicalTokenString(m[2]);
          const cTok = canonicalTokenString(m[3]);
          if (iTok && cTok) {
            fam = familyByTokens.get(`${iTok}_in_${cTok}`) || fam;
          }
          n = parseInt(m[1], 10) || n;
        }
      }
      if (hint.n && (!parsed.ok || parsed.n === 0)) n = hint.n;
    }

    const problemId = `${n}_${fam.inner}_in_${fam.container}`;
    const manualS = metricSInput?.value ? Number(metricSInput.value) : null;
    let metricS = parsed.metricS ?? (useFormProblem && manualS && manualS > 0 ? manualS : null);
    let containerS = parsed.containerS;
    if (metricS === null && parsed.ok && parsed.values.length >= 3) {
      const est = estimateMinimalEnclosingScale(parsed.values, fam.inner, fam.container);
      metricS = est.metricS;
      containerS = est.S;
    }

    const item: StagedItem = {
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 8)}`,
      label,
      rawText,
      problemId,
      familySlug: fam.slug,
      innerToken: fam.inner,
      containerToken: fam.container,
      n,
      values: parsed.values,
      metricS,
      containerS,
      angleUnit,
      scaleMode,
      unitInnerScale,
      sourceNote: sourceNoteInput?.value.trim() || parsed.sourceNoteHint || '',
      sourceUrl: sourceUrlInput?.value.trim() || '',
      warnings: parsed.warnings,
      parseError: parsed.ok ? null : (parsed.error || 'Could not parse input.'),
      liveState: null,
      submitState: 'ready',
      submitMessage: '',
    };

    void fetchLiveProblemState(problemId).then((st) => {
      item.liveState = st;
      renderQueue();
    });

    return item;
  }

  async function ensureRegisteredWorker(serverUrl: string): Promise<{ workerId: string; secret: string }> {
    const username = usernameInput?.value.trim() || 'community_contributor';
    window.localStorage.setItem('shape_packing_username', username);
    window.localStorage.setItem('shape_packing_coordinator_url', serverUrl);

    let workerId = getOrCreateWorkerId();
    const secrets = loadWorkerSecrets();
    let secret = secrets[workerId];

    const headers: Record<string, string> = { 'Content-Type': 'application/json' };
    if (secret) headers['Authorization'] = `Bearer ${secret}`;

    const regRes = await fetch(`${serverUrl}/api/v1/workers/register`, {
      method: 'POST',
      headers,
      body: JSON.stringify({
        worker_id: workerId,
        username,
        client_type: 'web',
      }),
    });

    if (!regRes.ok) {
      throw new Error(`Registration failed (HTTP ${regRes.status})`);
    }
    const reg = await regRes.json();
    if (typeof reg.worker_id === 'string' && reg.worker_id) {
      workerId = reg.worker_id;
      window.localStorage.setItem('shape_packing_worker_id', workerId);
      if (workerIdBadge) workerIdBadge.textContent = workerId;
    }
    if (typeof reg.worker_secret === 'string' && reg.worker_secret) {
      secret = reg.worker_secret;
      secrets[workerId] = secret;
      saveWorkerSecrets(secrets);
    }
    if (!secret) {
      throw new Error('Coordinator did not return a worker credential.');
    }
    return { workerId, secret };
  }

  function showReceipt(item: StagedItem): void {
    latestReceiptItem = item;
    const est = estimateMinimalEnclosingScale(item.values, item.innerToken, item.containerToken);
    latestReceiptSvg = buildSvgElement({
      N: item.n,
      S: item.containerS ?? est.S,
      final_metric: item.metricS ?? est.metricS,
      inner_token: item.innerToken,
      container_token: item.containerToken,
      values: item.values,
    });
    if (!receiptCard || !receiptSummary) return;
    receiptCard.classList.remove('hidden');
    receiptSummary.textContent =
      `Verified ${item.problemId} (s = ${(item.metricS ?? 0).toFixed(8)})` +
      (item.sourceNote ? ` | Credit: ${item.sourceNote}` : '');
  }

  async function submitSingleItem(item: StagedItem): Promise<void> {
    if (item.parseError || item.values.length === 0) {
      const msg = `Skipped ${item.label}: ${item.parseError || 'no coordinates'}`;
      appendStatus(msg);
      showInlineAlert(msg);
      return;
    }
    const serverUrl = getCoordinatorUrl();
    if (!serverUrl) {
      const msg = 'Invalid coordinator URL. Must use https:// or localhost.';
      appendStatus(msg);
      showInlineAlert(msg);
      return;
    }
    const srcUrl = item.sourceUrl.trim();
    if (srcUrl && !isValidHttpUrl(srcUrl)) {
      item.submitState = 'rejected';
      item.submitMessage = 'Source URL must begin with http:// or https://';
      appendStatus(`Rejected ${item.problemId}: ${item.submitMessage}`);
      showInlineAlert(item.submitMessage);
      renderQueue();
      return;
    }
    clearInlineAlert();

    const est = estimateMinimalEnclosingScale(item.values, item.innerToken, item.containerToken);
    const metricS = item.metricS ?? est.metricS;
    item.metricS = metricS;
    item.submitState = 'submitting';
    renderQueue();

    try {
      const creds = await ensureRegisteredWorker(serverUrl);
      const payload: Record<string, unknown> = {
        worker_id: creds.workerId,
        problem: item.problemId,
        s: metricS,
        coordinates: item.values,
      };
      if (item.sourceNote.trim()) payload.source_note = item.sourceNote.trim();
      if (srcUrl) payload.source_url = srcUrl;

      let res = await fetch(`${serverUrl}/api/v1/solutions`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          Authorization: `Bearer ${creds.secret}`,
        },
        body: JSON.stringify(payload),
      });

      if (res.status === 429) {
        const retryAfter = Math.min(30, Math.max(2, parseInt(res.headers.get('Retry-After') || '6', 10)));
        appendStatus(`Rate limit reached for ${item.problemId}. Waiting ${retryAfter}s...`);
        await new Promise((r) => window.setTimeout(r, retryAfter * 1000));
        res = await fetch(`${serverUrl}/api/v1/solutions`, {
          method: 'POST',
          headers: {
            'Content-Type': 'application/json',
            Authorization: `Bearer ${creds.secret}`,
          },
          body: JSON.stringify(payload),
        });
      }

      const body = await res.json().catch(() => ({}));
      if (!res.ok) {
        item.submitState = 'rejected';
        item.submitMessage = String(body.message || body.detail || `HTTP ${res.status}`);
        appendStatus(`Rejected ${item.problemId}: ${item.submitMessage}`);
      } else if (body.is_new_record) {
        item.submitState = 'accepted';
        item.submitMessage = String(body.message || 'New improved bound verified.');
        appendStatus(`Accepted ${item.problemId} (s=${Number(body.metric_s ?? metricS).toFixed(6)}): New improved bound!`);
        showReceipt(item);
      } else if (body.backfilled_geometry) {
        item.submitState = 'backfill';
        item.submitMessage = String(body.message || 'Verified geometry archived.');
        appendStatus(`Archived ${item.problemId} (s=${Number(body.metric_s ?? metricS).toFixed(6)}): Verified missing geometry.`);
        showReceipt(item);
      } else {
        item.submitState = 'duplicate';
        item.submitMessage = String(body.message || 'Already archived or not tighter.');
        appendStatus(`Duplicate ${item.problemId}: ${item.submitMessage}`);
      }
      liveCache.delete(item.problemId);
      item.liveState = await fetchLiveProblemState(item.problemId);
    } catch (err) {
      item.submitState = 'rejected';
      item.submitMessage = err instanceof Error ? err.message : String(err);
      appendStatus(`Error submitting ${item.problemId}: ${item.submitMessage}`);
    }
    renderQueue();
  }

  function applySelectedFormToActiveItem(): void {
    const active = stagedItems.find((x) => x.id === selectedId);
    if (!active || !active.rawText) return;
    const updated = buildItemFromSource(active.rawText, active.label, true);
    updated.id = active.id;
    const idx = stagedItems.findIndex((x) => x.id === active.id);
    if (idx >= 0) stagedItems[idx] = updated;
    renderQueue();
  }

  // Event bindings
  const urlParams = new URLSearchParams(window.location.search);
  const initialFamilyParam = urlParams.get('family')?.trim() || '';
  const initialNParam = urlParams.get('n')?.trim() || '';
  const hasInitialFamily = Boolean(initialFamilyParam && familyBySlug.has(initialFamilyParam));

  populateFamilyOptions('', hasInitialFamily ? initialFamilyParam : undefined);
  if (hasInitialFamily && familySelect) {
    familySelect.value = initialFamilyParam;
  }
  if (initialNParam && nInput) {
    const parsedN = parseInt(initialNParam, 10);
    if (Number.isFinite(parsedN) && parsedN >= 1) {
      nInput.value = String(parsedN);
    }
  }
  familyFilterInput?.addEventListener('input', () => {
    populateFamilyOptions(familyFilterInput.value);
  });

  scaleSelect?.addEventListener('change', () => {
    if (unitRWrap) unitRWrap.classList.toggle('hidden', scaleSelect.value !== 'unit_container');
    applySelectedFormToActiveItem();
  });

  for (const el of [familySelect, nInput, angleSelect, unitRInput, metricSInput]) {
    el?.addEventListener('change', () => applySelectedFormToActiveItem());
  }

  sourceNoteInput?.addEventListener('input', () => {
    const active = stagedItems.find((x) => x.id === selectedId);
    if (active) active.sourceNote = sourceNoteInput.value.trim();
  });
  sourceUrlInput?.addEventListener('input', () => {
    const active = stagedItems.find((x) => x.id === selectedId);
    if (active) active.sourceUrl = sourceUrlInput.value.trim();
  });

  autoEstimateBtn?.addEventListener('click', () => {
    const active = stagedItems.find((x) => x.id === selectedId);
    if (!active || active.parseError || active.values.length === 0) return;
    const est = estimateMinimalEnclosingScale(active.values, active.innerToken, active.containerToken);
    active.metricS = est.metricS;
    active.containerS = est.S;
    if (metricSInput) metricSInput.value = est.metricS.toFixed(10);
    appendStatus(`Estimated tightest enclosing bound for ${active.problemId}: s=${est.metricS.toFixed(8)}`);
    renderQueue();
  });

  loadExampleBtn?.addEventListener('click', () => {
    if (!rawInput) return;
    clearInlineAlert();
    const example = {
      problem_id: '3_3_in_CIRCLE',
      N: 3,
      inner_token: '3',
      container_token: 'CIRCLE',
      final_metric: 2.5,
      values: [-2.0, -1.0, 0.0, 0.0, 1.5, 0.0, 2.0, -1.0, 0.0],
      source_note: 'Sample packing',
    };
    rawInput.value = JSON.stringify(example, null, 2);
    if (metricSInput) metricSInput.value = '2.5';
    const item = buildItemFromSource(rawInput.value, 'sample_3_3_in_CIRCLE.json', false);
    stagedItems.unshift(item);
    selectedId = item.id;
    syncFormFromItem(item);
    renderQueue();
  });

  stageBtn?.addEventListener('click', () => {
    const text = rawInput?.value || '';
    const angleUnit = (angleSelect?.value === 'deg' ? 'deg' : 'rad') as AngleUnit;
    const scaleMode = (scaleSelect?.value === 'unit_container' ? 'unit_container' : 'native') as ScaleMode;
    const unitInnerScale = unitRInput?.value ? Number(unitRInput.value) : null;
    const selectedFam = getSelectedFamily();
    const parsed = parsePackingSubmission(text, {
      angleUnit,
      scaleMode,
      unitInnerScale,
      innerToken: selectedFam.inner,
      containerToken: selectedFam.container,
    });
    const hasProblemHint = Boolean(
      parsed.problemHint || (parsed.innerTokenHint && parsed.containerTokenHint)
    );
    const item = buildItemFromSource(text, 'pasted_input', !hasProblemHint);
    stagedItems.unshift(item);
    selectedId = item.id;
    if (hasProblemHint) {
      syncFormFromItem(item);
    }
    if (item.parseError) {
      showInlineAlert(`Parse failed: ${item.parseError}`);
      appendStatus(`Parse failed for pasted input: ${item.parseError}`);
    } else {
      clearInlineAlert();
      appendStatus(`Staged ${item.problemId} (${item.n} shapes).`);
    }
    renderQueue();
  });

  async function handleFiles(files: FileList | null): Promise<void> {
    if (!files || files.length === 0) return;
    let firstError: string | null = null;
    let loadedCount = 0;
    for (const f of Array.from(files)) {
      if (f.size > 256 * 1024) {
        const msg = `Skipped ${f.name}: file exceeds 256 KB limit.`;
        appendStatus(msg);
        if (!firstError) firstError = msg;
        continue;
      }
      const text = await f.text();
      const item = buildItemFromSource(text, f.name, false);
      stagedItems.push(item);
      selectedId = item.id;
      loadedCount++;
      if (item.parseError && !firstError) {
        firstError = `${f.name}: ${item.parseError}`;
      }
    }
    if (firstError) {
      showInlineAlert(firstError);
    } else {
      clearInlineAlert();
    }
    if (loadedCount > 0) {
      appendStatus(`Loaded ${loadedCount} file(s) into staging queue.`);
    }
    const active = stagedItems.find((x) => x.id === selectedId);
    if (active) syncFormFromItem(active);
    renderQueue();
  }

  fileInput?.addEventListener('change', () => {
    void handleFiles(fileInput.files);
    fileInput.value = '';
  });

  dropzone?.addEventListener('click', () => fileInput?.click());
  dropzone?.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' || e.key === ' ') {
      e.preventDefault();
      fileInput?.click();
    }
  });
  dropzone?.addEventListener('dragover', (e) => {
    e.preventDefault();
    dropzone.classList.add('border-blueprint');
  });
  dropzone?.addEventListener('dragleave', () => {
    dropzone.classList.remove('border-blueprint');
  });
  dropzone?.addEventListener('drop', (e) => {
    e.preventDefault();
    dropzone.classList.remove('border-blueprint');
    void handleFiles(e.dataTransfer?.files || null);
  });

  submitSelectedBtn?.addEventListener('click', () => {
    const active = stagedItems.find((x) => x.id === selectedId);
    if (active) void submitSingleItem(active);
  });

  cancelBatchBtn?.addEventListener('click', () => {
    batchCancelled = true;
    cancelBatchBtn.disabled = true;
    if (batchProgressEl) {
      batchProgressEl.textContent = 'Cancelling batch after current step...';
    }
  });

  submitAllBtn?.addEventListener('click', () => {
    void (async () => {
      const pending = stagedItems.filter(
        (item) => !item.parseError && item.submitState !== 'accepted' && item.submitState !== 'backfill'
      );
      if (pending.length === 0) return;

      batchCancelled = false;
      isBatchSubmitting = true;
      submitAllBtn.disabled = true;
      if (clearQueueBtn) clearQueueBtn.disabled = true;
      if (cancelBatchBtn) {
        cancelBatchBtn.disabled = false;
        cancelBatchBtn.classList.remove('hidden');
      }
      if (batchProgressEl) {
        batchProgressEl.classList.remove('hidden');
      }

      try {
        for (let i = 0; i < pending.length; i++) {
          if (batchCancelled) break;
          const item = pending[i];
          if (batchProgressEl) {
            batchProgressEl.textContent = `Submitting ${i + 1} of ${pending.length} (${item.problemId})...`;
          }
          await submitSingleItem(item);
          if (batchCancelled) break;

          if (i < pending.length - 1) {
            if (batchProgressEl) {
              batchProgressEl.textContent = `Submitting ${i + 1} of ${pending.length} (pausing 6.5s for rate limit)...`;
            }
            // Gentle pace within 10/min worker solution rate limit
            for (let elapsed = 0; elapsed < 6500; elapsed += 250) {
              if (batchCancelled) break;
              await new Promise((r) => window.setTimeout(r, 250));
            }
          }
        }
        if (batchCancelled) {
          appendStatus('Batch submission cancelled.');
        }
      } finally {
        if (cancelBatchBtn) {
          cancelBatchBtn.classList.add('hidden');
          cancelBatchBtn.disabled = false;
        }
        if (batchProgressEl) {
          batchProgressEl.classList.add('hidden');
          batchProgressEl.textContent = '';
        }
        isBatchSubmitting = false;
        submitAllBtn.disabled = stagedItems.length === 0;
        if (clearQueueBtn) clearQueueBtn.disabled = stagedItems.length === 0;
      }
    })();
  });

  clearQueueBtn?.addEventListener('click', () => {
    stagedItems.length = 0;
    selectedId = null;
    clearInlineAlert();
    renderQueue();
  });

  resetAuthBtn?.addEventListener('click', () => {
    window.localStorage.removeItem('shape_packing_worker_id');
    window.localStorage.removeItem('shape_packing_worker_secrets');
    if (workerIdBadge) workerIdBadge.textContent = getOrCreateWorkerId();
    appendStatus('Cleared cached browser credentials. Next submit registers a fresh ID.');
  });

  dlSvgBtn?.addEventListener('click', () => {
    const svgSource = latestReceiptSvg || lastRenderedSvg;
    if (!svgSource || !latestReceiptItem) return;
    const clone = svgSource.cloneNode(true) as SVGSVGElement;
    clone.setAttribute('xmlns', SVG_NS);
    const vb = (clone.getAttribute('viewBox') || '0 0 100 100').trim().split(/[\s,]+/).map(Number);
    const bg = document.createElementNS(SVG_NS, 'rect');
    bg.setAttribute('x', String(vb[0] ?? -10));
    bg.setAttribute('y', String(vb[1] ?? -10));
    bg.setAttribute('width', String(vb[2] ?? 20));
    bg.setAttribute('height', String(vb[3] ?? 20));
    bg.setAttribute('fill', '#ffffff');
    clone.replaceChildren(bg, ...Array.from(clone.childNodes));
    const xml = '<?xml version="1.0" encoding="UTF-8"?>\n' + new XMLSerializer().serializeToString(clone);
    triggerDownload(new Blob([xml], { type: 'image/svg+xml;charset=utf-8' }), `${latestReceiptItem.problemId}.svg`);
  });

  dlJsonBtn?.addEventListener('click', () => {
    if (!latestReceiptItem) return;
    const payload = {
      problem_id: latestReceiptItem.problemId,
      N: latestReceiptItem.n,
      S: latestReceiptItem.containerS,
      final_metric: latestReceiptItem.metricS,
      inner_token: latestReceiptItem.innerToken,
      container_token: latestReceiptItem.containerToken,
      ...(latestReceiptItem.sourceNote ? { source_note: latestReceiptItem.sourceNote } : {}),
      ...(latestReceiptItem.sourceUrl ? { source_url: latestReceiptItem.sourceUrl } : {}),
      values: latestReceiptItem.values,
    };
    triggerDownload(
      new Blob([JSON.stringify(payload, null, 2)], { type: 'application/json;charset=utf-8' }),
      `${latestReceiptItem.problemId}.json`
    );
  });

  copyTableBtn?.addEventListener('click', () => {
    if (!latestReceiptItem || !navigator.clipboard) return;
    const table = formatCoordinatesTable(latestReceiptItem.values, latestReceiptItem.n);
    void navigator.clipboard.writeText(table).then(() => {
      appendStatus(`Copied ${latestReceiptItem?.n} coordinate rows to clipboard.`);
    });
  });

  renderQueue();
}
