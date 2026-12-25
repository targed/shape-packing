import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import {
  parsePackingSubmission,
  inferProblemFromFilename,
  computeMetricFromContainerS,
  estimateMinimalEnclosingScale,
  formatCoordinatesTable,
} from '../src/lib/submission_parser.ts';

describe('Community Submission Multi-Format Parser', () => {
  it('parses repo values-style JSON cleanly', () => {
    const raw = JSON.stringify({
      problem_id: '3_3_in_circle',
      N: 3,
      inner_token: '3',
      container_token: 'CIRCLE',
      S: 4.330127,
      final_metric: 2.5,
      values: [-2, -1, 0, 0, 1.5, 0, 2, -1, 0],
    });
    const parsed = parsePackingSubmission(raw);
    assert.equal(parsed.ok, true);
    assert.equal(parsed.format, 'values_json');
    assert.equal(parsed.n, 3);
    assert.equal(parsed.problemHint, '3_3_in_circle');
    assert.equal(parsed.innerTokenHint, '3');
    assert.equal(parsed.containerTokenHint, 'CIRCLE');
    assert.equal(parsed.metricS, 2.5);
    assert.equal(parsed.values.length, 9);
  });

  it('parses positions-style JSON and object arrays with degree conversion', () => {
    const raw = JSON.stringify({
      N: 2,
      nsi: 4,
      nsc: 4,
      S: 2.0,
      positions: [
        { cx: -0.5, cy: -0.5, a: 90 },
        { cx: 0.5, cy: 0.5, a: 180 },
      ],
    });
    const parsed = parsePackingSubmission(raw, { angleUnit: 'deg' });
    assert.equal(parsed.ok, true);
    assert.equal(parsed.format, 'positions_json');
    assert.equal(parsed.n, 2);
    assert.ok(Math.abs(parsed.values[2] - Math.PI / 2) < 1e-9);
    assert.ok(Math.abs(parsed.values[5] - Math.PI) < 1e-9);
    assert.ok(parsed.metricS !== null && parsed.metricS > 0);
  });

  it('parses JSON array of triples and pairs', () => {
    const triples = parsePackingSubmission('[[-0.5, 0, 0], [0.5, 0, 1.57]]');
    assert.equal(triples.ok, true);
    assert.equal(triples.n, 2);
    assert.deepEqual(triples.values, [-0.5, 0, 0, 0.5, 0, 1.57]);

    const pairs = parsePackingSubmission('[[0, 1], [0, -1]]');
    assert.equal(pairs.ok, true);
    assert.equal(pairs.n, 2);
    assert.deepEqual(pairs.values, [0, 1, 0, 0, -1, 0]);
  });

  it('parses plain text / CSV tables with comments, 4-col index x y a, and 3-col Packomania index x y', () => {
    const tableWithHeaders = [
      '# problem = 2_4_in_4',
      '# s = 2.0',
      '1, -0.5, -0.5, 0',
      '2,  0.5,  0.5, 45',
    ].join('\n');
    const parsed4 = parsePackingSubmission(tableWithHeaders, { angleUnit: 'deg' });
    assert.equal(parsed4.ok, true);
    assert.equal(parsed4.n, 2);
    assert.equal(parsed4.problemHint, '2_4_in_4');
    assert.equal(parsed4.metricS, 2.0);
    assert.ok(Math.abs(parsed4.values[5] - Math.PI / 4) < 1e-9);

    const packomaniaRows = [
      '1  0.35355339  0.35355339',
      '2 -0.35355339 -0.35355339',
      '3 -0.35355339  0.35355339',
    ].join('\n');
    const parsedPacko = parsePackingSubmission(packomaniaRows, {
      scaleMode: 'unit_container',
      unitInnerScale: 0.25,
    });
    assert.equal(parsedPacko.ok, true);
    assert.equal(parsedPacko.n, 3);
    assert.ok(Math.abs(parsedPacko.values[0] - 0.35355339 / 0.25) < 1e-6);
    assert.equal(parsedPacko.values[2], 0);
  });

  it('computes exact metric conversion and estimates minimal enclosing container S', () => {
    const metric = computeMetricFromContainerS(2.0, 'CIRCLE', 'CIRCLE');
    assert.equal(metric, 2.0);

    // Two unit circles centered at (-1, 0) and (1, 0) require enclosing circle radius S = 2.0
    const estCircle = estimateMinimalEnclosingScale([-1, 0, 0, 1, 0, 0], 'CIRCLE', 'CIRCLE');
    assert.ok(Math.abs(estCircle.S - 2.0) < 1e-6);
    assert.ok(Math.abs(estCircle.metricS - 2.0) < 1e-6);

    // Two touching congruent squares side-by-side require container scale S = 2.0 (metric s = 2.0)
    const estSq = estimateMinimalEnclosingScale([-0.5, 0.5, 0, 0.5, -0.5, 0], '4', '4');
    assert.ok(Math.abs(estSq.metricS - 2.0) < 1e-5, `Expected s ~= 2.0, got ${estSq.metricS}`);

    // L-container 2*S outer side applies strictly to 4 (square) and CIRCLE, never TAN or DOMINO
    assert.equal(computeMetricFromContainerS(3.0, 'TAN', 'L'), 3.0);
    assert.equal(computeMetricFromContainerS(5.0, 'DOMINO', 'L'), 5.0);
    assert.ok(Math.abs(computeMetricFromContainerS(Math.SQRT2, '4', 'L') - 2.0) < 1e-9);
    assert.equal(computeMetricFromContainerS(1.5, 'CIRCLE', 'L'), 3.0);
  });

  it('infers canonical problem hints from filenames', () => {
    assert.deepEqual(inferProblemFromFilename('3_3_in_circle.json'), {
      problemId: '3_3_in_CIRCLE',
      familySlug: '3_in_CIRCLE',
      n: 3,
    });
    assert.deepEqual(inferProblemFromFilename('10_cir_in_4.txt'), {
      problemId: '10_CIRCLE_in_4',
      familySlug: 'CIRCLE_in_4',
      n: 10,
    });
    assert.deepEqual(inferProblemFromFilename('cno12.txt'), {
      problemId: '12_CIRCLE_in_9',
      familySlug: 'CIRCLE_in_9',
      n: 12,
    });
  });

  it('formats normalized coordinate tables cleanly for upstream export', () => {
    const table = formatCoordinatesTable([-0.5, 0, 0, 0.5, 0, 1.5], 2);
    assert.ok(table.includes('-0.500000000000'));
    assert.equal(table.trim().split('\n').length, 2);
  });

  it('flags flat cut-edge violations for SEMICIRCLE and QUADRANT containers', () => {
    // Valid unit circle inside SEMICIRCLE (y >= 1.0 so bottom edge y >= 0)
    const semiValid = estimateMinimalEnclosingScale([0, 1.0, 0], 'CIRCLE', 'SEMICIRCLE');
    assert.equal(semiValid.flatEdgeViolation, false);

    // Invalid unit circle crossing SEMICIRCLE flat cut-edge (y < 1.0)
    const semiInvalid = estimateMinimalEnclosingScale([0, 0.5, 0], 'CIRCLE', 'SEMICIRCLE');
    assert.equal(semiInvalid.flatEdgeViolation, true);

    // Valid unit circle inside QUADRANT (x >= 1.0 && y >= 1.0)
    const quadValid = estimateMinimalEnclosingScale([1.0, 1.0, 0], 'CIRCLE', 'QUADRANT');
    assert.equal(quadValid.flatEdgeViolation, false);

    // Invalid unit circle crossing QUADRANT x = 0 edge
    const quadInvalidX = estimateMinimalEnclosingScale([0.5, 1.0, 0], 'CIRCLE', 'QUADRANT');
    assert.equal(quadInvalidX.flatEdgeViolation, true);

    // Invalid polygon vertex crossing QUADRANT y = 0 edge
    const quadPolyInvalid = estimateMinimalEnclosingScale([1.0, -0.5, 0], '4', 'QUADRANT');
    assert.equal(quadPolyInvalid.flatEdgeViolation, true);
  });
});
