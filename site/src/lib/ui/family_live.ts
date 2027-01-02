// site/src/lib/ui/family_live.ts
import { getDefaultCoordinatorUrl } from '../api';
import { parseShapeToken } from '../visualization/render_packing';

interface LiveProblemRow {
  id: string;
  canonical_id?: string;
  inner_token?: string;
  container_token?: string;
  has_coords?: boolean;
  n: number;
  best_s: number | null;
  reference_s: number | null;
  status: string;
  total_attempts: number;
  closeness_pct?: number | null;
}

const CIRCLE_IN_8_INVERSION_PRODUCT = 2 * Math.sin(Math.PI / 8);

function isUnbackedCircleIn8Inversion(p: LiveProblemRow, normInner: string, normContainer: string): boolean {
  if (p.has_coords === true) return false;
  if (normInner !== 'CIRCLE' || normContainer !== '8') return false;
  if (typeof p.best_s !== 'number' || typeof p.reference_s !== 'number') return false;
  return Math.abs(p.best_s * p.reference_s - CIRCLE_IN_8_INVERSION_PRODUCT) < 1e-3;
}

interface StatusBadgeInfo {
  label: string;
  classes: string;
  deltaText?: string;
  deltaClasses?: string;
}

function mapStatusToken(status: string, totalAttempts: number): StatusBadgeInfo {
  const normalized = String(status || '').trim().toLowerCase();
  if (normalized === 'proved_optimal') {
    return { label: 'Proved Optimal', classes: 'bg-verify/10 text-verify border-verify/30' };
  }
  if (normalized === 'best_known') {
    return { label: 'Best Known', classes: 'bg-blueprint/10 text-blueprint border-blueprint/30' };
  }
  if (normalized === 'trivial') {
    return { label: 'Trivial', classes: 'bg-surface-elevated text-ink-muted border-hairline' };
  }
  if (normalized === 'frontier') {
    return { label: 'Frontier', classes: 'bg-frontier/10 text-frontier border-frontier/25' };
  }
  if (normalized === 'matches_best_known') {
    return { label: 'Matches Previous Best', classes: 'bg-verify/10 text-verify border-verify/30' };
  }
  if (normalized === 'new_best') {
    return { label: 'NEW BEST', classes: 'bg-cadmium/10 text-cadmium border-cadmium/40' };
  }
  if (normalized === 'unattempted') {
    return totalAttempts > 0
      ? { label: 'Attempted', classes: 'bg-blueprint/10 text-blueprint border-blueprint/30' }
      : { label: 'Unattempted', classes: 'bg-canvas text-ink-muted border-hairline' };
  }
  return {
    label: totalAttempts > 0 ? 'Attempted' : 'Unattempted',
    classes: 'bg-blueprint/10 text-blueprint border-blueprint/30',
  };
}

function resolveLiveStatusBadge(p: LiveProblemRow, fallbackInner?: string, fallbackContainer?: string): StatusBadgeInfo {
  const attempts = p.total_attempts ?? 0;
  const normInner = String(parseShapeToken(p.inner_token ?? fallbackInner)).toUpperCase();
  const normContainer = String(parseShapeToken(p.container_token ?? fallbackContainer)).toUpperCase();
  if (isUnbackedCircleIn8Inversion(p, normInner, normContainer)) {
    return {
      label: 'Needs Re-verify',
      classes: 'bg-surface-elevated text-ink-muted border-hairline',
    };
  }
  if (typeof p.best_s === 'number' && typeof p.reference_s === 'number') {
    const diff = p.best_s - p.reference_s;
    const baseDelta = diff <= 0 ? diff.toFixed(5) : `+${diff.toFixed(5)}`;
    const pct =
      typeof p.closeness_pct === 'number' && Number.isFinite(p.closeness_pct)
        ? ` (${p.closeness_pct.toFixed(1)}%)`
        : '';
    const deltaText = `${baseDelta}${pct}`;
    if (p.best_s < p.reference_s - 1e-5) {
      return {
        label: 'NEW BEST',
        classes: 'bg-cadmium/10 text-cadmium border-cadmium/40',
        deltaText,
        deltaClasses: 'text-cadmium',
      };
    }
    if (Math.abs(p.best_s - p.reference_s) < 1e-4) {
      return {
        label: 'Matches Previous Best',
        classes: 'bg-verify/10 text-verify border-verify/30',
        deltaText,
        deltaClasses: 'text-ink-muted',
      };
    }
    return {
      label: 'Attempted',
      classes: 'bg-blueprint/10 text-blueprint border-blueprint/30',
      deltaText,
      deltaClasses: 'text-blueprint',
    };
  }
  return mapStatusToken(p.status, attempts);
}

