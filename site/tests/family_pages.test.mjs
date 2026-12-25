import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Shape Family Detail & Benchmark Curve Gallery (Task 5)', () => {
  const familyDetailPagePath = path.join(siteDir, 'src', 'pages', 'family', '[slug].astro');
  const familyIndexPagePath = path.join(siteDir, 'src', 'pages', 'family', 'index.astro');
  const familyLivePath = path.join(siteDir, 'src', 'lib', 'ui', 'family_live.ts');
  const problemPagePath = path.join(siteDir, 'src', 'pages', 'problem.astro');
  const problemViewerPath = path.join(siteDir, 'src', 'lib', 'ui', 'problem_viewer.ts');
  const benchmarkCurvePath = path.join(siteDir, 'src', 'components', 'BenchmarkCurve.astro');
  const shapeBadgePath = path.join(siteDir, 'src', 'lib', 'visualization', 'shape_badge.ts');

  it('shape_badge.ts exports getShapeBadgeSvg alias for generateShapeBadgeSvg', async () => {
    const shapeBadgeModule = await import('../src/lib/visualization/shape_badge.ts');
    assert.strictEqual(typeof shapeBadgeModule.getShapeBadgeSvg, 'function', 'getShapeBadgeSvg must be exported');
    assert.strictEqual(typeof shapeBadgeModule.generateShapeBadgeSvg, 'function', 'generateShapeBadgeSvg must be exported');
    const svg1 = shapeBadgeModule.getShapeBadgeSvg('3', '4');
    const svg2 = shapeBadgeModule.generateShapeBadgeSvg('3', '4');
    assert.strictEqual(svg1, svg2, 'Both methods should produce identical SVG output');
  });

  it('family/[slug].astro includes breadcrumbs, badges, benchmark curve, packing gallery, and spec drawer', () => {
    const content = fs.readFileSync(familyDetailPagePath, 'utf-8');

    // Breadcrumb
    assert.ok(content.includes('/results'), 'Includes breadcrumb link to /results');
    assert.ok(content.includes('/family'), 'Includes breadcrumb link to /family');
    assert.ok(content.includes('family.slug'), 'Includes family slug in breadcrumb');

    // Shape badge
    assert.ok(content.includes('getShapeBadgeSvg') || content.includes('generateShapeBadgeSvg'), 'Integrates shape badge');
    assert.ok(content.includes('badgeSvg'), 'Renders badgeSvg');

    // Technical badges
    assert.ok(content.includes('familyProblems.length'), 'Displays total problems count');
    assert.ok(content.includes('proved_optimal_count'), 'Displays proved optimal count');
    assert.ok(content.includes('newBestCount') || content.includes('Improved Bounds'), 'Displays improved bounds count');

    // Container & Inner shape metadata
    assert.ok(content.includes('inner_shape'), 'Displays inner_shape');
    assert.ok(content.includes('container_shape'), 'Displays container_shape');

    // Benchmark curve
    assert.ok(content.includes('BenchmarkCurve'), 'Renders BenchmarkCurve component');

    // Packing visualizer gallery
    assert.ok(content.includes('PackingVisual'), 'Renders PackingVisual component');
    assert.ok(content.includes('solvedProblems'), 'Filters and renders solvedProblems');
    assert.ok(content.includes('MAX_INITIAL_PLATES = 8'), 'Caps initial gallery plates at 8');
    assert.ok(content.includes('extra-family-plate hidden'), 'Hides extra plates beyond the initial 8');
    assert.ok(content.includes('id="toggle-all-plates"'), 'Provides toggle-all-plates button');

    // Collapsible specification drawer
    assert.ok(content.includes('<details'), 'Uses collapsible <details> element');
    assert.ok(content.includes('<summary'), 'Uses <summary> trigger');
    assert.ok(content.includes('reqData.content'), 'Renders reqData.content');
    assert.ok(content.includes('specBlocks'), 'Formats specification blocks cleanly');

    // ResultsTable
    assert.ok(content.includes('<ResultsTable'), 'Renders ResultsTable component');
  });

  it('family_live.ts reads payload.items and maps status tokens to human-readable badges', () => {
    const content = fs.readFileSync(familyLivePath, 'utf-8');

    assert.ok(content.includes('payload?.items') || content.includes('payload.items'), 'Reads payload.items from /api/v1/problems');
    assert.ok(content.includes('payload?.problems') || content.includes('payload.problems'), 'Keeps fallback for payload.problems');
    assert.ok(content.includes('total_attempts'), 'Reads p.total_attempts');
    assert.ok(content.includes('NEW BEST'), 'Maps improved bounds to NEW BEST badge');
    assert.ok(content.includes('Matches Previous Best'), 'Maps close bounds to Matches Previous Best badge');
    assert.ok(content.includes('Proved Optimal'), 'Maps proved_optimal to Proved Optimal');
    assert.ok(content.includes('Best Known'), 'Maps best_known to Best Known');
    assert.ok(content.includes('Attempted'), 'Maps attempted / unattempted with attempts to Attempted');
    assert.ok(content.includes('limit=1000'), 'Requests up to 1000 problems for family live sync');
    assert.ok(content.includes('finally'), 'Clears timeout inside finally block');
    assert.ok(content.includes('1e-5'), 'Uses 1e-5 record improvement threshold');
    assert.ok(!content.includes('text-violet-300'), 'Removes dark-mode text-violet-300 leftover');
    assert.ok(!content.includes('badge.textContent = p.status'), 'Does not overwrite badge text with raw p.status token');
    assert.ok(!content.includes('.innerHTML'), 'Does not assign .innerHTML in family_live.ts');
  });

  it('family/[slug].astro normalizes data-inner and data-container with parseShapeToken', () => {
    const content = fs.readFileSync(familyDetailPagePath, 'utf-8');
    assert.ok(content.includes('parseShapeToken'), 'Imports and uses parseShapeToken');
    assert.ok(content.includes('data-inner={String(parseShapeToken(innerToken)).toUpperCase()}'), 'Normalizes data-inner');
    assert.ok(content.includes('data-container={String(parseShapeToken(containerToken)).toUpperCase()}'), 'Normalizes data-container');
    assert.ok(!content.includes('text-violet-300'), 'Removes dark-mode text-violet-300 leftover');
  });

  it('family_search.ts uses light-mode contrast tokens and URL sync', () => {
    const searchPath = path.join(siteDir, 'src', 'lib', 'ui', 'family_search.ts');
    const content = fs.readFileSync(searchPath, 'utf-8');
    assert.ok(!content.includes('text-slate-300'), 'Removes dark-mode text-slate-300');
    assert.ok(!content.includes('hover:text-white'), 'Removes dark-mode hover:text-white');
    assert.ok(content.includes('text-ink-secondary hover:text-ink'), 'Uses Option A ink-secondary/ink tokens');
    assert.ok(content.includes("next.set('q'"), 'Syncs search query to URL');
    assert.ok(content.includes("next.set('tier'"), 'Syncs tier filter to URL');
  });

  it('problem.astro and problem_viewer.ts use Previous Best (s) and include #pv-picker', () => {
    const pageContent = fs.readFileSync(problemPagePath, 'utf-8');
    const viewerContent = fs.readFileSync(problemViewerPath, 'utf-8');

    assert.ok(pageContent.includes('Previous Best (s)'), 'Uses Previous Best (s) label');
    assert.ok(!pageContent.includes('Friedman Ref (s)'), 'Removes Friedman Ref (s) label');
    assert.ok(pageContent.includes('id="pv-picker"'), 'Includes #pv-picker container');
    assert.ok(pageContent.includes('id="pv-id-input"'), 'Includes #pv-id-input quick jump field');
    for (const sampleId of ['3_in_3_6', '4_in_6_9', '3_10_in_6', '3_in_circle_3']) {
      assert.ok(pageContent.includes(sampleId), `Includes featured sample ${sampleId}`);
    }

    assert.ok(viewerContent.includes('pv-picker'), 'problem_viewer.ts toggles #pv-picker visibility');
    assert.ok(viewerContent.includes('normalizeProblemId'), 'problem_viewer.ts normalizes problem IDs');
  });

  it('family/index.astro includes catalog header, search filter, and cards with shape badges', () => {
    const content = fs.readFileSync(familyIndexPagePath, 'utf-8');

    // Header & Summary badges
    assert.ok(content.includes('Problem Family Catalog'), 'Includes page title');
    assert.ok(content.includes('families.length'), 'Displays families count');

    // Instant search input
    assert.ok(content.includes('id="family-search"'), 'Includes family search input');
    assert.ok(content.includes('id="clear-family-search"'), 'Includes clear family search button');
    assert.ok(content.includes('bg-surface-elevated'), 'Search input uses bg-surface-elevated');
    assert.ok(content.includes('border-hairline'), 'Search input uses border-hairline');
    assert.ok(content.includes('rounded-md'), 'Search input uses rounded-md');

    // Cards with shape badges
    assert.ok(content.includes('getShapeBadgeSvg') || content.includes('generateShapeBadgeSvg'), 'Uses shape badges on cards');
    assert.ok(content.includes('bg-surface border border-hairline hover:bg-surface-elevated'), 'Uses archival card styling');
  });

  it('BenchmarkCurve.astro renders SVG vector curves with Previous Best, Verified Best series, and cadmium records', () => {
    const content = fs.readFileSync(benchmarkCurvePath, 'utf-8');

    // Both series
    assert.ok(content.includes('#64748b'), 'Previous best reference series stroke #64748b');
    assert.ok(content.includes('#1d4ed8'), 'Verified best series stroke #1d4ed8');
    assert.ok(content.includes('#a16207'), 'Option A cadmium points stroke/fill #a16207 for NEW_BEST');
    assert.ok(content.includes('NEW_BEST'), 'Identifies NEW_BEST status');
    assert.ok(content.includes('No plottable bounds yet'), 'Includes clean empty state for frontier families');
    assert.ok(content.includes('rgba(15, 23, 42, 0.08)'), 'Uses visible dark vertical grid lines on light canvas');
    assert.ok(!content.includes('rgba(255, 255, 255, 0.05)'), 'Removes invisible white grid lines');
    assert.ok(!content.includes('fill-slate-400'), 'Removes low-contrast fill-slate-400');

    // Monospace axis labels and grid hairlines
    assert.ok(content.includes('font-mono'), 'Uses monospace labels');
    assert.ok(content.includes('grid-y') || content.includes('grid-x'), 'Includes grid hairlines');
    assert.ok(content.includes('Instances (N)'), 'Includes N-axis title');
    assert.ok(content.includes('Metric (s)'), 'Includes s-axis title');

    // Legend
    assert.ok(content.includes('Previous Best'), 'Includes Previous Best reference legend');
    assert.ok(content.includes('Verified Best Bound'), 'Includes Verified Best bound legend');
    assert.ok(content.includes('Improved Bound'), 'Includes improved bound legend');
  });

  it('adheres strictly to the zero emoji constraint across all Task 5 files', () => {
    const files = [familyDetailPagePath, familyIndexPagePath, familyLivePath, problemPagePath, problemViewerPath, benchmarkCurvePath, shapeBadgePath];
    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;

    for (const f of files) {
      const content = fs.readFileSync(f, 'utf-8');
      assert.ok(!emojiRegex.test(content), `${path.basename(f)} must not contain emojis`);
    }
  });

  it('eradicates all em dashes across all Task 5 files', () => {
    const files = [familyDetailPagePath, familyIndexPagePath, familyLivePath, problemPagePath, problemViewerPath, benchmarkCurvePath, shapeBadgePath];

    for (const f of files) {
      const content = fs.readFileSync(f, 'utf-8');
      assert.ok(!content.includes('\u2014'), `${path.basename(f)} must not contain em dash (\\u2014)`);
      assert.ok(!content.includes('&mdash;'), `${path.basename(f)} must not contain &mdash;`);
    }
  });

  it('enforces 3-tier radius scale (rounded-md, rounded-lg, rounded-xl) with no rounded-full or rounded-2xl', () => {
    const files = [familyDetailPagePath, familyIndexPagePath, familyLivePath, problemPagePath, problemViewerPath, benchmarkCurvePath];

    for (const f of files) {
      const content = fs.readFileSync(f, 'utf-8');
      assert.ok(!content.includes('rounded-full'), `${path.basename(f)} should not contain rounded-full`);
      assert.ok(!content.includes('rounded-2xl'), `${path.basename(f)} should not contain rounded-2xl`);
    }
  });
});
