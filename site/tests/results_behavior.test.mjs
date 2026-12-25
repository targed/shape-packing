import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { registerHooks } from 'node:module';
import { fileURLToPath, pathToFileURL } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

// Allow importing .ts files that use extensionless relative imports (matching Astro/Vite).
registerHooks({
  resolve(specifier, context, nextResolve) {
    if (
      (specifier.startsWith('./') || specifier.startsWith('../')) &&
      !/\.[a-zA-Z0-9]+$/.test(specifier) &&
      context.parentURL?.startsWith('file://')
    ) {
      const parentPath = fileURLToPath(context.parentURL);
      const candidate = path.resolve(path.dirname(parentPath), `${specifier}.ts`);
      if (fs.existsSync(candidate)) {
        return { url: pathToFileURL(candidate).href, shortCircuit: true };
      }
    }
    return nextResolve(specifier, context);
  },
});

const {
  RECORD_MIN_IMPROVEMENT,
  canonicalId,
  isUnbackedCircleIn8Inversion,
  formatBenchmarkType,
  formatSolverResult,
  isFirstSolveProblem,
  mergeLiveUpdates,
} = await import('../src/lib/ui/results_filters.ts');

const { parseShapeToken } = await import('../src/lib/visualization/render_packing.ts');
const {
  normalizeProblemId,
  formatBenchmarkType: formatPvBenchmarkType,
  formatComparisonStatus: formatPvComparisonStatus,
  isSafeHttpUrl: isSafePvUrl,
} = await import('../src/lib/ui/problem_viewer.ts');

function makeProblem(overrides = {}) {
  return {
    id: '4_3_in_3',
    problem_family: '3_in_3',
    family_name: 'Triangles in Triangle',
    N: 4,
    inner_token: '3',
    container_token: '3',
    known_value: 2.0,
    our_best_metric: null,
    our_best_s: null,
    diff: null,
    closeness_pct: null,
    status: 'best_known',
    benchmark_type: 'best_known',
    attempted: false,
    comparison_status: 'unattempted',
    first_solve: false,
    tier: 'benchmark',
    priority_rank: 5,
    has_coords: false,
    has_solution: false,
    source_url: null,
    source_note: null,
    ...overrides,
  };
}

