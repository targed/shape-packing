export function initFamilySearch(): void {
  const searchInput = document.getElementById('family-search') as HTMLInputElement | null;
  const grid = document.getElementById('family-grid');
  const visibleCount = document.getElementById('visible-count');
  const noResults = document.getElementById('no-results');
  const clearBtn = document.getElementById('clear-family-search');
  const tierButtons = document.querySelectorAll<HTMLButtonElement>('[data-tier-filter]');

  const params = new URLSearchParams(window.location.search);
  const initialQuery = params.get('q') || '';
  const initialTier = params.get('tier') || 'all';
  let activeTier = ['all', 'benchmark', 'frontier'].includes(initialTier) ? initialTier : 'all';

  if (searchInput && initialQuery) {
    searchInput.value = initialQuery;
  }

  function syncUrl(): void {
    const next = new URLSearchParams(window.location.search);
    const q = (searchInput?.value || '').trim();
    if (q) next.set('q', q);
    else next.delete('q');
    if (activeTier !== 'all') next.set('tier', activeTier);
    else next.delete('tier');
    const qs = next.toString();
    const target = qs ? `${window.location.pathname}?${qs}` : window.location.pathname;
    window.history.replaceState(null, '', target);
  }

  function updateTierPills(): void {
    tierButtons.forEach((btn) => {
      const tier = btn.getAttribute('data-tier-filter') || 'all';
      const isSelected = tier === activeTier;
      btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
      btn.className = isSelected
        ? 'family-tier-pill px-2.5 py-1.5 rounded-md bg-blueprint text-white border border-blueprint font-semibold cursor-pointer transition-colors'
        : 'family-tier-pill px-2.5 py-1.5 rounded-md bg-surface-elevated text-ink-secondary hover:text-ink border border-hairline cursor-pointer transition-colors';
    });
  }

  function filterFamilies(): void {
    const rawQuery = (searchInput?.value || '').toLowerCase().trim();
    const tokens = rawQuery ? rawQuery.split(/\s+/).filter(Boolean) : [];
    const cards = grid?.querySelectorAll<HTMLElement>('a') || [];
    let visible = 0;

    cards.forEach((card) => {
      const text = (card.getAttribute('data-family-name') || '').toLowerCase();
      const tier = card.getAttribute('data-family-tier') || 'benchmark';
      const matchesQuery = tokens.length === 0 || tokens.every((tok) => text.includes(tok));
      const matchesTier = activeTier === 'all' || tier === activeTier;
      if (matchesQuery && matchesTier) {
        card.style.display = '';
        visible++;
      } else {
        card.style.display = 'none';
      }
    });

    if (visibleCount) {
      visibleCount.textContent = String(visible);
    }
    if (noResults) {
      if (visible === 0) {
        noResults.classList.remove('hidden');
      } else {
        noResults.classList.add('hidden');
      }
    }
    syncUrl();
  }

  tierButtons.forEach((btn) => {
    btn.addEventListener('click', () => {
      activeTier = btn.getAttribute('data-tier-filter') || 'all';
      updateTierPills();
      filterFamilies();
    });
  });

  clearBtn?.addEventListener('click', () => {
    if (searchInput) {
      searchInput.value = '';
      searchInput.focus();
    }
    activeTier = 'all';
    updateTierPills();
    filterFamilies();
  });

  searchInput?.addEventListener('input', filterFamilies);

  updateTierPills();
  filterFamilies();
}
