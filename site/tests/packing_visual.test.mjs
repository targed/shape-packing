import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import {
  BLUEPRINT_PALETTE,
  generatePackingSvgElements,
  inverseFriedmanMetric,
  renderSolutionSvgHtml,
} from '../src/lib/visualization/render_packing.ts';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Architectural Visualization Plate (Task 2)', () => {
  it('render_packing.ts exports cohesive archival drafting palette matching spec', () => {
    assert.deepEqual(BLUEPRINT_PALETTE, [
      '#1d4ed8', // cobalt
      '#0f766e', // teal
      '#b45309', // ochre
      '#334155', // slate ink
      '#0369a1', // cerulean
      '#4338ca', // indigo
      '#047857', // forest
    ]);
  });

  it('generatePackingSvgElements returns bounding box metrics (minX, maxX, minY, maxY, spanX, spanY)', () => {
    const mockSolution = {
      N: 2,
      S: 2.5,
      final_metric: 2.5,
      values: [0, 0, 0, 1, 1, 0],
      container_token: 'CIRCLE',
      inner_token: 'CIRCLE',
    };

    const res = generatePackingSvgElements(mockSolution);
    assert.ok(res, 'SVG data generated');
    assert.equal(typeof res.minX, 'number');
    assert.equal(typeof res.maxX, 'number');
    assert.equal(typeof res.minY, 'number');
    assert.equal(typeof res.maxY, 'number');
    assert.equal(typeof res.spanX, 'number');
    assert.equal(typeof res.spanY, 'number');
    assert.equal(typeof res.padding, 'number');

    assert.ok(res.spanX > 0, 'spanX must be positive');
    assert.ok(res.spanY > 0, 'spanY must be positive');
    assert.equal(res.spanX, res.maxX - res.minX);
    assert.equal(res.spanY, res.maxY - res.minY);
  });

  it('PackingVisual.astro satisfies architectural plate aesthetic and zero emoji constraint', () => {
    const visualPath = path.join(siteDir, 'src', 'components', 'PackingVisual.astro');
    const content = fs.readFileSync(visualPath, 'utf-8');

    // Architectural plate container styling
    assert.ok(content.includes('bg-surface'), 'Uses bg-surface');
    assert.ok(content.includes('border-hairline'), 'Uses border-hairline');
    assert.ok(content.includes('compact = false'), 'Supports compact prop for clean homepage plates');

    // Origin crosshairs
    assert.ok(content.includes('crosshairs'), 'Contains crosshairs group');
    assert.ok(content.includes('y1="0"'), 'Horizontal crosshair on y=0');
    assert.ok(content.includes('x1="0"'), 'Vertical crosshair on x=0');

    // Container boundary & shape opacity
    assert.ok(content.includes('stroke-dasharray={`${dashUnit},${dashUnit}`}'), 'Container dashed stroke');
    assert.ok(content.includes('fill-opacity="0.22"'), 'Shape clean archival fill opacity 0.22');

    // Footer metrics & tokens
    assert.ok(content.includes('text-blueprint'), 'N formatted with text-blueprint');
    assert.ok(content.includes('text-verify'), 'Metric formatted with text-verify');

    // Clean Export SVG button
    assert.ok(content.includes('export-svg-btn'), 'Has export-svg-btn class');
    assert.ok(content.includes('Export SVG'), 'Button text Export SVG');
    assert.ok(content.includes('data-filename'), 'Has download filename');

    // Zero emojis check
    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;
    assert.ok(!emojiRegex.test(content), 'PackingVisual.astro should contain no emojis');
  });

  it('supports curved SVG arc paths (SEMICIRCLE, QUADRANT) and canonical quad polygons centered cleanly', () => {
    const semiRes = generatePackingSvgElements({
      N: 1,
      S: 2.0,
      final_metric: 2.0,
      values: [0, 1.0, 0],
      container_token: 'SEMICIRCLE',
      inner_token: 'CIRCLE',
    });
    assert.ok(semiRes, 'Semicircle SVG data generated');
    assert.ok(semiRes.containerArcPath && semiRes.containerArcPath.includes('A '), 'Semicircle produces SVG arc path');
    // Upper half-disk y in [0, S] -> SVG y in [-S, 0]; viewBox should frame [-2, 0] symmetrically without wasting half canvas
    assert.ok(semiRes.minY >= -2.1 && semiRes.maxY <= 0.1, `Expected semicircle bounds in upper half SVG, got [${semiRes.minY}, ${semiRes.maxY}]`);

    const quadRes = generatePackingSvgElements({
      N: 1,
      S: 1 + Math.SQRT2,
      final_metric: 1 + Math.SQRT2,
      values: [1.0, 1.0, 0],
      container_token: 'QUADRANT',
      inner_token: 'CIRCLE',
    });
    assert.ok(quadRes && quadRes.containerArcPath && quadRes.containerArcPath.includes('L '), 'Quadrant produces SVG arc+corner path');

    const rhomRes = generatePackingSvgElements({
      N: 1,
      S: 4 / Math.sqrt(3),
      final_metric: 4 / Math.sqrt(3),
      values: [0, 0, 0],
      container_token: 'RHOMBUS',
      inner_token: 'CIRCLE',
    });
    assert.ok(rhomRes && rhomRes.containerVertices && rhomRes.containerVertices.length === 4, 'Rhombus has 4 vertices');

    const frontierQuadRes = generatePackingSvgElements({
      N: 1,
      S: 4.0,
      final_metric: 4.0,
      values: [0, 0, 0],
      container_token: 'TRAPEZOID',
      inner_token: 'PARALLELOGRAM',
    });
    assert.ok(frontierQuadRes && frontierQuadRes.containerVertices?.length === 4 && frontierQuadRes.shapes[0].vertices?.length === 4, 'Frontier quad pair renders 4-vertex inner and container polygons');
  });

  it('PackingVisual.astro offers Export JSON alongside Export SVG', () => {
    const visualPath = path.join(siteDir, 'src', 'components', 'PackingVisual.astro');
    const content = fs.readFileSync(visualPath, 'utf-8');
    assert.ok(content.includes('export-json-btn'), 'Has export-json-btn class');
    assert.ok(content.includes('Export JSON'), 'Button text Export JSON');
    assert.ok(content.includes('data-json='), 'Serializes JSON payload attribute');
    assert.ok(content.includes("packing_export"), 'Imports external packing_export module for strict CSP');
  });

  it('restricts 2*S L-container inverse metric strictly to 4 and CIRCLE', () => {
    assert.equal(inverseFriedmanMetric(3.0, 'TAN', 'L'), 3.0);
    assert.equal(inverseFriedmanMetric(5.0, 'DOMINO', 'L'), 5.0);
    assert.ok(Math.abs(inverseFriedmanMetric(2.0, '4', 'L') - Math.SQRT2) < 1e-9);
    assert.equal(inverseFriedmanMetric(3.0, 'CIRCLE', 'L'), 1.5);

    const tanInL = generatePackingSvgElements({
      N: 1,
      S: 3.0,
      final_metric: 3.0,
      values: [0, 0, 0],
      inner_token: 'TAN',
      container_token: 'L',
    });
    assert.ok(tanInL && Math.abs(tanInL.S - 3.0) < 1e-9, `Expected S=3.0 for TAN_in_L, got ${tanInL?.S}`);
  });

  it('renderSolutionSvgHtml adds packing-svg class, supports ELLIPSE/ARBITRARY_TRIANGLE, and guards short value arrays', () => {
    const rendered = renderSolutionSvgHtml({
      N: 1,
      S: 2.0,
      final_metric: 2.0,
      values: [0, 0, 0],
      inner_token: 'CIRCLE',
      container_token: 'ELLIPSE',
    });
    assert.ok(rendered && rendered.svgHtml.includes('class="packing-svg '), 'Rendered SVG includes packing-svg class');
    assert.ok(rendered.svgHtml.includes('xmlns="http://www.w3.org/2000/svg"'), 'Rendered SVG includes SVG namespace for DOMParser');

    const arb = generatePackingSvgElements({
      N: 1,
      S: 2.0,
      final_metric: 2.0,
      values: [0, 0, 0],
      inner_token: 'CIRCLE',
      container_token: 'TRIANGLE (ARBITRARY)',
    });
    assert.ok(arb && arb.containerVertices && arb.containerVertices.length === 3, 'Arbitrary triangle has 3 vertices');

    const shortValues = generatePackingSvgElements({
      N: 3,
      S: 2.0,
      final_metric: 2.0,
      values: [0, 0, 0, 1],
      inner_token: 'CIRCLE',
      container_token: 'CIRCLE',
    });
    assert.equal(shortValues, null, 'Returns null when values.length < N * 2 to prevent stacked shapes');

    const exportSource = fs.readFileSync(path.join(siteDir, 'src', 'lib', 'visualization', 'packing_export.ts'), 'utf-8');
    assert.ok(exportSource.includes("bgRect.setAttribute('fill', '#ffffff')"), 'SVG export uses white background');
    assert.ok(!exportSource.includes('#0b0f17'), 'SVG export removes legacy dark background');
    assert.ok(exportSource.includes("querySelector<HTMLSpanElement>('span')"), 'Export feedback updates child span without wiping icon');
  });
});
