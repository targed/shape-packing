import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Community Submission Page (/submit)', () => {
  const submitPagePath = path.join(siteDir, 'src', 'pages', 'submit.astro');
  const submitControllerPath = path.join(siteDir, 'src', 'lib', 'ui', 'submit_page.ts');
  const parserPath = path.join(siteDir, 'src', 'lib', 'submission_parser.ts');
  const layoutPath = path.join(siteDir, 'src', 'layouts', 'BaseLayout.astro');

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
});