function parseNumericMetric(text: string | null | undefined): number | null {
  if (!text) return null;
  const match = String(text).replace(/,/g, '').match(/-?\d+(?:\.\d+)?/);
  if (!match) return null;
  const val = Number(match[0]);
  return Number.isFinite(val) ? val : null;
}

function initFamilyTableSort(root: HTMLElement): void {
  const table = root.querySelector('table');
  const tbody = table?.querySelector('tbody');
  if (!table || !tbody) return;

  const buttons = table.querySelectorAll<HTMLButtonElement>('.sort-col-btn');
  if (buttons.length === 0) return;

  let currentKey = '';
  let currentDir: 'asc' | 'desc' = 'asc';

  const colIndexForKey = (key: string): number => {
    if (key === 'N') return 1;
    if (key === 'known') return 3;
    if (key === 'best') return 4;
    if (key === 'diff') return 5;
    if (key === 'density') return 6;
    return 1;
  };

  const getRowSortValue = (tr: HTMLTableRowElement, key: string): number | null => {
    const idx = colIndexForKey(key);
    const cell = tr.cells[idx];
    if (!cell) return null;
    if (key === 'N') return parseNumericMetric(cell.textContent);
    if (key === 'known') return parseNumericMetric(cell.textContent);
    if (key === 'best') return parseNumericMetric(cell.textContent);
    if (key === 'diff') return parseNumericMetric(cell.textContent);
    if (key === 'density') return parseNumericMetric(cell.textContent);
    return null;
  };

  buttons.forEach((btn) => {
    if (btn.dataset.sortBound === '1') return;
    btn.dataset.sortBound = '1';
    btn.addEventListener('click', () => {
      const key = btn.getAttribute('data-sort-key') || 'N';
      if (currentKey === key) {
        currentDir = currentDir === 'asc' ? 'desc' : 'asc';
      } else {
        currentKey = key;
        currentDir = 'asc';
      }

      table.querySelectorAll('th[aria-sort]').forEach((th) => th.setAttribute('aria-sort', 'none'));
      table.querySelectorAll('.sort-indicator').forEach((ind) => {
        ind.textContent = '';
      });
      const th = btn.closest('th');
      if (th) th.setAttribute('aria-sort', currentDir === 'asc' ? 'ascending' : 'descending');
      const indicator = btn.querySelector('.sort-indicator');
      if (indicator) indicator.textContent = currentDir === 'asc' ? '\u25B2' : '\u25BC';

      const rows = Array.from(tbody.querySelectorAll<HTMLTableRowElement>('tr'));
      rows.sort((a, b) => {
        const va = getRowSortValue(a, key);
        const vb = getRowSortValue(b, key);
        if (va === null && vb === null) return 0;
        if (va === null) return 1;
        if (vb === null) return -1;
        return currentDir === 'asc' ? va - vb : vb - va;
      });
      rows.forEach((r) => tbody.appendChild(r));
    });
  });
}

