import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Results Explorer & Geometric Badges Table (Task 4)', () => {
  const resultsPagePath = path.join(siteDir, 'src', 'pages', 'results.astro');
  const resultsTablePath = path.join(siteDir, 'src', 'components', 'ResultsTable.astro');
  const shapeBadgePath = path.join(siteDir, 'src', 'lib', 'visualization', 'shape_badge.ts');

  it('results.astro contains instant quick-filter tabs for all, NEW_BEST, proved_optimal, and priority', () => {
    const content = fs.readFileSync(resultsPagePath, 'utf-8');
    const filtersContent = fs.readFileSync(path.join(siteDir, 'src', 'lib', 'ui', 'results_filters.ts'), 'utf-8');

    assert.ok(content.includes('data-tab="all"'), 'Includes All tab');
    assert.ok(content.includes('data-tab="NEW_BEST"'), 'Includes Records Broken tab');
    assert.ok(content.includes('data-tab="proved_optimal"'), 'Includes Proved Optimal tab');
    assert.ok(content.includes('data-tab="priority"'), 'Includes Priority Targets tab');
    assert.ok(content.includes('data-tab="frontier"'), 'Includes Frontier Tier tab');
    assert.ok(content.includes('quick-filter-tab'), 'Includes quick-filter-tab class');
    assert.ok(content.includes('initResultsFilters') && filtersContent.includes('setActiveTab'), 'Includes tab switcher logic in external module');
    assert.ok(content.includes('results-pagination') && filtersContent.includes('pageSizeSelect'), 'Includes pagination controls on /results');
  });

  it('ResultsTable.astro includes mini SVG geometric shape badges and imports shape_badge', () => {
    const content = fs.readFileSync(resultsTablePath, 'utf-8');

    assert.ok(content.includes('generateShapeBadgeSvg'), 'Imports or uses generateShapeBadgeSvg');
    assert.ok(content.includes('parseFamilySlug'), 'Imports or uses parseFamilySlug');
    assert.ok(content.includes('badgeSvg'), 'Generates badgeSvg for each row');
  });

  it('ResultsTable.astro includes accessible solution preview modal and trigger without data-solution bloat', () => {
    const content = fs.readFileSync(resultsTablePath, 'utf-8');

    assert.ok(content.includes('id="solution-preview-modal"'), 'Includes accessible modal container id');
    assert.ok(content.includes('role="dialog"'), 'Includes dialog role');
    assert.ok(content.includes('aria-modal="true"'), 'Includes aria-modal="true"');
    assert.ok(content.includes('id="modal-close-preview"'), 'Includes modal close button');
    assert.ok(content.includes('id="modal-inspect-link"'), 'Includes modal inspect link');
    assert.ok(content.includes('solution-popover-trigger'), 'Includes solution trigger class');
    assert.ok(content.includes('data-has-solution'), 'Includes data-has-solution attribute');
    assert.ok(!content.includes('data-solution='), 'Does not embed data-solution JSON attributes');
    assert.ok(content.includes('data-priority'), 'Includes data-priority attribute');
    assert.ok(content.includes('(0, 0)'), 'Displays coordinate origin');
    assert.ok(content.includes('popover-dimensions'), 'Includes dimensions container');
  });

  it('ResultsTable.astro includes sortable header buttons with aria-sort', () => {
    const content = fs.readFileSync(resultsTablePath, 'utf-8');

    assert.ok(content.includes('data-sort-key="N"'), 'Includes sortable N column');
    assert.ok(content.includes('data-sort-key="known"'), 'Includes sortable Previous Best column');
    assert.ok(content.includes('data-sort-key="best"'), 'Includes sortable Verified Best column');
    assert.ok(content.includes('data-sort-key="diff"'), 'Includes sortable Gap column');
    assert.ok(content.includes('aria-sort'), 'Includes aria-sort attribute on sortable headers');
  });

  it('ResultsTable.astro supports clientPaginated mode with compact JSON index and results.astro enables it', () => {
    const tableContent = fs.readFileSync(resultsTablePath, 'utf-8');
    const resultsContent = fs.readFileSync(resultsPagePath, 'utf-8');

    assert.ok(tableContent.includes('clientPaginated'), 'ResultsTable.astro accepts clientPaginated prop');
    assert.ok(tableContent.includes('id="results-compact-index"'), 'ResultsTable.astro emits #results-compact-index');
    assert.ok(resultsContent.includes('clientPaginated={true}'), 'results.astro passes clientPaginated={true} to ResultsTable');
  });

  it('ResultsTable.astro and results.astro adhere to zero emoji constraint', () => {
    const resultsContent = fs.readFileSync(resultsPagePath, 'utf-8');
    const tableContent = fs.readFileSync(resultsTablePath, 'utf-8');
    const badgeContent = fs.readFileSync(shapeBadgePath, 'utf-8');

    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;
    assert.ok(!emojiRegex.test(resultsContent), 'results.astro must not contain emojis');
    assert.ok(!emojiRegex.test(tableContent), 'ResultsTable.astro must not contain emojis');
    assert.ok(!emojiRegex.test(badgeContent), 'shape_badge.ts must not contain emojis');
  });

  it('ResultsTable.astro and results.astro eradicate all em dashes', () => {
    const resultsContent = fs.readFileSync(resultsPagePath, 'utf-8');
    const tableContent = fs.readFileSync(resultsTablePath, 'utf-8');

    assert.ok(!resultsContent.includes('—'), 'results.astro must not contain —');
    assert.ok(!resultsContent.includes('&mdash;'), 'results.astro must not contain &mdash;');
    assert.ok(!tableContent.includes('—'), 'ResultsTable.astro must not contain —');
    assert.ok(!tableContent.includes('&mdash;'), 'ResultsTable.astro must not contain &mdash;');
  });

  it('enforces 3-tier radius scale (rounded-md, rounded-lg, rounded-xl) with no rounded-full or rounded-2xl', () => {
    const resultsContent = fs.readFileSync(resultsPagePath, 'utf-8');
    const tableContent = fs.readFileSync(resultsTablePath, 'utf-8');

    assert.ok(!resultsContent.includes('rounded-full'), 'results.astro should not contain rounded-full');
    assert.ok(!resultsContent.includes('rounded-2xl'), 'results.astro should not contain rounded-2xl');
    assert.ok(!tableContent.includes('rounded-full'), 'ResultsTable.astro should not contain rounded-full');
    assert.ok(!tableContent.includes('rounded-2xl'), 'ResultsTable.astro should not contain rounded-2xl');
  });

  it('removes animate-pulse from ResultsTable.astro', () => {
    const tableContent = fs.readFileSync(resultsTablePath, 'utf-8');
    assert.ok(!tableContent.includes('animate-pulse'), 'ResultsTable.astro must not contain animate-pulse');
  });

  it('ResultsTable.astro includes empty state and reset button; results.astro consolidates tables above live drawer', () => {
    const resultsContent = fs.readFileSync(resultsPagePath, 'utf-8');
    const tableContent = fs.readFileSync(resultsTablePath, 'utf-8');

    assert.ok(tableContent.includes('id="results-empty-state"'), 'ResultsTable includes #results-empty-state');
    assert.ok(tableContent.includes('id="empty-reset-filters"'), 'ResultsTable includes #empty-reset-filters');

    const mainTableIdx = resultsContent.indexOf('All Benchmark &amp; Attempted Results');
    const altMainTableIdx = resultsContent.indexOf('All Benchmark & Attempted Results');
    const resolvedMainIdx = mainTableIdx !== -1 ? mainTableIdx : altMainTableIdx;
    const drawerIdx = resultsContent.indexOf('<details id="recent-live-drawer"');

    assert.ok(resolvedMainIdx !== -1, 'results.astro includes All Benchmark & Attempted Results');
    assert.ok(drawerIdx !== -1, 'results.astro includes <details id="recent-live-drawer"');
    assert.ok(resolvedMainIdx < drawerIdx, 'All Benchmark & Attempted Results appears before <details id="recent-live-drawer"');
    assert.ok(!resultsContent.includes('Newly Improved Bounds'), 'Removes redundant Newly Improved Bounds table');
    assert.ok(!resultsContent.includes('Most Promising Target Shapes'), 'Removes redundant Priority Queue card grid');
  });
});
