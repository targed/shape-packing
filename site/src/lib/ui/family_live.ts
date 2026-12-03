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
  const base = root.getAttribute('data-base') || '';
  const tbody = document.getElementById('family-live-tbody');
  const statusEl = document.getElementById('family-live-status');
  if (!inner || !container || !tbody) return;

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
    rows.sort((a, b) => a.n - b.n);

    if (statusEl) {
      statusEl.textContent = `${rows.length} live coordinator instances (N=1..${rows.length ? rows[rows.length - 1].n : 0})`;
    }

    if (rows.length === 0) return;

    tbody.replaceChildren();
    for (const p of rows) {
      const tr = document.createElement('tr');
      tr.className = 'hover:bg-surface-elevated/50 transition-colors';

      const nTd = document.createElement('td');
      nTd.className = 'px-4 py-2 font-mono font-bold text-slate-200';
      const link = document.createElement('a');
      link.href = `${base}/problem?id=${encodeURIComponent(p.id)}`;
      link.className = 'hover:text-blueprint-light underline underline-offset-2';
      link.textContent = `N=${p.n} (${p.id})`;
      nTd.appendChild(link);

      const statusTd = document.createElement('td');
      statusTd.className = 'px-3 py-2 text-center font-mono text-[11px] text-slate-300';
      statusTd.textContent = p.status || 'unattempted';

      const refTd = document.createElement('td');
      refTd.className = 'px-4 py-2 text-right font-mono text-slate-400';
      refTd.textContent = typeof p.reference_s === 'number' ? p.reference_s.toFixed(6) : '-';

      const bestTd = document.createElement('td');
      bestTd.className = 'px-4 py-2 text-right font-mono font-semibold text-cadmium-light';
      bestTd.textContent = typeof p.best_s === 'number' ? p.best_s.toFixed(6) : '-';

      const attTd = document.createElement('td');
      attTd.className = 'px-4 py-2 text-right font-mono text-slate-400';
      attTd.textContent = (p.total_attempts ?? 0).toLocaleString();

      const viewTd = document.createElement('td');
      viewTd.className = 'px-4 py-2 text-center font-mono';
      const viewLink = document.createElement('a');
      viewLink.href = `${base}/problem?id=${encodeURIComponent(p.id)}`;
      viewLink.className = 'text-blueprint-light hover:underline text-[11px]';
      viewLink.textContent = 'Inspect';
      viewTd.appendChild(viewLink);

      tr.append(nTd, statusTd, refTd, bestTd, attTd, viewTd);
      tbody.appendChild(tr);
    }
  } catch (err: unknown) {
    const msg = err instanceof Error ? err.message : String(err);
    if (statusEl) statusEl.textContent = `Live lookup offline (${msg})`;
  }
}

initFamilyLiveIndex();
