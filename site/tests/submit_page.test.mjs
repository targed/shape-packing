import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Community Submission Page (/submit)', () => {
  const submitPagePath = path.join(siteDir, 'src', 'pages', 'submit.astro');
  const submitCatalogPath = path.join(siteDir, 'src', 'pages', 'submit-catalog.json.ts');
  const submitControllerPath = path.join(siteDir, 'src', 'lib', 'ui', 'submit_page.ts');
  const parserPath = path.join(siteDir, 'src', 'lib', 'submission_parser.ts');
  const layoutPath = path.join(siteDir, 'src', 'layouts', 'BaseLayout.astro');

  it('submit.astro offloads catalog to submit-catalog.json, includes inline alert and collapsed overrides', () => {
    const content = fs.readFileSync(submitPagePath, 'utf-8');
    const controller = fs.readFileSync(submitControllerPath, 'utf-8');

    assert.ok(fs.existsSync(submitCatalogPath), 'submit-catalog.json.ts endpoint exists');
    const catalogEndpoint = fs.readFileSync(submitCatalogPath, 'utf-8');
    assert.ok(catalogEndpoint.includes('export const GET'), 'submit-catalog.json.ts exports GET');
    assert.ok(catalogEndpoint.includes('families') && catalogEndpoint.includes('snapshot'), 'submit-catalog.json.ts emits families and snapshot');

    assert.ok(!content.includes('id="submit-catalog-data"'), 'submit.astro does not embed inline #submit-catalog-data');
    assert.ok(content.includes('id="submit-page-root"') && content.includes('data-base={base}'), 'submit.astro exposes #submit-page-root with data-base');
    assert.ok(content.includes('id="submit-inline-alert"') && content.includes('role="alert"'), 'submit.astro includes #submit-inline-alert');
    assert.ok(content.includes('<details id="submit-format-overrides"'), 'submit.astro groups secondary overrides inside #submit-format-overrides');
    assert.ok(controller.includes('submit-catalog.json'), 'submit_page.ts fetches submit-catalog.json');
    assert.ok(controller.includes('Stored Geometry (offline snapshot)'), 'submit_page.ts labels offline snapshot geometry');
  });

  it('submit.astro exposes frictionless input, attribution, format controls, queue, preview, and receipt', () => {
    const content = fs.readFileSync(submitPagePath, 'utf-8');
    for (const id of [
      'submit-username',
      'submit-source-note',
      'submit-source-url',
      'submit-family',
      'submit-n',
      'submit-angle-unit',
      'submit-scale-mode',
      'submit-metric-s',
      'submit-raw-input',
      'submit-dropzone',
      'submit-queue-body',
      'preview-svg-host',
      'btn-submit-selected',
      'btn-submit-all',
      'submit-receipt-card',
      'btn-receipt-svg',
      'btn-receipt-json',
      'btn-receipt-copy',
    ]) {
      assert.ok(content.includes(`id="${id}"`), `submit.astro includes #${id}`);
    }
  });

  it('links Submit Packing in BaseLayout navigation and footer', () => {
    const layout = fs.readFileSync(layoutPath, 'utf-8');
    assert.ok(layout.includes('/submit'), 'BaseLayout includes /submit link');
    assert.ok(layout.includes('https://erich-friedman.github.io/packing/'), 'Footer credits Erich Friedman Packing Center');
    assert.ok(layout.includes('https://www.packomania.com/'), 'Footer credits Packomania');
  });

  it('enforces DOM XSS safety, zero emojis, zero em dashes, and 3-tier radius rules across submit files', () => {
    const files = [submitPagePath, submitControllerPath, parserPath];
    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;

    for (const f of files) {
      const content = fs.readFileSync(f, 'utf-8');
      assert.ok(!emojiRegex.test(content), `${path.basename(f)} must not contain emojis`);
      assert.ok(!content.includes('\u2014') && !content.includes('&mdash;'), `${path.basename(f)} must not contain em dashes`);
      assert.ok(!content.includes('rounded-full') && !content.includes('rounded-2xl'), `${path.basename(f)} uses 3-tier radius scale`);
      assert.ok(!content.includes('.innerHTML'), `${path.basename(f)} must not assign .innerHTML`);
    }

    const controller = fs.readFileSync(submitControllerPath, 'utf-8');
    assert.ok(controller.includes("Authorization: `Bearer ${creds.secret}`"), 'Sends Bearer worker token on submit');
    assert.ok(controller.includes('validateCoordinatorUrl'), 'Validates coordinator endpoint URL');
  });

  it('snapshots latestReceiptSvg and auto-detects problem hints on pasted_input', () => {
    const controller = fs.readFileSync(submitControllerPath, 'utf-8');
    assert.ok(controller.includes('latestReceiptSvg'), 'submit_page.ts snapshots latestReceiptSvg for receipt download');
    assert.ok(
      !controller.includes("buildItemFromSource(text, 'pasted_input', true)"),
      'submit_page.ts must not unconditionally pass true for useFormProblem on pasted_input'
    );
  });

  it('places Paste Coordinates or Drop Files before Credit & attribution and includes batch progress + cancel controls', () => {
    const content = fs.readFileSync(submitPagePath, 'utf-8');
    const pasteIdx = content.indexOf('Paste Coordinates or Drop Files');
    const creditIdx = content.indexOf('Credit &');
    assert.ok(pasteIdx !== -1 && creditIdx !== -1, 'Both Paste Coordinates or Drop Files and Credit & sections exist');
    assert.ok(pasteIdx < creditIdx, 'Paste Coordinates or Drop Files appears before Credit & attribution section');
    assert.ok(content.includes('id="submit-batch-progress"'), 'submit.astro includes #submit-batch-progress');
    assert.ok(content.includes('id="btn-cancel-batch"'), 'submit.astro includes #btn-cancel-batch');
  });

  it('guards batch buttons with isBatchSubmitting, builds receipt SVG per item, and uses light-paper contrast', () => {
    const content = fs.readFileSync(submitPagePath, 'utf-8');
    const controller = fs.readFileSync(submitControllerPath, 'utf-8');

    assert.ok(controller.includes('isBatchSubmitting'), 'submit_page.ts tracks isBatchSubmitting');
    assert.ok(
      controller.includes('stagedItems.length === 0 || isBatchSubmitting'),
      'renderQueue keeps batch buttons disabled while isBatchSubmitting is true'
    );
    assert.ok(
      controller.includes('latestReceiptSvg = buildSvgElement({'),
      'showReceipt builds SVG directly from item instead of cloning lastRenderedSvg'
    );
    assert.ok(!controller.includes('#0b0f17'), 'submit_page.ts must not use dark #0b0f17 SVG export background');
    assert.ok(controller.includes("bg.setAttribute('fill', '#ffffff')"), 'submit_page.ts exports SVG with #ffffff background');
    assert.ok(!controller.includes('rose-300'), 'submit_page.ts must not use unreadable rose-300 on light paper');
    assert.ok(controller.includes('rose-700'), 'submit_page.ts uses accessible rose-700 on light paper');

    assert.ok(content.includes('max="100"'), 'submit.astro aligns maxN to 100 matching submit-catalog.json');
    assert.ok(content.includes('Optional, http:// or https://'), 'submit.astro documents http:// or https:// URLs');
    const logIdx = content.indexOf('id="submit-status-log"');
    assert.ok(logIdx !== -1 && content.slice(logIdx, logIdx + 120).includes('aria-live="polite"'), '#submit-status-log sets aria-live="polite"');
  });
});
