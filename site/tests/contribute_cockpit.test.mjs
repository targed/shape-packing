import { describe, it } from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const siteDir = path.resolve(__dirname, '..');

describe('Volunteer Contributor Cockpit (Task 6)', () => {
  const contributePagePath = path.join(siteDir, 'src', 'pages', 'contribute.astro');
  const liveCanvasPath = path.join(siteDir, 'src', 'components', 'LivePackingCanvas.astro');

  it('contribute.astro includes dual-standing choice architecture cards with CLI box and unifying banner', () => {
    const content = fs.readFileSync(contributePagePath, 'utf-8');

    // Header badge
    assert.ok(
      content.includes('bg-surface-elevated text-verify border border-hairline'),
      'Header volunteer grid badge uses bg-surface-elevated and text-verify'
    );
    assert.ok(content.includes('Distributed Volunteer Grid'), 'Includes Distributed Volunteer Grid badge');

    // Option 1: Standalone Worker
    assert.ok(content.includes('Option 1: Standalone Worker (Fastest)'), 'Includes Option 1 card title');
    assert.ok(content.includes('Pure Rust Standalone Binary'), 'Option 1 mentions Pure Rust binary');
    assert.ok(content.includes('Rayon'), 'Option 1 mentions Rayon multi-threading');
    assert.ok(content.includes('./shape-packing-worker'), 'Option 1 includes CLI binary invocation');
    assert.ok(content.includes('edit'), 'Option 1 includes edit command');
    assert.ok(content.includes('reconfigure'), 'Option 1 includes reconfigure command');
    assert.ok(content.includes('autostart enable'), 'Option 1 includes autostart enable command');
    assert.ok(
      content.includes('bg-blueprint hover:bg-blueprint-dark text-white rounded-md font-semibold text-xs'),
      'Download button styled with bg-blueprint hover:bg-blueprint-dark text-white rounded-md font-semibold text-xs'
    );

    // Option 2: In-Browser Web Cruncher
    assert.ok(content.includes('Option 2: In-Browser Web Cruncher (Zero Install)'), 'Includes Option 2 card title');
    assert.ok(content.includes('Browser WebAssembly Engine'), 'Option 2 mentions WebAssembly engine');
    assert.ok(
      content.includes('bg-surface-elevated hover:bg-surface-hover text-verify border border-hairline rounded-md'),
      'Quick-jump button styled with bg-surface-elevated hover:bg-surface-hover text-verify border border-hairline rounded-md'
    );

    // Unifying Banner
    const expectedBannerText =
      'Both clients connect to the exact same coordinator grid, lease from the same problem queue, and contribute verified solutions to the public benchmark. They are complementary options.';
    assert.ok(
      content.includes(expectedBannerText),
      'Includes exact unifying architectural banner text'
    );
  });

  it('contribute.astro includes high-contrast controls, form inputs, telemetry cards, and monospace session log', () => {
    const content = fs.readFileSync(contributePagePath, 'utf-8');

    // Form inputs styled with bg-surface-elevated border border-hairline rounded-md text-xs font-mono text-slate-100
    assert.ok(content.includes('id="worker-username"'), 'Includes worker username input');
    assert.ok(content.includes('id="worker-server-url"'), 'Includes coordinator URL input');
    assert.ok(content.includes('id="worker-cores"'), 'Includes thread selection');
    assert.ok(content.includes('id="worker-batch-size"'), 'Includes max attempts selection');
    assert.ok(
      content.includes('bg-surface-elevated border border-hairline rounded-md px-3 py-2 text-xs font-mono text-ink'),
      'Inputs use bg-surface-elevated border border-hairline rounded-md text-xs font-mono text-ink'
    );

    // High-contrast start button
    assert.ok(
      content.includes('bg-emerald-700 hover:bg-emerald-600 text-white font-bold'),
      'Start button uses high-contrast emerald text-white font-bold rounded-md'
    );
    assert.ok(content.includes('id="btn-start"'), 'Includes btn-start element');
    assert.ok(content.includes('id="btn-stop"'), 'Includes btn-stop element');

    // Telemetry stats
    assert.ok(content.includes('id="metric-attempts"'), 'Includes attempts telemetry counter');
    assert.ok(content.includes('id="metric-leases"'), 'Includes leases telemetry counter');
    assert.ok(content.includes('id="metric-records"'), 'Includes solutions verified / records telemetry counter');
    assert.ok(content.includes('id="metric-ping"'), 'Includes server ping indicator');

    // Monospace session activity log
    assert.ok(content.includes('id="worker-log"'), 'Includes worker-log element');
    assert.ok(content.includes('aria-live="polite"'), 'worker-log sets aria-live="polite"');
    assert.ok(content.includes('bg-canvas border border-hairline rounded-md'), 'Log box styled with bg-canvas and hairline border');

    // Clarity & copy checks (F7)
    assert.ok(content.includes('All Tiers (Auto Priority)'), 'Uses Auto Priority label instead of Bandit Default');
    assert.ok(content.includes('500 attempts'), 'Spells out attempts in batch size dropdown');
    assert.ok(
      content.includes('Controls canvas redraw rate only; solver runs at full speed'),
      'Includes helper text explaining Display Pacing'
    );
  });

  it('contribute.astro locks #btn-start with disabled and aria-busy="true" before worker registration loop (F1)', () => {
    const content = fs.readFileSync(contributePagePath, 'utf-8');
    const fnStart = content.indexOf('async function startCrunching()');
    const regIdx = content.indexOf('/api/v1/workers/register', fnStart);
    assert.ok(fnStart !== -1 && regIdx !== -1, 'startCrunching and register endpoint exist');

    const preLoopBlock = content.slice(fnStart, regIdx);
    assert.ok(preLoopBlock.includes('startBtn.disabled = true'), 'Disables startBtn before worker registration loop');
    assert.ok(
      preLoopBlock.includes("startBtn.setAttribute('aria-busy', 'true')"),
      'Sets aria-busy="true" on startBtn before worker registration loop'
    );
    assert.ok(
      content.includes("startBtn.setAttribute('aria-busy', 'false')"),
      'Restores aria-busy="false" when worker start completes or fails'
    );
  });

  it('LivePackingCanvas.astro satisfies architectural oscilloscope canvas specifications', () => {
    const content = fs.readFileSync(liveCanvasPath, 'utf-8');

    assert.ok(
      content.includes('role="img"') && content.includes('aria-label="Live packing geometry oscilloscope"'),
      'Live canvas exposes role="img" and descriptive aria-label'
    );
    assert.ok(!content.includes('#64748b'), 'Canvas placeholder text lightened from #64748b to #94a3b8');

    // Container and stage styling
    assert.ok(
      content.includes('bg-surface border border-hairline rounded-lg p-3 space-y-2.5'),
      'Container styled with bg-surface border border-hairline rounded-lg p-3 space-y-2.5'
    );
    assert.ok(
      content.includes('bg-canvas border border-hairline rounded-md relative flex items-center justify-center overflow-hidden'),
      'Stage styled with bg-canvas border border-hairline rounded-md relative flex items-center justify-center overflow-hidden'
    );

    // Canvas rendering checks
    assert.ok(
      content.includes('rgba(17, 19, 21, 0.06)'),
      'Drafting coordinate grid lines rendered in rgba(17, 19, 21, 0.06)'
    );
    assert.ok(
      content.includes('rgba(17, 19, 21, 0.18)'),
      'Origin crosshairs rendered in rgba(17, 19, 21, 0.18)'
    );
    assert.ok(
      content.includes('BLUEPRINT_PALETTE'),
      'Imports and uses BLUEPRINT_PALETTE'
    );
    assert.ok(
      content.includes('"IBM Plex Mono", monospace'),
      'Canvas text rendered with IBM Plex Mono font'
    );

    // Overlays
    assert.ok(content.includes('id="canvas-status-label"'), 'Includes status label overlay');
    assert.ok(content.includes('id="canvas-status-dot"'), 'Includes status dot indicator');
    assert.ok(content.includes('id="canvas-problem-name"'), 'Includes active problem overlay');
    assert.ok(content.includes('id="canvas-scale-value"'), 'Includes current scale value overlay');
    assert.ok(content.includes('id="canvas-inspect-banner"'), 'Includes history inspect banner');
  });

  it('adheres strictly to the zero emoji constraint across all Task 6 files', () => {
    const files = [contributePagePath, liveCanvasPath];
    const emojiRegex = /[\u{1F300}-\u{1F9FF}\u{2600}-\u{26FF}\u{2700}-\u{27BF}]/u;

    for (const f of files) {
      const content = fs.readFileSync(f, 'utf-8');
      assert.ok(!emojiRegex.test(content), `${path.basename(f)} must not contain emojis`);
    }
  });

  it('eradicates all em dashes across all Task 6 files', () => {
    const files = [contributePagePath, liveCanvasPath];

    for (const f of files) {
      const content = fs.readFileSync(f, 'utf-8');
      assert.ok(!content.includes('\u2014'), `${path.basename(f)} must not contain em dash (\\u2014)`);
      assert.ok(!content.includes('&mdash;'), `${path.basename(f)} must not contain &mdash;`);
    }
  });

  it('enforces 3-tier radius scale (rounded-md, rounded-lg, rounded-xl) with no rounded-full or rounded-2xl', () => {
    const files = [contributePagePath, liveCanvasPath];

    for (const f of files) {
      const content = fs.readFileSync(f, 'utf-8');
      assert.ok(!content.includes('rounded-full'), `${path.basename(f)} should not contain rounded-full`);
      assert.ok(!content.includes('rounded-2xl'), `${path.basename(f)} should not contain rounded-2xl`);
    }
  });

  it('enforces DOM XSS safety, bearer auth propagation, and CSP headers', () => {
    const contributeContent = fs.readFileSync(contributePagePath, 'utf-8');
    const layoutContent = fs.readFileSync(path.join(siteDir, 'src', 'layouts', 'BaseLayout.astro'), 'utf-8');
    const workerContent = fs.readFileSync(path.join(siteDir, 'src', 'lib', 'workers', 'wasm_packer_worker.ts'), 'utf-8');

    assert.ok(!contributeContent.includes('left.innerHTML'), 'contribute.astro must not assign left.innerHTML');
    assert.ok(contributeContent.includes('validateCoordinatorUrl'), 'contribute.astro validates coordinator URL');
    assert.ok(contributeContent.includes("client_type: 'wasm'"), 'contribute.astro registers as wasm client');
    assert.ok(workerContent.includes("authHeaders['Authorization']"), 'wasm worker attaches Bearer auth header');
    assert.ok(
      workerContent.includes("heartbeat") && workerContent.includes("...authHeaders") && workerContent.includes("if (!hbRes.ok)"),
      'wasm worker attaches Bearer auth header on heartbeat and checks response status'
    );
    assert.ok(layoutContent.includes('http-equiv="Content-Security-Policy"'), 'BaseLayout defines CSP meta tag');
    assert.ok(layoutContent.includes('name="referrer"'), 'BaseLayout defines referrer policy meta tag');
  });

  it('has balanced div tags in template, dynamic base wasm URL, and keepalive deregister on beforeunload', () => {
    const content = fs.readFileSync(contributePagePath, 'utf-8');
    const templatePart = content.split('<script>')[0] || content;
    const divOpens = (templatePart.match(/<div\b/g) || []).length;
    const divCloses = (templatePart.match(/<\/div>/g) || []).length;
    assert.equal(divOpens, divCloses, `Expected balanced <div> tags (${divOpens} opens vs ${divCloses} closes)`);

    assert.ok(
      !content.includes('/shape-packing/wasm/packer_rs_bg.wasm'),
      'contribute.astro must not hardcode /shape-packing/wasm/packer_rs_bg.wasm'
    );
    assert.ok(content.includes('data-base={base}'), 'contribute.astro exposes data-base on #web-cruncher');
    assert.ok(content.includes('keepalive: true'), 'deregister uses keepalive: true for beforeunload');
  });

  it('places #web-cruncher before CLI instructions and wraps advanced settings in collapsed <details>', () => {
    const content = fs.readFileSync(contributePagePath, 'utf-8');

    const cruncherIdx = content.indexOf('id="web-cruncher"');
    const option1Idx = content.indexOf('Option 1: Standalone Worker (Fastest)');
    assert.ok(cruncherIdx !== -1 && option1Idx !== -1, 'Both #web-cruncher and Option 1 exist');
    assert.ok(cruncherIdx < option1Idx, '#web-cruncher appears before the CLI instructions section');

    const detailsStart = content.indexOf('<details id="contribute-advanced-settings"');
    const detailsEnd = content.indexOf('</details>', detailsStart);
    assert.ok(detailsStart !== -1 && detailsEnd !== -1, '<details id="contribute-advanced-settings"> exists and is closed');
    const detailsBlock = content.slice(detailsStart, detailsEnd);
    assert.ok(detailsBlock.includes('id="worker-server-url"'), 'Advanced drawer wraps #worker-server-url');
    assert.ok(detailsBlock.includes('id="worker-batch-size"'), 'Advanced drawer wraps #worker-batch-size');
    assert.ok(detailsBlock.includes('id="worker-pacing"'), 'Advanced drawer wraps #worker-pacing');
  });

  it('uses record_beaten check, validates stored coordinator URL, stores workerSecrets by threadId, and stops gracefully', () => {
    const content = fs.readFileSync(contributePagePath, 'utf-8');

    assert.ok(
      content.includes("const isRecord = data.type === 'record_beaten';"),
      'isRecord strictly checks data.type === record_beaten'
    );
    assert.ok(
      !content.includes('data.success && typeof data.best_s'),
      'does not misclassify non-record iteration_complete payloads as records'
    );
    assert.ok(
      content.includes("validateCoordinatorUrl(\n    localStorage.getItem('shape_packing_coordinator_url')") ||
        content.includes("validateCoordinatorUrl(localStorage.getItem('shape_packing_coordinator_url')"),
      'validates localStorage coordinator URL on restore'
    );
    assert.ok(
      content.includes('workerSecrets[threadId] = reg.worker_secret;'),
      'stores workerSecrets keyed by threadId'
    );
    assert.ok(
      content.includes("window.setTimeout(() => w.terminate(), 250)"),
      'gives workers a 250ms grace timeout after stop command before terminate'
    );
    const runningBtnIdx = content.indexOf("startBtn.setAttribute('aria-busy', 'false');\n        startBtn.className =");
    assert.ok(runningBtnIdx !== -1, 'running startBtn class update found');
    const runningBtnBlock = content.slice(runningBtnIdx, runningBtnIdx + 300);
    assert.ok(
      runningBtnBlock.includes('flex items-center justify-center gap-2'),
      'preserves flex alignment classes on running startBtn'
    );
  });
});