describe('Results behavioral helpers & live merge', () => {
  it('normalizes TRIANGLE (ARBITRARY) to ARBITRARY_TRIANGLE in parseShapeToken and canonicalId', () => {
    assert.equal(parseShapeToken('TRIANGLE (ARBITRARY)'), 'ARBITRARY_TRIANGLE');
    assert.equal(canonicalId(5, 'CIR', 'TRIANGLE (ARBITRARY)'), '5_CIRCLE_in_ARBITRARY_TRIANGLE');
    assert.equal(normalizeProblemId('5_CIRCLE_in_TRIANGLE (ARBITRARY)'), '5_CIRCLE_in_ARBITRARY_TRIANGLE');
  });

  it('uses 1e-5 record improvement threshold (RECORD_MIN_IMPROVEMENT)', () => {
    assert.equal(RECORD_MIN_IMPROVEMENT, 1e-5);
    const data = [
      makeProblem({ id: '4_3_in_3', known_value: 2.0 }),
      makeProblem({ id: '5_3_in_3', N: 5, known_value: 2.0 }),
    ];
    mergeLiveUpdates(data, {
      updates: [
        { id: '4_3_in_3', inner_token: '3', container_token: '3', n: 4, best_s: 2.0 - 5e-6, reference_s: 2.0, has_coords: true },
        { id: '5_3_in_3', inner_token: '3', container_token: '3', n: 5, best_s: 2.0 - 2e-5, reference_s: 2.0, has_coords: true },
      ],
    });
    assert.equal(data[0].comparison_status, 'matches_best_known', '5e-6 rounding diff is NOT a tighter bound');
    assert.equal(data[1].comparison_status, 'NEW_BEST', '2e-5 improvement IS a tighter bound');
  });

  it('skips unbacked CIRCLE_in_8 metric inversions unless backed by coordinates', () => {
    const product = 2 * Math.sin(Math.PI / 8);
    const refS = 1.5;
    const invertedBestS = product / refS; // ~0.5102

    assert.equal(isUnbackedCircleIn8Inversion('CIRCLE', '8', invertedBestS, refS, false), true);
    assert.equal(isUnbackedCircleIn8Inversion('CIRCLE', '8', invertedBestS, refS, true), false);
    assert.equal(isUnbackedCircleIn8Inversion('3', '8', invertedBestS, refS, false), false);

    const data = [
      makeProblem({
        id: '10_CIRCLE_in_8',
        problem_family: 'circle_in_8',
        N: 10,
        inner_token: 'CIRCLE',
        container_token: '8',
        known_value: refS,
      }),
    ];
    mergeLiveUpdates(data, {
      updates: [
        {
          id: '10_CIRCLE_in_8',
          canonical_id: '10_CIRCLE_in_8',
          inner_token: 'CIRCLE',
          container_token: '8',
          n: 10,
          best_s: invertedBestS,
          reference_s: refS,
          has_coords: false,
        },
      ],
    });
    assert.equal(data[0].comparison_status, 'metric_inversion_skipped');
    assert.equal(data[0].diff, null);
    assert.equal(data[0].has_coords, false);
    assert.equal(formatSolverResult('metric_inversion_skipped', true, true).label, 'Needs Re-verify');
  });

  it('gates has_coords strictly on live u.has_coords, not best_s !== null', () => {
    const data = [
      makeProblem({ id: '4_3_in_3', known_value: 2.0 }),
      makeProblem({ id: '5_3_in_3', N: 5, known_value: 2.0 }),
    ];
    mergeLiveUpdates(data, {
      updates: [
        { id: '4_3_in_3', inner_token: '3', container_token: '3', n: 4, best_s: 2.0, reference_s: 2.0, has_coords: false },
        { id: '5_3_in_3', inner_token: '3', container_token: '3', n: 5, best_s: 2.0, reference_s: 2.0, has_coords: true },
      ],
    });
    assert.equal(data[0].has_coords, false);
    assert.equal(data[0].has_solution, false);
    assert.equal(data[1].has_coords, true);
    assert.equal(data[1].has_solution, true);
  });

  it('preserves static priority_rank when live.priority_targets is empty', () => {
    const data = [makeProblem({ id: '4_3_in_3', priority_rank: 3 })];
    mergeLiveUpdates(data, { priority_targets: [], updates: [] });
    assert.equal(data[0].priority_rank, 3, 'Empty live priority_targets must not wipe static rank');

    mergeLiveUpdates(data, {
      priority_targets: [{ id: '9_4_in_4', inner_token: '4', container_token: '4', n: 9 }],
      updates: [],
    });
    assert.equal(data[0].priority_rank, null, 'Non-empty live priority_targets replaces static ranks');
  });

  it('classifies first solves separately from tighter bounds and never renders cadmium unattempted', () => {
    const data = [
      makeProblem({ id: '7_3_in_3', N: 7, known_value: null, status: 'frontier' }),
    ];
    mergeLiveUpdates(data, {
      updates: [
        { id: '7_3_in_3', inner_token: '3', container_token: '3', n: 7, best_s: 3.14, reference_s: null, has_coords: true },
      ],
    });
    assert.equal(data[0].comparison_status, 'first_solve');
    assert.equal(data[0].first_solve, true);
    assert.equal(isFirstSolveProblem(data[0]), true);
    assert.equal(formatSolverResult(data[0].comparison_status, data[0].attempted, true).label, 'First Solve');

    const benchNoRef = formatBenchmarkType('unattempted');
    assert.equal(benchNoRef.label, 'No Published Ref');
    assert.ok(!benchNoRef.className.includes('cadmium'), 'No Published Ref badge must not use cadmium');
    assert.equal(formatPvBenchmarkType('best_known'), 'Published Ref');
    assert.equal(formatPvComparisonStatus('metric_inversion_skipped'), 'Needs Re-verify');
    assert.equal(isSafePvUrl('javascript:alert(1)'), false);
    assert.equal(isSafePvUrl('https://erich-friedman.github.io/'), true);
  });

  it('matches live canonical_id when raw live id differs from normalized id', () => {
    const data = [
      makeProblem({
        id: '12_CIRCLE_in_ARBITRARY_TRIANGLE',
        problem_family: 'circle_in_arbitrary_triangle',
        N: 12,
        inner_token: 'CIRCLE',
        container_token: 'TRIANGLE (ARBITRARY)',
        known_value: null,
      }),
    ];
    mergeLiveUpdates(data, {
      updates: [
        {
          id: 'legacy_raw_id',
          canonical_id: '12_CIRCLE_in_ARBITRARY_TRIANGLE',
          best_s: 4.2,
          reference_s: null,
          has_coords: true,
        },
      ],
    });
    assert.equal(data[0].our_best_metric, 4.2);
    assert.equal(data[0].has_coords, true);
    assert.equal(data[0].comparison_status, 'first_solve');
  });
});

