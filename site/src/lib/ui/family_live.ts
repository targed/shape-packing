// site/src/lib/ui/family_live.ts
import { getDefaultCoordinatorUrl } from '../api';

interface LiveProblemRow {
  id: string;
  n: number;
  best_s: number | null;
  reference_s: number | null;
  status: string;
  total_attempts: number;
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
    return { label: 'Proved Optimal', classes: 'bg-verify/10 text-verify-light border-verify/30' };
  }
  if (normalized === 'best_known') {
    return { label: 'Best Known', classes: 'bg-blueprint/10 text-blueprint-light border-blueprint/30' };
  }
  if (normalized === 'trivial') {
    return { label: 'Trivial', classes: 'bg-surface-elevated text-slate-400 border-hairline' };
  }
  if (normalized === 'frontier') {
    return { label: 'Frontier', classes: 'bg-violet-500/10 text-violet-300 border-violet-500/30' };
  }
  if (normalized === 'matches_best_known') {
    return { label: 'Matches Record', classes: 'bg-verify/10 text-verify-light border-verify/30' };
  }
  if (normalized === 'new_best') {
    return { label: 'NEW BEST', classes: 'bg-cadmium/10 text-cadmium-light border-cadmium/40' };
  }
  if (normalized === 'unattempted') {
    return totalAttempts > 0
      ? { label: 'Attempted', classes: 'bg-blueprint/10 text-blueprint-light border-blueprint/30' }
      : { label: 'Unattempted', classes: 'bg-canvas text-slate-400 border-hairline' };
  }
  return {
    label: totalAttempts > 0 ? 'Attempted' : 'Unattempted',
    classes: 'bg-blueprint/10 text-blueprint-light border-blueprint/30',
  };
}

function resolveLiveStatusBadge(p: LiveProblemRow): StatusBadgeInfo {
  const attempts = p.total_attempts ?? 0;
  if (typeof p.best_s === 'number' && typeof p.reference_s === 'number') {
    const diff = p.best_s - p.reference_s;
    const deltaText = diff <= 0 ? diff.toFixed(5) : `+${diff.toFixed(5)}`;
    if (p.best_s < p.reference_s - 1e-6) {
      return {
        label: 'NEW BEST',
        classes: 'bg-cadmium/10 text-cadmium-light border-cadmium/40',
        deltaText,
        deltaClasses: 'text-cadmium-light',
      };
    }
    if (Math.abs(p.best_s - p.reference_s) < 1e-4) {
      return {
        label: 'Matches Record',
        classes: 'bg-verify/10 text-verify-light border-verify/30',
        deltaText,
        deltaClasses: 'text-slate-400',
      };
    }
    return {
      label: 'Attempted',
      classes: 'bg-blueprint/10 text-blueprint-light border-blueprint/30',
      deltaText,
      deltaClasses: 'text-blueprint-light',
    };
  }
  return mapStatusToken(p.status, attempts);
}

export async function initFamilyLiveIndex(): Promise<void> {
  const root = document.getElementById('family-live-root');
  if (!root) return;

  const inner = root.getAttribute('data-inner') || '';
  const container = root.getAttribute('data-container') || '';
  const statusEl = document.getElementById('family-live-status');
  if (!inner || !container) return;

  const baseUrl = getDefaultCoordinatorUrl();
  try {
    const controller = new AbortController();
    const timer = window.setTimeout(() => controller.abort(), 12000);
    const res = await fetch(
      `${baseUrl}/api/v1/problems?inner=${encodeURIComponent(inner)}&container=${encodeURIComponent(container)}&limit=200`,
      { signal: controller.signal }
    );
    window.clearTimeout(timer);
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
      const tr = root.querySelector<HTMLTableRowElement>(`tr[data-problem-id="${CSS.escape(p.id)}"]`);
      if (!tr) continue;

      const attempts = p.total_attempts ?? 0;
      const hasBest = typeof p.best_s === 'number';
      const badgeInfo = resolveLiveStatusBadge(p);

      if (hasBest) {
        const bestCell = tr.querySelector<HTMLElement>('[data-live-cell="best_s"]');
        if (bestCell) {
          const wrap = document.createElement('div');
          wrap.className = 'flex flex-col items-end';
          const mainSpan = document.createElement('span');
          mainSpan.className =
            badgeInfo.label === 'NEW BEST'
              ? 'text-cadmium-light font-bold'
              : badgeInfo.label === 'Matches Record'
                ? 'text-verify-light font-semibold'
                : 'text-blueprint-light font-semibold';
          mainSpan.textContent = `s = ${(p.best_s as number).toFixed(5)}`;
          const liveNote = document.createElement('span');
          liveNote.className = 'text-[10px] text-slate-400 font-normal';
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
            deltaSpan.className = `text-[10px] font-mono tabular-nums ${badgeInfo.deltaClasses || 'text-slate-400'}`;
            deltaSpan.textContent = badgeInfo.deltaText;
            wrap.appendChild(deltaSpan);
          } else if (!hasBest && attempts > 0) {
            const attSpan = document.createElement('span');
            attSpan.className = 'text-[10px] font-mono text-slate-400';
            attSpan.textContent = `Live (${attempts.toLocaleString()} att)`;
            wrap.appendChild(attSpan);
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
  }
}

initFamilyLiveIndex();
