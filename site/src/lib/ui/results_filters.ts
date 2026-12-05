import { generateShapeBadgeSvg } from '../visualization/shape_badge';
import { parseShapeToken } from '../visualization/render_packing';

interface CompactProblem {
  id: string;
  problem_family: string;
  N: number;
  inner_token: string;
  container_token: string;
  known_value: number | null;
  our_best_metric: number | null;
  our_best_s: number | null;
  diff: number | null;
  closeness_pct: number | null;
  status: string;
  attempted: boolean;
  comparison_status: string;
  tier: string;
  priority_rank: number | null;
  has_solution: boolean;
  source_url: string | null;
  source_note: string | null;
}

type SortKey = 'N' | 'known' | 'best' | 'diff';
type SortDir = 'ascending' | 'descending' | 'none';

const SVG_NS = 'http://www.w3.org/2000/svg';

function createChevronSvg(): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, 'svg');
  svg.setAttribute('class', 'w-3.5 h-3.5 opacity-0 group-hover:opacity-100 transition-opacity text-blueprint-light');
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
  svg.setAttribute('class', 'w-3 h-3 text-blueprint-light');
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

function isSafeHttpUrl(url: string | null): boolean {
  if (!url) return false;
  return url.startsWith('https://') || url.startsWith('http://');
}

