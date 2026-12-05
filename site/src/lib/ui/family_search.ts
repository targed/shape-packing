export function initFamilySearch(): void {
  const searchInput = document.getElementById('family-search') as HTMLInputElement | null;
  const grid = document.getElementById('family-grid');
  const visibleCount = document.getElementById('visible-count');
  const noResults = document.getElementById('no-results');
  const clearBtn = document.getElementById('clear-family-search');
  const tierButtons = document.querySelectorAll<HTMLButtonElement>('[data-tier-filter]');

  let activeTier = 'all';

  function updateTierPills(): void {
    tierButtons.forEach((btn) => {
      const tier = btn.getAttribute('data-tier-filter') || 'all';
      const isSelected = tier === activeTier;
      btn.setAttribute('aria-pressed', isSelected ? 'true' : 'false');
      btn.className = isSelected
        ? 'family-tier-pill px-2.5 py-1.5 rounded-md bg-blueprint-dark text-white border border-blueprint font-semibold cursor-pointer transition-colors'
        : 'family-tier-pill px-2.5 py-1.5 rounded-md bg-surface-elevated text-slate-300 hover:text-white border border-hairline cursor-pointer transition-colors';
    });
  }

  function filterFamilies(): void {
    const query = (searchInput?.value || '').toLowerCase().trim();
    const cards = grid?.querySelectorAll<HTMLElement>('a') || [];
    let visible = 0;

    cards.forEach((card) => {
      const text = card.getAttribute('data-family-name') || '';
      const tier = card.getAttribute('data-family-tier') || 'benchmark';
      const matchesQuery = !query || text.includes(query);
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
}