describe('Results & Problem static guardrails', () => {
  it('removes dark-mode leftovers and unsafe innerHTML from ResultsTable and problem_viewer', () => {
    const resultsTable = fs.readFileSync(path.join(siteDir, 'src/components/ResultsTable.astro'), 'utf-8');
    const resultsFilters = fs.readFileSync(path.join(siteDir, 'src/lib/ui/results_filters.ts'), 'utf-8');
    const problemViewer = fs.readFileSync(path.join(siteDir, 'src/lib/ui/problem_viewer.ts'), 'utf-8');
    const resultsPage = fs.readFileSync(path.join(siteDir, 'src/pages/results.astro'), 'utf-8');
    const problemPage = fs.readFileSync(path.join(siteDir, 'src/pages/problem.astro'), 'utf-8');

    for (const [name, src] of [
      ['ResultsTable.astro', resultsTable],
      ['results_filters.ts', resultsFilters],
      ['problem_viewer.ts', problemViewer],
      ['results.astro', resultsPage],
      ['problem.astro', problemPage],
    ]) {
      assert.ok(!src.includes('text-violet-300'), `${name} must not contain text-violet-300`);
      assert.ok(!src.includes('text-slate-400'), `${name} must not contain text-slate-400`);
      assert.ok(!src.includes('text-cadmium-light'), `${name} must not contain text-cadmium-light`);
      assert.ok(!src.includes('text-verify-light'), `${name} must not contain text-verify-light`);
      assert.ok(!src.includes('text-blueprint-light'), `${name} must not contain text-blueprint-light`);
      assert.ok(!src.includes('rounded-full'), `${name} must not contain rounded-full`);
      assert.ok(!src.includes('rounded-2xl'), `${name} must not contain rounded-2xl`);
      assert.ok(!src.includes('—'), `${name} must not contain em dash`);
    }

    assert.ok(!resultsTable.includes('.innerHTML'), 'ResultsTable.astro must not assign .innerHTML');
    assert.ok(!problemViewer.includes('.innerHTML'), 'problem_viewer.ts must not assign .innerHTML');
    assert.ok(resultsTable.includes('DOMParser'), 'ResultsTable.astro uses DOMParser for SVG');
    assert.ok(problemViewer.includes('DOMParser'), 'problem_viewer.ts uses DOMParser for SVG');
    assert.ok(resultsTable.includes('isSafeHttpUrl'), 'ResultsTable.astro checks isSafeHttpUrl');
    assert.ok(resultsTable.includes('activePreviewRequestId'), 'ResultsTable.astro guards preview modal against race conditions');
    assert.ok(resultsTable.includes('/api/v1/problems/'), 'ResultsTable.astro tries live problem endpoint before static JSON');
    assert.ok(resultsFilters.includes('results-index-error'), 'results_filters.ts shows error banner on index failure');
    assert.ok(problemViewer.includes("getElementById('problem-viewer-root')"), 'problem_viewer.ts guards auto-init');
    assert.ok(problemViewer.includes('&n=${encodeURIComponent(String(prob.n))}'), 'problem_viewer.ts appends &n= to contribute link');
  });
});