export async function initFamilyLiveIndex(): Promise<void> {
  const root = document.getElementById('family-live-root');
  if (!root) return;

  initFamilyTableSort(root);

  const inner = root.getAttribute('data-inner') || '';
  const container = root.getAttribute('data-container') || '';
  const statusEl = document.getElementById('family-live-status');
  if (!inner || !container) return;

  const normInnerQuery = String(parseShapeToken(inner)).toUpperCase();
  const normContainerQuery = String(parseShapeToken(container)).toUpperCase();
  const baseUrl = getDefaultCoordinatorUrl();
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 12000);
  try {
    const res = await fetch(
      `${baseUrl}/api/v1/problems?inner=${encodeURIComponent(normInnerQuery)}&container=${encodeURIComponent(normContainerQuery)}&limit=1000`,
      { signal: controller.signal }
    );
    if (!res.ok) {
      if (statusEl) statusEl.textContent = `Coordinator returned HTTP ${res.status}`;
      return;
    }
    const payload = await res.json();
    const rows: LiveProblemRow[] = Array.isArray(payload?.items)
      ? payload.items
      : Array.isArray(payload?.problems)
        ? payload.problems
        : [];

    let updatedCount = 0;
    for (const p of rows) {
      const pInner = String(parseShapeToken(p.inner_token ?? normInnerQuery)).toUpperCase();
      const pContainer = String(parseShapeToken(p.container_token ?? normContainerQuery)).toUpperCase();
      const candidateIds = [
        p.canonical_id,
        p.id,
        `${p.n}_${pInner}_in_${pContainer}`,
      ].filter((cid): cid is string => typeof cid === 'string' && cid.length > 0);
      let tr: HTMLTableRowElement | null = null;
      for (const cid of candidateIds) {
        tr = root.querySelector<HTMLTableRowElement>(`tr[data-problem-id="${CSS.escape(cid)}"]`);
        if (tr) break;
      }
      if (!tr) continue;

      const attempts = p.total_attempts ?? 0;
      const hasBest = typeof p.best_s === 'number';
      const badgeInfo = resolveLiveStatusBadge(p, normInnerQuery, normContainerQuery);

      if (hasBest) {
        const bestCell = tr.querySelector<HTMLElement>('[data-live-cell="best_s"]');
        if (bestCell) {
          const wrap = document.createElement('div');
          wrap.className = 'flex flex-col items-end';
          const mainSpan = document.createElement('span');
          mainSpan.className =
            badgeInfo.label === 'NEW BEST'
              ? 'text-cadmium font-bold'
              : badgeInfo.label === 'Matches Previous Best'
                ? 'text-verify font-semibold'
                : 'text-blueprint font-semibold';
          mainSpan.textContent = `s = ${(p.best_s as number).toFixed(5)}`;
          const liveNote = document.createElement('span');
          liveNote.className = 'text-[10px] text-ink-muted font-normal';
          liveNote.textContent = `Live (${attempts.toLocaleString()} att)`;
          wrap.append(mainSpan, liveNote);
          bestCell.replaceChildren(wrap);
          updatedCount += 1;
        }
      }

      if (attempts > 0 || hasBest) {
        const statusCell = tr.querySelector<HTMLElement>('[data-live-cell="status"]');
        if (statusCell) {
          const wrap = document.createElement('div');
          wrap.className = 'flex flex-col items-center gap-0.5';

          const badge = document.createElement('span');
          badge.className = `inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold border ${badgeInfo.classes}`;
          badge.textContent = badgeInfo.label;
          wrap.appendChild(badge);

          if (badgeInfo.deltaText) {
            const deltaSpan = document.createElement('span');
            deltaSpan.className = `text-[10px] font-mono tabular-nums ${badgeInfo.deltaClasses || 'text-ink-muted'}`;
            deltaSpan.textContent = badgeInfo.deltaText;
            wrap.appendChild(deltaSpan);
          } else if (!hasBest && attempts > 0) {
            const attSpan = document.createElement('span');
            attSpan.className = 'text-[10px] font-mono text-ink-muted';
            attSpan.textContent = `Live (${attempts.toLocaleString()} att)`;
            wrap.appendChild(attSpan);
          }

          const preservedLeanBadges = Array.from(statusCell.querySelectorAll('a[href*="#lean-proofs"]'));
          for (const el of preservedLeanBadges) {
            wrap.appendChild(el);
          }

          statusCell.replaceChildren(wrap);
        }
      }
    }

    if (statusEl) {
      statusEl.textContent =
        rows.length > 0
          ? `Live coordinator synced (${rows.length} instances, ${updatedCount} with live best)`
          : 'Live coordinator synced (no live rows)';
    }
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    if (statusEl) statusEl.textContent = `Live lookup offline (${msg})`;
  } finally {
    window.clearTimeout(timer);
  }
}

initFamilyLiveIndex();
