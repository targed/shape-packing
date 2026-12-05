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
    const rows: LiveProblemRow[] = Array.isArray(payload.problems) ? payload.problems : [];

    let updatedCount = 0;
    for (const p of rows) {
      const tr = root.querySelector<HTMLTableRowElement>(`tr[data-problem-id="${CSS.escape(p.id)}"]`);
      if (!tr) continue;

      if (typeof p.best_s === 'number') {
        const bestCell = tr.querySelector<HTMLElement>('[data-live-cell="best_s"]');
        if (bestCell) {
          const wrap = document.createElement('div');
          wrap.className = 'flex flex-col items-end';
          const mainSpan = document.createElement('span');
          mainSpan.className = 'text-blueprint-light font-semibold';
          mainSpan.textContent = `s = ${p.best_s.toFixed(5)}`;
          const liveNote = document.createElement('span');
          liveNote.className = 'text-[10px] text-slate-400 font-normal';
          liveNote.textContent = `Live (${(p.total_attempts ?? 0).toLocaleString()} att)`;
          wrap.append(mainSpan, liveNote);
          bestCell.replaceChildren(wrap);
          updatedCount += 1;
        }
      }

      if (p.status) {
        const statusCell = tr.querySelector<HTMLElement>('[data-live-cell="status"]');
        if (statusCell && (p.total_attempts ?? 0) > 0) {
          const badge = document.createElement('span');
          badge.className =
            'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-blueprint/10 text-blueprint-light border border-blueprint/30';
          badge.textContent = p.status;
          statusCell.replaceChildren(badge);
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