function buildCompactRow(p: CompactProblem, base: string): HTMLTableRowElement {
  const isCadmium = p.comparison_status === 'NEW_BEST';
  const problemId = p.id || `${p.N}_${String(parseShapeToken(p.inner_token)).toUpperCase()}_in_${String(parseShapeToken(p.container_token)).toUpperCase()}`;

  const tr = document.createElement('tr');
  tr.className = `hover:bg-surface-hover/50 transition-colors group${isCadmium ? ' bg-cadmium/5' : ''}`;
  tr.setAttribute('data-problem-id', problemId);
  tr.setAttribute('data-family', p.problem_family);
  tr.setAttribute('data-status', p.status);
  tr.setAttribute('data-tier', p.tier || 'benchmark');
  tr.setAttribute('data-attempted', p.attempted ? 'yes' : 'no');
  tr.setAttribute('data-comparison', p.comparison_status);
  tr.setAttribute('data-priority', p.priority_rank && p.priority_rank <= 25 ? 'yes' : 'no');

  // Col 1: Family with Mini SVG Shape Badge
  const tdFam = document.createElement('td');
  tdFam.className = 'px-4 py-3 font-sans font-medium text-slate-200';
  const famWrap = document.createElement('div');
  famWrap.className = 'flex items-center gap-2.5';
  const badgeWrap = document.createElement('div');
  badgeWrap.className = 'w-5 h-5 shrink-0 flex items-center justify-center';
  badgeWrap.innerHTML = generateShapeBadgeSvg(p.inner_token, p.container_token, isCadmium);
  const famLink = document.createElement('a');
  famLink.href = `${base}/family/${encodeURIComponent(p.problem_family)}`;
  famLink.className = 'hover:text-blueprint-light transition-colors flex items-center gap-1 font-medium text-slate-200';
  const famSpan = document.createElement('span');
  famSpan.textContent = p.problem_family;
  famLink.append(famSpan, createChevronSvg());
  famWrap.append(badgeWrap, famLink);
  tdFam.appendChild(famWrap);

  // Col 2: N
  const tdN = document.createElement('td');
  tdN.className = 'px-3 py-3 text-center font-mono font-semibold text-slate-200 tabular-nums';
  const nLink = document.createElement('a');
  nLink.href = `${base}/problem?id=${encodeURIComponent(problemId)}`;
  nLink.className = 'hover:text-blueprint-light underline underline-offset-2';
  nLink.title = 'Inspect problem geometry and live status';
  nLink.textContent = String(p.N);
  tdN.appendChild(nLink);

  // Col 3: Benchmark Status
  const tdStatus = document.createElement('td');
  tdStatus.className = 'px-4 py-3 text-center font-sans';
  const statusBadge = document.createElement('span');
  if (p.status === 'proved_optimal') {
    statusBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-verify/10 text-verify-light border border-verify/30';
    statusBadge.textContent = 'Proved Optimal';
  } else if (p.status === 'best_known') {
    statusBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-blueprint/10 text-blueprint-light border border-blueprint/30';
    statusBadge.textContent = 'Best Known';
  } else if (p.status === 'trivial') {
    statusBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-surface-elevated text-slate-400 border border-hairline';
    statusBadge.textContent = 'Trivial';
  } else if (p.status === 'frontier') {
    statusBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-violet-500/10 text-violet-300 border border-violet-500/30';
    statusBadge.textContent = 'Frontier';
  } else {
    statusBadge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-cadmium/10 text-cadmium-light border border-cadmium/30';
    statusBadge.textContent = p.status;
  }
  tdStatus.appendChild(statusBadge);

  // Col 4: Previous Best
  const tdKnown = document.createElement('td');
  tdKnown.className = 'px-4 py-3 text-right font-mono text-slate-300 tabular-nums';
  if (p.known_value !== null && p.known_value !== undefined) {
    const knownSpan = document.createElement('span');
    knownSpan.textContent = p.known_value.toFixed(5);
    tdKnown.appendChild(knownSpan);
  } else {
    const dashSpan = document.createElement('span');
    dashSpan.className = 'text-slate-400 font-mono';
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
        ? 'text-cadmium-light font-bold'
        : p.comparison_status === 'matches_best_known'
          ? 'text-verify-light font-semibold'
          : 'text-blueprint-light';
    metricSpan.textContent = `s = ${p.our_best_metric.toFixed(5)}`;
    wrap.appendChild(metricSpan);
    if (p.our_best_s) {
      const sSpan = document.createElement('span');
      sSpan.className = 'text-[10px] text-slate-400 font-normal';
      sSpan.textContent = `S = ${p.our_best_s.toFixed(4)}`;
      wrap.appendChild(sSpan);
    }
    tdBest.appendChild(wrap);
  } else {
    const dashSpan = document.createElement('span');
    dashSpan.className = 'text-slate-400 font-mono';
    dashSpan.textContent = '-';
    tdBest.appendChild(dashSpan);
  }

  // Col 6: Solver Result & Gap
  const tdComp = document.createElement('td');
  tdComp.className = 'px-4 py-3 text-center font-sans';
  tdComp.setAttribute('data-live-cell', 'status');
  if (p.comparison_status === 'NEW_BEST') {
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-center gap-0.5';
    const badge = document.createElement('span');
    badge.className = 'inline-flex items-center gap-1 px-2 py-0.5 rounded-md text-[10px] font-bold bg-cadmium/20 text-cadmium-light border border-cadmium/40';
    badge.textContent = 'NEW BEST';
    const diffSpan = document.createElement('span');
    diffSpan.className = 'text-[10px] font-mono text-cadmium-light tabular-nums';
    diffSpan.textContent = p.diff !== null ? p.diff.toFixed(5) : '';
    wrap.append(badge, diffSpan);
    tdComp.appendChild(wrap);
  } else if (p.comparison_status === 'matches_best_known') {
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-center gap-0.5';
    const badge = document.createElement('span');
    badge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-verify/10 text-verify-light border border-verify/30';
    badge.textContent = 'Matches Previous Best';
    const sub = document.createElement('span');
    sub.className = 'text-[10px] font-mono text-slate-400 tabular-nums';
    sub.textContent = '100.0% match';
    wrap.append(badge, sub);
    tdComp.appendChild(wrap);
  } else if (p.comparison_status === 'worse_than_best_known') {
    const wrap = document.createElement('div');
    wrap.className = 'flex flex-col items-center gap-0.5';
    const badge = document.createElement('span');
    badge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium bg-surface-elevated text-slate-300 border border-hairline';
    badge.textContent = 'Attempted';
    const sub = document.createElement('span');
    sub.className = 'text-[10px] font-mono text-blueprint-light tabular-nums';
    const diffPart = p.diff !== null ? `+${p.diff.toFixed(5)}` : '';
    const pctPart = p.closeness_pct ? `${p.closeness_pct.toFixed(1)}%` : '';
    sub.textContent = `${diffPart} (${pctPart})`;
    wrap.append(badge, sub);
    tdComp.appendChild(wrap);
  } else if (p.comparison_status === 'unattempted') {
    const badge = document.createElement('span');
    badge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-medium bg-canvas text-slate-400 border border-hairline';
    badge.textContent = 'Unattempted';
    tdComp.appendChild(badge);
  } else if (p.comparison_status === 'no_best_known' && p.attempted) {
    const badge = document.createElement('span');
    badge.className = 'inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-semibold bg-blueprint/10 text-blueprint-light border border-blueprint/30';
    badge.textContent = 'Solved';
    tdComp.appendChild(badge);
  }

  // Col 7: Visual Plate / Source Link
  const tdActions = document.createElement('td');
  tdActions.className = 'px-4 py-3 text-right font-sans';
  const actionWrap = document.createElement('div');
  actionWrap.className = 'flex items-center justify-end gap-2';

  if (p.has_solution) {
    const plateBtn = document.createElement('button');
    plateBtn.type = 'button';
    plateBtn.className =
      'solution-popover-trigger compact-btn min-h-[28px] inline-flex items-center gap-1 px-2.5 py-1 rounded-md text-[10px] font-mono font-medium text-blueprint-light bg-blueprint/10 border border-blueprint/30 hover:bg-blueprint/20 hover:border-blueprint/50 transition-colors cursor-pointer [&>*]:pointer-events-none';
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
    'compact-btn min-h-[28px] inline-flex items-center px-2.5 py-1 rounded-md text-[10px] font-mono font-medium text-slate-300 bg-surface-elevated border border-hairline hover:bg-surface-hover hover:text-white transition-colors';
  inspectLink.title = `Inspect ${p.problem_family} N=${p.N}`;
  inspectLink.textContent = 'Inspect';
  actionWrap.appendChild(inspectLink);

  if (isSafeHttpUrl(p.source_url)) {
    const refLink = document.createElement('a');
    refLink.href = p.source_url as string;
    refLink.target = '_blank';
    refLink.rel = 'noopener noreferrer';
    refLink.title = p.source_note || 'Reference Page';
    refLink.className = 'compact-btn inline-flex items-center min-h-[28px] px-2.5 py-1 text-xs text-slate-400 hover:text-white transition-colors underline underline-offset-2 font-sans';
    refLink.textContent = 'Ref \u2192';
    actionWrap.appendChild(refLink);
  } else {
    const dash = document.createElement('span');
    dash.className = 'text-slate-400 font-mono';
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

export function initResultsFilters(): void {
  const familyFilter = document.getElementById('family-filter') as HTMLSelectElement | null;
  const attemptedFilter = document.getElementById('attempted-filter') as HTMLSelectElement | null;
  const statusFilter = document.getElementById('status-filter') as HTMLSelectElement | null;
  const searchInput = document.getElementById('search-input') as HTMLInputElement | null;
  const resetButton = document.getElementById('reset-filters') as HTMLButtonElement | null;
  const emptyResetButton = document.getElementById('empty-reset-filters') as HTMLButtonElement | null;
  const emptyStateRow = document.getElementById('results-empty-state') as HTMLTableRowElement | null;
  const visibleCountDisplay = document.getElementById('visible-count');
  const container = document.getElementById('results-table-container');
  const tabs = document.querySelectorAll<HTMLElement>('.quick-filter-tab');
  const pageSizeSelect = document.getElementById('page-size-select') as HTMLSelectElement | null;
  const prevBtn = document.getElementById('pagination-prev') as HTMLButtonElement | null;
  const nextBtn = document.getElementById('pagination-next') as HTMLButtonElement | null;
  const pageInfo = document.getElementById('pagination-page-info');
  const rangeInfo = document.getElementById('pagination-range');
  const compactIndexScript = document.getElementById('results-compact-index');
  const tableEl = container?.querySelector('table');
  const tbodyEl = container?.querySelector('tbody');
  const basePath = tableEl?.getAttribute('data-base') || '';
  const sortButtons = Array.from(document.querySelectorAll<HTMLButtonElement>('.sort-col-btn'));

  let compactData: CompactProblem[] | null = null;
  if (compactIndexScript?.textContent) {
    try {
      compactData = JSON.parse(compactIndexScript.textContent) as CompactProblem[];
    } catch {
      compactData = null;
    }
  }

  let activeTab = 'all';
  let currentPage = 1;
  let sortKey: SortKey | null = null;
  let sortDir: SortDir = 'none';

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
      else if (att === 'NEW_BEST') matchesAtt = rowComp === 'NEW_BEST';
      else if (att === 'matches_best_known') matchesAtt = rowComp === 'matches_best_known';
      else if (att === 'worse_than_best_known') matchesAtt = rowComp === 'worse_than_best_known';

      const matchesStat = !stat || rowStat === stat;
      if (!matchesTab || !matchesFam || !matchesAtt || !matchesStat) return false;

      if (!query) return true;
      const searchStr = `${p.problem_family} N=${p.N} ${p.status} ${p.tier || 'benchmark'} ${p.comparison_status} ${p.known_value ?? ''} ${p.our_best_metric ?? ''}`.toLowerCase();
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
      else if (att === 'NEW_BEST') matchesAtt = rowComp === 'NEW_BEST';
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
    if (currentPage > totalPages) currentPage = totalPages;
    if (currentPage < 1) currentPage = 1;

    const startIdx = (currentPage - 1) * pageSize;
    const endIdx = startIdx + pageSize;

    matchedRows.forEach((tr, idx) => {
      tr.style.display = idx >= startIdx && idx < endIdx ? '' : 'none';
    });

    updatePaginationUi(totalMatched, pageSize, startIdx, endIdx);
  }

  function applyFilters(resetPage: boolean = true): void {
    if (compactData) {
      applyCompactFilters(resetPage);
    } else {
      applyDomFilters(resetPage);
    }
  }

  function setActiveTab(tabKey: string): void {
    activeTab = tabKey;
    tabs.forEach((tab) => {
      const isSelected = tab.getAttribute('data-tab') === tabKey;
      tab.setAttribute('aria-selected', isSelected ? 'true' : 'false');
      tab.className = 'quick-filter-tab px-3.5 py-2 rounded-lg text-xs font-semibold border transition-colors flex items-center gap-2 cursor-pointer font-sans';

      if (isSelected) {
        if (tabKey === 'NEW_BEST') {
          tab.classList.add('bg-cadmium/10', 'border-cadmium', 'text-cadmium-light');
        } else if (tabKey === 'proved_optimal') {
          tab.classList.add('bg-verify/10', 'border-verify', 'text-verify-light');
        } else if (tabKey === 'priority') {
          tab.classList.add('bg-blueprint/10', 'border-blueprint', 'text-blueprint-light');
        } else if (tabKey === 'frontier') {
          tab.classList.add('bg-violet-500/10', 'border-violet-500', 'text-violet-300');
        } else {
          tab.classList.add('bg-surface', 'border-slate-600', 'text-white');
        }
      } else {
        tab.classList.add('bg-surface/50', 'border-hairline', 'text-slate-400', 'hover:text-slate-200', 'hover:border-slate-600');
      }
    });

    applyFilters(true);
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
  searchInput?.addEventListener('input', () => applyFilters(true));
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
    if (familyFilter) familyFilter.value = '';
    if (attemptedFilter) attemptedFilter.value = '';
    if (statusFilter) statusFilter.value = '';
    if (searchInput) searchInput.value = '';
    sortKey = null;
    sortDir = 'none';
    updateSortHeaders();
    setActiveTab('all');
  }

  resetButton?.addEventListener('click', resetAllFilters);
  emptyResetButton?.addEventListener('click', resetAllFilters);

  const urlParams = new URLSearchParams(window.location.search);
  const initialTab = urlParams.get('tab');
  if (initialTab && ['all', 'NEW_BEST', 'proved_optimal', 'priority', 'frontier'].includes(initialTab)) {
    setActiveTab(initialTab);
  } else {
    applyFilters(true);
  }
}
